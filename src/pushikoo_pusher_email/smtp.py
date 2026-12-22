import asyncio
import ssl
from email.message import EmailMessage

import aiosmtplib
from pushikoo_sdk import ActionRequired, PluginError
from pushikoo_sdk.context import CallContext
from python_socks import ProxyError
from python_socks.async_.asyncio import Proxy

from .config import AdapterConfig, InstanceConfig, SecurityMode, SMTPAccount


def _proxy(settings: dict[str, str] | None, mode: SecurityMode) -> Proxy | None:
    if not settings:
        return None
    scheme = "smtps" if mode == SecurityMode.SSL else "smtp"
    fallback = "https" if mode == SecurityMode.SSL else "http"
    url = (
        settings.get(scheme)
        or settings.get("smtp")
        or settings.get("all")
        or settings.get(fallback)
    )
    if not url:
        return None
    try:
        return Proxy.from_url(url, rdns=True)
    except ValueError:
        raise PluginError("invalid_proxy", "Invalid SMTP proxy URL") from None


async def deliver(
    ctx: CallContext[AdapterConfig, InstanceConfig],
    account: SMTPAccount,
    email: EmailMessage,
) -> None:
    instance = ctx.instance_config
    proxy = _proxy(ctx.proxy, account.security)
    seconds = account.timeout_seconds
    smtp = sock = None
    connected = False
    sending = False
    try:
        async with asyncio.timeout(seconds):
            if proxy:
                sock = await proxy.connect(account.host, account.port, timeout=seconds)
            smtp = aiosmtplib.SMTP(
                hostname=account.host,
                port=account.port,
                use_tls=account.security == SecurityMode.SSL,
                start_tls=account.security == SecurityMode.STARTTLS,
                timeout=seconds,
                sock=sock,
            )
            await smtp.connect()
            connected = True
            if account.username:
                await smtp.login(account.username, account.password)
        async with asyncio.timeout(seconds):
            sending = True
            await smtp.send_message(
                email,
                sender=account.from_address,
                recipients=instance.to + instance.cc + instance.bcc,
                timeout=seconds,
            )
            sending = False
    except TimeoutError:
        # Includes aiosmtplib.SMTPTimeoutError and ProxyTimeoutError.
        if sending:
            raise PluginError(
                "push_uncertain",
                "Email push timed out; check delivery before resending",
            ) from None
        raise PluginError(
            "smtp_connection_failed", "Could not connect to SMTP server", retryable=True
        ) from None
    except aiosmtplib.SMTPAuthenticationError:
        raise ActionRequired(
            "SMTP authentication failed; check the account credentials",
            ctx.public_ui_url,
        ) from None
    except aiosmtplib.SMTPRecipientsRefused as exc:
        temporary = all(400 <= r.code < 500 for r in exc.recipients)
        raise PluginError(
            "smtp_rejected", "SMTP refused all recipients", retryable=temporary
        ) from None
    except aiosmtplib.SMTPResponseException as exc:
        # Explicit negative replies differ from losing the connection after DATA.
        raise PluginError(
            "smtp_rejected",
            f"SMTP rejected the request ({exc.code})",
            retryable=400 <= exc.code < 500,
        ) from None
    except (OSError, ProxyError) as exc:
        if isinstance(exc, ssl.SSLError) or isinstance(exc.__cause__, ssl.SSLError):
            raise PluginError(
                "smtp_tls_failed", "SMTP TLS verification or handshake failed"
            ) from None
        if sending:
            raise PluginError(
                "push_uncertain",
                "SMTP disconnected; check delivery before resending",
            ) from None
        raise PluginError(
            "smtp_connection_failed", "Could not connect to SMTP server", retryable=True
        ) from None
    except aiosmtplib.SMTPException:
        raise PluginError(
            "smtp_failed", "SMTP operation failed; check account settings"
        ) from None
    finally:
        # Match smtplib's graceful QUIT, but never turn a delivered message into
        # a failure merely because the server closed the connection afterwards.
        if smtp:
            if connected:
                try:
                    async with asyncio.timeout(seconds):
                        await smtp.quit()
                except (TimeoutError, OSError, aiosmtplib.SMTPException):
                    smtp.close()
            else:
                smtp.close()
        if sock:
            sock.close()
