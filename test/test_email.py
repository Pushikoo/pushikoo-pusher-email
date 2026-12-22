import asyncio
import json
import ssl
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from html import unescape
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import aiosmtplib
import pytest
from aiosmtpd.smtp import SMTP
from jsonschema import Draft202012Validator
from pushikoo_sdk import Author, Message
from pushikoo_sdk.markdown import escape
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
    fixture["timezone"] = "Asia/Shanghai"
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


WARNING_SAMPLES = json.loads(
    (Path(__file__).parent / "fixtures/warnings.json").read_text(encoding="utf-8")
)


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
    ("fixed", "title", "body", "expected"),
    [
        ("Fixed", "Alert", "Body", "Fixed"),
        (None, " Alert ", "Body", "Pushikoo notification"),
        ("", None, "Body", "Pushikoo notification"),
        (None, " ", "Body", "Pushikoo notification"),
        (None, "Alert\r\nBcc: no", "Body", "Pushikoo notification"),
        (None, "Metadata title", "## Body heading\n\nBody", "Body heading"),
    ],
)
async def test_legacy_subject_and_envelope(
    client, mailbox, context, fixed, title, body, expected
):
    context["instance_config"]["subject"] = fixed
    result = await client.call(
        "/pusher/push", context=context, message=message(body=body, title=title)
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
    for rendered_body in (plain, html):
        assert "Alice · 20:00" in rendered_body
        assert "https://example.test/post" in rendered_body
    if body == "Body":
        assert "Body" in plain
        assert "<p>Body</p>" in html


@pytest.mark.parametrize("sample", WARNING_SAMPLES, ids=lambda sample: sample["id"])
async def test_warning_golden_samples(client, mailbox, context, sample):
    warning = message(body=escape(sample["text"]), title="Node Failed").model_copy(
        update={
            "source_id": sample["id"],
            "author": None,
            "urls": [],
        }
    )
    response = await client.call("/pusher/push", context=context, message=warning)

    assert response.json() == {"result": "ok"}
    (email,) = mailbox.messages
    assert email["Subject"] == "Pushikoo notification"
    plain = part(email, "text/plain").get_content().replace("\r\n", "\n")
    html = part(email, "text/html").get_content()
    assert sample["text"] in plain
    assert html.count("<br />") == sample["text"].count("\n")
    for line in sample["text"].splitlines():
        escaped = (
            line.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )
        assert escaped in html


@pytest.mark.parametrize(
    ("value", "html_fragment"),
    [
        (
            "正文\n运营组\n2026年12月21日\n",
            "<p>正文<br />\n运营组<br />\n2026年12月21日<br />\n<br />\n"
            "Alice · 20:00<br />\nhttps://example.test/post</p>",
        ),
        (
            "正文\n\n\n",
            "<p>正文<br />\n<br />\n<br />\n<br />\n"
            "Alice · 20:00<br />\nhttps://example.test/post</p>",
        ),
        (
            "\n",
            "<p><br />\n<br />\nAlice · 20:00<br />\nhttps://example.test/post</p>",
        ),
    ],
    ids=("one-trailing-newline", "multiple-trailing-newlines", "only-newline"),
)
async def test_literal_line_endings_do_not_leak_entities(
    client, mailbox, context, value, html_fragment
):
    response = await client.call(
        "/pusher/push",
        context=context,
        message=message(body=escape(value)),
    )

    assert response.json() == {"result": "ok"}
    (email,) = mailbox.messages
    plain = part(email, "text/plain").get_content().replace("\r\n", "\n")
    html = part(email, "text/html").get_content().replace("\r\n", "\n")
    assert plain == (f"Alert\n\n{value}\nAlice · 20:00\nhttps://example.test/post\n")
    assert html_fragment in html
    for rendered in (plain, html):
        assert "&#10;" not in rendered
        assert "&amp;#" not in rendered


async def test_line_breaks_adjacent_to_image_do_not_leak_entities(
    client, mailbox, context
):
    uri = "https://cdn.example.test/chart.png"
    body = escape("before\n") + f"![Chart]({uri})" + escape("\nafter")
    response = await client.call(
        "/pusher/push", context=context, message=message(body=body)
    )

    assert response.json() == {"result": "ok"}
    (email,) = mailbox.messages
    plain = part(email, "text/plain").get_content().replace("\r\n", "\n")
    html = part(email, "text/html").get_content().replace("\r\n", "\n")
    assert "before\nChart\nafter" in plain
    assert f'before<br />\n<img src="{uri}" alt="Chart" /><br />\nafter' in html
    for rendered in (plain, html):
        assert "&#10;" not in rendered
        assert "&amp;#" not in rendered


async def test_literal_line_entity_text_remains_visible(client, mailbox, context):
    literal = "用户原文 &#10; 保留"
    response = await client.call(
        "/pusher/push", context=context, message=message(body=escape(literal))
    )

    assert response.json() == {"result": "ok"}
    (email,) = mailbox.messages
    plain = part(email, "text/plain").get_content()
    html = part(email, "text/html").get_content()
    assert literal in plain
    assert literal in unescape(html)
    assert "用户原文 &amp;#10; 保留" in html


async def test_multiline_fixed_subject_is_rejected(client, mailbox, context):
    context["instance_config"]["subject"] = "Alert\r\nBcc: no"
    response = await client.call("/pusher/push", context=context, message=message())

    assert response.json()["code"] == "invalid_email"
    assert not mailbox.messages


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
        assert len(images) == 2
        for index, inline in enumerate(images):
            assert inline.get_content_disposition() == "inline"
            assert inline["Content-ID"] == f"<pushikoo-image-{index}>"
            assert inline.get_payload(decode=True) == b"image-bytes"
            assert html.count(f"cid:pushikoo-image-{index}") == 1
        assert "cdn.example.test" not in html


async def test_plain_text_keeps_legacy_block_link_and_image_fallback(
    client, mailbox, context
):
    image = client.host.add_file(b"image-bytes", "image/png")
    context["files"] = {image: client.host.info(image) | {"width": 1, "height": 1}}
    uri = f"pushikoo://files/{image}"
    response = await client.call(
        "/pusher/push",
        context=context,
        message=message(
            f"First\n\n[Details](https://example.test/details)\n\n![]({uri})"
        ),
    )

    assert response.json() == {"result": "ok"}
    (email,) = mailbox.messages
    plain = part(email, "text/plain").get_content().replace("\r\n", "\n")
    assert f"First\n\nDetails: https://example.test/details\n\n{uri}" in plain


@pytest.mark.parametrize("public", [False, True])
async def test_image_download_failure_degrades(client, mailbox, context, public):
    image = client.host.add_file(b"image-bytes", "image/png")
    image_info = client.host.info(image) | {"width": 1, "height": 1}
    if public:
        image_info["public_url"] = "https://cdn.example.test/image.png"
    context["files"] = {image: image_info}
    del client.host.files[image]

    response = await client.call(
        "/pusher/push",
        context=context,
        message=message(f"Before\n\n![Chart](pushikoo://files/{image})\n\nAfter"),
    )

    assert response.json() == {"result": "ok"}
    (email,) = mailbox.messages
    plain = part(email, "text/plain").get_content()
    html = part(email, "text/html").get_content()
    assert "[图片：Chart]" in plain
    assert not [item for item in email.walk() if item.get_content_type() == "image/png"]
    if public:
        assert '<a href="https://cdn.example.test/image.png">[图片：Chart]</a>' in html
    else:
        assert "<p>[图片：Chart]</p>" in html


async def test_invalid_image_destination_degrades(client, mailbox, context):
    response = await client.call(
        "/pusher/push",
        context=context,
        message=message("Before\n\n![Secret](file:///private/image.png)\n\nAfter"),
    )

    assert response.json() == {"result": "ok"}
    (email,) = mailbox.messages
    plain = part(email, "text/plain").get_content()
    html = part(email, "text/html").get_content()
    assert "[图片：Secret]" in plain
    assert "[图片：Secret]" in html
    assert "file:" not in html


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
    assert result.json()["code"] == "push_uncertain"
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
            "smtp_connection_failed",
            True,
        ),
        (
            "login",
            aiosmtplib.SMTPAuthenticationError(535, "dummy"),
            "action_required",
            True,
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
            "push_uncertain",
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
        if stage == "connect":
            smtp.return_value.close.assert_called_once()
            smtp.return_value.quit.assert_not_awaited()
        else:
            smtp.return_value.quit.assert_awaited_once()
            smtp.return_value.close.assert_not_called()
        assert smtp.return_value.send_message.await_count == int(
            stage == "send_message"
        )
    error = response.json()
    assert error["code"] == code and error["retryable"] is retryable
    assert "dummy" not in response.text
    if stage == "login":
        assert error["action_url"] == context["public_ui_url"]


async def _raw_smtp(handler):
    server = await asyncio.start_server(handler, "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1]


async def _smtp_dialogue(reader, writer, *, data_reply=None, close_after_data=False):
    try:
        writer.write(b"220 local ESMTP\r\n")
        await writer.drain()
        while line := await reader.readline():
            upper = line.upper()
            if upper.startswith((b"EHLO", b"HELO")):
                writer.write(b"250-local\r\n250 OK\r\n")
                await writer.drain()
            elif upper.startswith((b"MAIL FROM", b"RCPT TO")):
                writer.write(b"250 OK\r\n")
                await writer.drain()
            elif upper.startswith(b"DATA"):
                writer.write(b"354 Start\r\n")
                await writer.drain()
                while True:
                    data_line = await reader.readline()
                    if data_line in (b".\r\n", b"") or not data_line:
                        break
                if close_after_data:
                    return
                writer.write(data_reply)
                await writer.drain()
            elif upper.startswith(b"QUIT"):
                writer.write(b"221 Bye\r\n")
                await writer.drain()
                return
            else:
                writer.write(b"250 OK\r\n")
                await writer.drain()
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass


async def test_real_connection_failure_and_mid_data_disconnect(
    client, mailbox, context
):
    unused = __import__("socket").socket()
    unused.bind(("127.0.0.1", 0))
    refused_port = unused.getsockname()[1]
    unused.close()
    context["config"]["accounts"]["ci"].update(
        host="127.0.0.1", port=refused_port, timeout_seconds=1
    )
    response = await client.call("/pusher/push", context=context, message=message())
    assert response.json()["code"] == "smtp_connection_failed"
    assert response.json()["retryable"] is True
    assert not mailbox.messages

    async def handler(reader, writer):
        await _smtp_dialogue(reader, writer, close_after_data=True)

    server, port = await _raw_smtp(handler)
    try:
        context["config"]["accounts"]["ci"].update(host="127.0.0.1", port=port)
        response = await client.call("/pusher/push", context=context, message=message())
    finally:
        server.close()
        await server.wait_closed()
    assert response.json()["code"] == "push_uncertain"
    assert response.json()["retryable"] is False


@pytest.mark.parametrize(
    ("reply", "retryable"),
    [(b"451 Try later\r\n", True), (b"550 Rejected\r\n", False)],
)
async def test_real_smtp_data_response_classification(
    client, context, reply, retryable
):
    async def handler(reader, writer):
        await _smtp_dialogue(reader, writer, data_reply=reply)

    server, port = await _raw_smtp(handler)
    try:
        context["config"]["accounts"]["ci"].update(host="127.0.0.1", port=port)
        response = await client.call("/pusher/push", context=context, message=message())
    finally:
        server.close()
        await server.wait_closed()
    assert response.json()["code"] == "smtp_rejected"
    assert response.json()["retryable"] is retryable


@pytest.mark.parametrize("mode", ["ssl", "starttls"])
async def test_tls_proxy_and_partial_delivery_matches_smtplib(client, context, mode):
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
        smtp.return_value.quit.assert_awaited_once()
        assert response.json() == {"result": "ok"}


def _with_cause(exc, cause):
    exc.__cause__ = cause
    return exc


@pytest.mark.parametrize(
    ("stage", "make_failure", "code"),
    [
        ("connect", lambda: ssl.SSLError("handshake failed"), "smtp_tls_failed"),
        (
            "connect",
            lambda: _with_cause(OSError("proxy connect"), ssl.SSLError("handshake")),
            "smtp_tls_failed",
        ),
        ("send_message", lambda: ssl.SSLError("connection reset"), "push_uncertain"),
        (
            "send_message",
            lambda: _with_cause(OSError("connection reset"), ssl.SSLError("reset")),
            "push_uncertain",
        ),
    ],
)
async def test_tls_error_stage_classification(
    client, context, stage, make_failure, code
):
    with patch("aiosmtplib.SMTP", autospec=True) as smtp:
        getattr(smtp.return_value, stage).side_effect = make_failure()
        response = await client.call("/pusher/push", context=context, message=message())
    error = response.json()
    assert error["code"] == code
    assert error["retryable"] is False


async def test_build_timeout_reports_not_sent(client, context):
    async def slow(*_args, **_kwargs):
        raise TimeoutError

    with patch("pushikoo_pusher_email.main.build_email", side_effect=slow):
        response = await client.call("/pusher/push", context=context, message=message())
    error = response.json()
    assert error["code"] == "push_timeout"
    assert error["retryable"] is True
    assert "nothing was sent" in error["message"]
