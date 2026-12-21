import asyncio
import json
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import aiosmtplib
import pytest
from aiosmtpd.smtp import SMTP
from jsonschema import Draft202012Validator
from pushikoo_sdk import Author, Message
from pushikoo_sdk.testing import plugin_client

from pushikoo_pusher_email import EmailPusher
from pushikoo_pusher_email.config import AdapterConfig, InstanceConfig


class Capture:
    def __init__(self):
        self.messages = []
        self.recipients = []
        self.stall = False

    async def handle_DATA(self, server, session, envelope):
        self.messages.append(
            BytesParser(policy=policy.default).parsebytes(envelope.content)
        )
        self.recipients.append(envelope.rcpt_tos)
        if self.stall:
            await asyncio.sleep(5)
        return "250 accepted"


@pytest.fixture
async def mailbox():
    handler = Capture()
    server = await asyncio.get_running_loop().create_server(
        lambda: SMTP(handler, hostname="localhost"), "127.0.0.1", 0
    )
    async with server:
        handler.port = server.sockets[0].getsockname()[1]
        yield handler


@pytest.fixture
async def client():
    async with plugin_client(EmailPusher()) as test:
        yield test


@pytest.fixture
def context(mailbox):
    fixture = json.loads((Path(__file__).parent / "mock/fixture.json").read_text())
    fixture["instance_id"] = "emergency"
    fixture["config"]["accounts"]["ci"].update(host="127.0.0.1", port=mailbox.port)
    fixture["instance_config"].update(
        cc=["cc@example.test"], bcc=["hidden@example.test"]
    )
    return fixture


def message(body="**警告** A < B", title="Alert"):
    return Message(
        source_id="notice-1",
        ts=datetime(2026, 12, 21, 12, 0, tzinfo=UTC),
        author=Author(name="Alice"),
        title=title,
        body=body,
        urls=["https://example.test/post"],
    )


def part(email, mime):
    return next(item for item in email.walk() if item.get_content_type() == mime)


def test_legacy_config_schema(context):
    manifest = EmailPusher().manifest()
    assert (manifest.name, manifest.role) == ("pushikoo-pusher-email", "pusher")
    schema = manifest.config_schema
    password = schema["$defs"]["SMTPAccount"]["properties"]["password"]
    assert password["writeOnly"] and "default" not in password
    context["config"]["accounts"]["ci"].update(
        username="sender@example.test", password="dummy"
    )
    for mode in ("ssl", "starttls", "none"):
        context["config"]["accounts"]["ci"]["security"] = mode
        Draft202012Validator(schema).validate(context["config"])
        assert (
            AdapterConfig.model_validate(context["config"]).accounts["ci"].security
            == mode
        )
    Draft202012Validator(manifest.instance_config_schema).validate(
        context["instance_config"]
    )
    assert InstanceConfig.model_validate(context["instance_config"]).account == "ci"
    with pytest.raises(ValueError):
        InstanceConfig(to=[], cc=[], bcc=[])


@pytest.mark.parametrize(
    ("fixed", "title", "expected"),
    [
        ("Fixed", "Alert", "Fixed"),
        (None, " Alert ", "Alert"),
        ("", None, "Pushikoo notification"),
        (None, " ", "Pushikoo notification"),
        (None, "Alert\r\nBcc: no", "Alert Bcc: no"),
    ],
)
async def test_template_subject_and_envelope(
    client, mailbox, context, fixed, title, expected
):
    context["instance_config"]["subject"] = fixed
    result = await client.call(
        "/pusher/push", context=context, message=message(title=title)
    )
    assert result.json() == {"result": "ok"}
    assert mailbox.recipients == [
        ["recipient@example.test", "cc@example.test", "hidden@example.test"]
    ]
    (email,) = mailbox.messages
    assert email["Subject"] == expected
    assert email["To"] == "recipient@example.test"
    assert email["Cc"] == "cc@example.test"
    assert email["Bcc"] is None
    assert email.get_content_type() == "multipart/alternative"
    plain = part(email, "text/plain").get_content()
    html = part(email, "text/html").get_content()
    for body in (plain, html):
        assert "Alice · 12-21 12:00 +0000" in body
        assert "原文：https://example.test/post" in body
    assert "警告 A < B" in plain
    assert "<strong>警告</strong> A &lt; B" in html


