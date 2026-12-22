import asyncio
from datetime import UTC, datetime
from importlib.metadata import version

from pushikoo_sdk import Message, PluginError, Pusher, create_app
from pushikoo_sdk.context import CallContext

from .api import build_email
from .config import AdapterConfig, InstanceConfig
from .smtp import deliver


class EmailPusher(Pusher):
    name = "pushikoo-pusher-email"
    version = version(name)
    config_model = AdapterConfig
    instance_config_model = InstanceConfig
    default_timeout_seconds = 120

    async def push(
        self, ctx: CallContext[AdapterConfig, InstanceConfig], message: Message
    ) -> None:
        account = ctx.config.accounts.get(ctx.instance_config.account)
        if account is None:
            raise PluginError(
                "unknown_account", "Configured SMTP account was not found"
            )
        try:
            async with asyncio.timeout(
                (ctx.deadline - datetime.now(UTC)).total_seconds()
            ):
                email = await build_email(ctx, message, account)
        except TimeoutError:
            raise PluginError(
                "push_timeout",
                "Email push timed out; check delivery before resending",
                retryable=True,
            ) from None
        except ValueError:
            raise PluginError(
                "invalid_email", "Invalid mail headers or Markdown destination"
            ) from None
        try:
            async with asyncio.timeout(
                (ctx.deadline - datetime.now(UTC)).total_seconds()
            ):
                await deliver(ctx, account, email)
        except TimeoutError:
            raise PluginError(
                "push_uncertain",
                "Email push timed out; check delivery before resending",
            ) from None
        except ValueError:
            raise PluginError(
                "invalid_email", "Invalid mail headers or Markdown destination"
            ) from None


app = create_app(EmailPusher())
