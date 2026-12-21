import asyncio
import mimetypes
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from pathlib import PureWindowsPath

from pushikoo_sdk import Message
from pushikoo_sdk.context import CallContext
from pushikoo_sdk.markdown import (
    format_message,
    parser,
    rewrite,
    serialize,
    to_html,
    to_text,
)

from .config import AdapterConfig, InstanceConfig, SMTPAccount


def _filename(label: str, uri: str, mime: str) -> str:
    # FileInfo has no original name. Use the decoded Markdown label, never a path.
    name = PureWindowsPath(" ".join(label.split())).name
    if not name or name in {".", ".."}:
        name = uri.rsplit("/", 1)[-1]
    if not PureWindowsPath(name).suffix:
        name += mimetypes.guess_extension(mime) or ".bin"
    return name


def _references(body: str) -> tuple[dict[str, str], dict[str, str], str]:
    images = {}
    attachments = {}
    tokens = rewrite(parser().parse(body), None, False)
    for block in tokens:
        if block.type != "inline":
            continue
        children = block.children or []
        for index, token in enumerate(children):
            if token.type == "image":
                images.setdefault(token.attrs["src"], token.content)
            elif token.type == "link_open":
                uri = token.attrs["href"]
                if not uri.startswith("pushikoo://files/"):
                    continue
                # A link and an image can point to the same file. Resolve links
                # separately so an attachment never becomes a signed image URL.
                if uri not in attachments:
                    label = []
                    for item in children[index + 1 :]:
                        if item.type == "link_close":
                            break
                        if item.type in ("text", "code_inline"):
                            label.append(item.content)
                    attachments[uri] = "".join(label)
                token.attrs["href"] = "cid:attachment-" + uri.rsplit("/", 1)[-1]
    return images, attachments, serialize(tokens) if attachments else body


async def build_email(
    ctx: CallContext[AdapterConfig, InstanceConfig],
    message: Message,
    account: SMTPAccount,
) -> EmailMessage:
    instance = ctx.instance_config
    email = EmailMessage()
    subject = (
        instance.subject or (message.title or "").strip() or "Pushikoo notification"
    )
    email["Subject"] = " ".join(subject.splitlines())
    email["Date"] = formatdate(localtime=True)
    email["Message-ID"] = make_msgid(
        domain=account.from_address.rpartition("@")[2] or None
    )
    email["From"] = formataddr((account.from_name, account.from_address))
    if instance.to:
        email["To"] = ", ".join(instance.to)
    if instance.cc:
        email["Cc"] = ", ".join(instance.cc)
    # Bcc is only passed to SMTP in the envelope.
    body = format_message(message)
    images, attachments, html_source = _references(body)
    sources = {}
    inline = {}
    for uri in images:
        public = ctx.public_url(uri)
        if not instance.embed_images and public:
            sources[uri] = public
        else:
            inline[uri] = "image-" + uri.rsplit("/", 1)[-1]
            sources[uri] = "cid:" + inline[uri]
    email.set_content(to_text(body))
    html = to_html(html_source, resolve=sources.__getitem__)
    email.add_alternative(
        "<!doctype html><html><body>" + html + "</body></html>", subtype="html"
    )
    html_part = email.get_body(preferencelist=("html",))

    # Download once per referenced file, even when used both ways. The SDK
    # checks internal_url, session authorization, length and SHA-256.
    for uri in dict.fromkeys([*inline, *attachments]):
        mime = ctx.file(uri).mime.partition(";")[0].strip().lower()
        maintype, _, subtype = mime.partition("/")
        if not maintype or not subtype:
            maintype, subtype = "application", "octet-stream"
        async with asyncio.timeout(account.timeout_seconds):
            data = await ctx.download(uri)
        if uri in inline:
            html_part.add_related(
                data,
                maintype=maintype,
                subtype=subtype,
                cid=f"<{inline[uri]}>",
                disposition="inline",
                filename=_filename(images[uri], uri, mime),
            )
        if uri in attachments:
            key = uri.rsplit("/", 1)[-1]
            email.add_attachment(
                data,
                maintype=maintype,
                subtype=subtype,
                cid=f"<attachment-{key}>",
                filename=_filename(attachments[uri], uri, mime),
            )
    return email