@pytest.mark.parametrize(
    ("embed", "public"), [(True, True), (False, False), (False, True)]
)
async def test_files(client, mailbox, context, embed, public):
    image = client.host.add_file(b"image-bytes", "image/png")
    report = client.host.add_file(b"report-bytes", "application/pdf")
    image_info = client.host.info(image) | {"width": 1, "height": 1}
    if public:
        image_info["public_url"] = "https://cdn.example.test/image.png?exp=1&sig=test"
    context["instance_config"]["embed_images"] = embed
    context["files"] = {image: image_info, report: client.host.info(report)}
    picture = f"![Chart](pushikoo://files/{image})"
    link = f"[月报.pdf](pushikoo://files/{report})"
    if public and not embed:
        # The public image must not be fetched from the host.
        del client.host.files[image]
    response = await client.call(
        "/pusher/push",
        context=context,
        message=message(f"**Report** {link}\n\n{picture} {picture}"),
    )
    assert response.json() == {"result": "ok"}
    (email,) = mailbox.messages
    assert email.get_content_type() == "multipart/mixed"
    html = part(email, "text/html").get_content()
    assert "pushikoo://" not in html and "/host/files/" not in html
    assert "<strong>Report</strong>" in html
    (attachment,) = email.iter_attachments()
    assert attachment.get_filename() == "月报.pdf"
    assert attachment.get_payload(decode=True) == b"report-bytes"
    assert f"cid:attachment-{report}" in html
    images = [p for p in email.walk() if p.get_content_type() == "image/png"]
    if not embed and public:
        assert not images
        assert html.count("https://cdn.example.test/image.png?exp=1&amp;sig=test") == 2
    else:
        (inline,) = images
        assert inline.get_content_disposition() == "inline"
        assert inline["Content-ID"] == f"<image-{image}>"
        assert inline.get_payload(decode=True) == b"image-bytes"
        assert html.count(f"cid:image-{image}") == 2
        assert "cdn.example.test" not in html


async def test_missing_file_stops_before_smtp(client, mailbox, context):
    key = client.host.add_file(b"test")
    response = await client.call(
        "/pusher/push",
        context=context,
        message=message(f"[file](pushikoo://files/{key})"),
    )
    assert response.json()["code"] == "unknown_file"
    assert not mailbox.messages


async def test_smtp_timeout_after_data_not_retried(client, mailbox, context):
    mailbox.stall = True
    context["config"]["accounts"]["ci"]["timeout_seconds"] = 1
    result = await client.call("/pusher/push", context=context, message=message())
    assert result.json()["code"] == "push_timeout"
    assert result.json()["retryable"] is False
    assert len(mailbox.messages) == 1


@pytest.mark.parametrize(
    ("stage", "failure", "code", "retryable"),
    [
        (
            "connect",
            aiosmtplib.SMTPConnectError("refused"),
            "smtp_connection_failed",
            True,
        ),
        (
            "connect",
            aiosmtplib.SMTPConnectTimeoutError("timeout"),
            "push_timeout",
            False,
        ),
        (
            "login",
            aiosmtplib.SMTPAuthenticationError(535, "dummy"),
            "action_required",
            False,
        ),
        (
            "send_message",
            aiosmtplib.SMTPDataError(550, "rejected"),
            "smtp_rejected",
            False,
        ),
        ("send_message", aiosmtplib.SMTPDataError(451, "busy"), "smtp_rejected", True),
        (
            "send_message",
            aiosmtplib.SMTPServerDisconnected("lost"),
            "smtp_delivery_uncertain",
            False,
        ),
    ],
)
async def test_smtp_failures(client, context, stage, failure, code, retryable):
    context["config"]["accounts"]["ci"].update(username="sender", password="dummy")
    context["public_ui_url"] = "https://example.test/plugins/email/ui/"
    with patch("aiosmtplib.SMTP", autospec=True) as smtp:
        getattr(smtp.return_value, stage).side_effect = failure
        response = await client.call("/pusher/push", context=context, message=message())
        smtp.return_value.close.assert_called_once()
        assert smtp.return_value.send_message.await_count == int(
            stage == "send_message"
        )
    error = response.json()
    assert error["code"] == code and error["retryable"] is retryable
    assert "dummy" not in response.text
    if stage == "login":
        assert error["action_url"] == context["public_ui_url"]


@pytest.mark.parametrize("mode", ["ssl", "starttls"])
async def test_tls_proxy_and_partial_delivery(client, context, mode):
    context["config"]["accounts"]["ci"].update(security=mode)
    context["proxy"] = {"smtp": "socks5://localhost:1080"}
    with (
        patch("aiosmtplib.SMTP", autospec=True) as smtp,
        patch("pushikoo_pusher_email.smtp.Proxy.from_url") as factory,
    ):
        factory.return_value.connect = AsyncMock(return_value=Mock())
        smtp.return_value.send_message.return_value = (
            {"cc@example.test": (450, "busy")},
            "accepted",
        )
        response = await client.call("/pusher/push", context=context, message=message())
        assert smtp.call_args.kwargs["use_tls"] is (mode == "ssl")
        assert smtp.call_args.kwargs["start_tls"] is (mode == "starttls")
        assert smtp.call_args.kwargs["timeout"] == 5
        assert (
            smtp.call_args.kwargs["sock"] is factory.return_value.connect.return_value
        )
        smtp.return_value.send_message.assert_awaited_once()
        assert response.json()["code"] == "smtp_partial_delivery"
        assert response.json()["retryable"] is False
