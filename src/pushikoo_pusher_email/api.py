import asyncio
import mimetypes
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from pathlib import PureWindowsPath
from urllib.parse import urlsplit

from markdown_it.token import Token
from pushikoo_sdk import Message
from pushikoo_sdk.context import CallContext
from pushikoo_sdk.markdown import (
    escape,
    format_message,
    parser,
    rewrite,
    to_text,
    walk,
)

from .config import AdapterConfig, InstanceConfig, SMTPAccount


@dataclass
class _ImageReference:
    children: list
    index: int
    token: object
    uri: str
    alt: str


@dataclass
class _RelatedImage:
    data: bytes
    maintype: str
    subtype: str
    cid: str
    filename: str


@dataclass
class _Attachment:
    data: bytes
    maintype: str
    subtype: str
    cid: str
    filename: str


def _filename(label: str, uri: str, mime: str) -> str:
    # FileInfo has no original name. Use the decoded Markdown label, never a path.
    name = PureWindowsPath(" ".join(label.split())).name
    if not name or name in {".", ".."}:
        name = uri.rsplit("/", 1)[-1]
    if not PureWindowsPath(name).suffix:
        name += mimetypes.guess_extension(mime) or ".bin"
    return name


def _first_heading(source: str) -> str | None:
    tokens = rewrite(parser().parse(source), None, False)
    for index, token in enumerate(tokens[:-1]):
        if token.type != "heading_open" or tokens[index + 1].type != "inline":
            continue
        title = to_text(tokens[index + 1].content).strip()
        if title:
            return title
    return None


def _replacement(label: str, uri: str | None) -> list:
    text = f"[图片：{label}]"
    source = escape(text)
    if uri:
        source = f"[{source}]({escape(uri)})"
    tokens = rewrite(parser().parse(source), None, False)
    return next(token.children for token in tokens if token.type == "inline")


def _document(body: str):
    tokens = rewrite(parser(inspect=True).parse(body), None, False)
    images = []
    attachments: dict[str, tuple[str, list]] = {}
    for block in tokens:
        if block.type != "inline":
            continue
        children = []
        for token in block.children or []:
            if token.type == "text":
                lines = token.content.split("\n")
                for index, line in enumerate(lines):
                    if line:
                        text = Token("text", "", 0, content=line)
                        text.meta["literal"] = True
                        children.append(text)
                    if index < len(lines) - 1:
                        children.append(Token("hardbreak", "br", 0))
            else:
                if token.type == "softbreak":
                    # StructText rendered every embedded newline as <br>.
                    token.type = "hardbreak"
                children.append(token)
        block.children = children
        for index, token in enumerate(children):
            if token.type == "text":
                # The SDK parser has already decoded entities such as leading
                # &#32;. Mark text literal so serialization cannot trim it.
                token.meta["literal"] = True
            elif token.type == "image":
                token.meta["plain_source"] = token.attrs["src"]
                images.append(
                    _ImageReference(
                        children,
                        index,
                        token,
                        token.attrs["src"],
                        to_text(token.content),
                    )
                )
            elif token.type == "link_open":
                uri = token.attrs["href"]
                if not uri.startswith("pushikoo://files/"):
                    continue
                label = []
                for item in children[index + 1 :]:
                    if item.type == "link_close":
                        break
                    if item.type in ("text", "code_inline"):
                        label.append(item.content)
                if uri not in attachments:
                    attachments[uri] = ("".join(label), [])
                attachments[uri][1].append(token)
    return tokens, images, attachments


def _inline_text(children: list) -> str:
    parts = []
    for token in children:
        if token.type in ("text", "code_inline"):
            parts.append(token.content)
        elif token.type == "image":
            parts.append(
                to_text(token.content)
                or token.meta.get("plain_source", token.attrs["src"])
            )
        elif token.type in ("softbreak", "hardbreak"):
            parts.append("\n")
        elif token.type == "html_inline":
            parts.append("[x]" if "checked=" in token.content else "[ ]")
    text = "".join(parts)
    if (
        len(children) >= 2
        and children[0].type == "link_open"
        and children[-1].type == "link_close"
    ):
        text += ": " + children[0].attrs["href"]
    return text


def _plain(tokens: list) -> str:
    parts = []
    for index, token in enumerate(tokens):
        if token.type == "inline":
            text = _inline_text(token.children or [])
            if index and tokens[index - 1].type == "heading_open":
                text += "\n"
            parts.append(text)
        elif token.type in ("fence", "code_block"):
            parts.append(token.content)
    return "\n\n".join(part for part in parts if part)


def _html(tokens: list) -> str:
    """Render inspected tokens after applying the same URL policy as SDK to_html."""
    md = parser()
    for token in walk(tokens):
        if token.type not in ("image", "link_open"):
            continue
        attribute = "src" if token.type == "image" else "href"
        uri = token.attrs[attribute]
        if urlsplit(uri).scheme not in (
            "http",
            "https",
            "pushikoo",
            "cid",
            "mailto",
        ) or not md.validateLink(uri):
            raise ValueError("Unsafe rendering destination")
    return md.renderer.render(tokens, md.options, {})


def _mime(value: str) -> tuple[str, str, str]:
    mime = value.partition(";")[0].strip().lower()
    maintype, _, subtype = mime.partition("/")
    if not maintype or not subtype:
        maintype, subtype = "application", "octet-stream"
    return mime, maintype, subtype


async def build_email(
    ctx: CallContext[AdapterConfig, InstanceConfig],
    message: Message,
    account: SMTPAccount,
) -> EmailMessage:
    instance = ctx.instance_config
    email = EmailMessage()
    # Message.title replaces Detail.title, which Template.v1 rendered as ordinary
    # text. Only a heading in the original body corresponds to old StructTitle.
    subject = (
        instance.subject or _first_heading(message.body) or "Pushikoo notification"
    )
    email["Subject"] = subject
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

    tokens, images, attachment_links = _document(
        format_message(message, timezone=ctx.timezone)
    )
    related = []
    replacements: list[tuple[list, int, list]] = []
    for image in images:
        if not image.uri.startswith("pushikoo://files/"):
            # External HTTP(S) images are normally normalized by the host. If an
            # invalid destination reaches us, preserve it as visible text.
            try:
                target = urlsplit(image.uri)
                valid = target.scheme in ("http", "https") and target.hostname
                _ = target.port
            except ValueError:
                valid = False
            if not valid:
                replacements.append(
                    (image.children, image.index, _replacement(image.alt, None))
                )
            continue
        public = None
        try:
            info = ctx.file(image.uri)
            public = info.public_url
            if not instance.embed_images and public:
                image.token.attrs["src"] = public
                image.token.meta["plain_source"] = public
                continue
            async with asyncio.timeout(account.timeout_seconds):
                data = await ctx.download(image.uri)
        except Exception:
            # A failed image must remain visible, but must no longer be an image.
            replacements.append(
                (image.children, image.index, _replacement(image.alt, public))
            )
            continue

        mime, maintype, subtype = _mime(info.mime)
        cid = f"pushikoo-image-{len(related)}"
        image.token.attrs["src"] = "cid:" + cid
        related.append(
            _RelatedImage(
                data,
                maintype,
                subtype,
                cid,
                _filename(image.alt, image.uri, mime),
            )
        )

    # Splice from the end so repeated images in one inline block retain their order.
    for children, index, replacement in reversed(replacements):
        children[index : index + 1] = replacement

    attachments = []
    for uri, (label, links) in attachment_links.items():
        info = ctx.file(uri)
        if info.public_url:
            for token in links:
                token.attrs["href"] = info.public_url
            continue
        async with asyncio.timeout(account.timeout_seconds):
            data = await ctx.download(uri)
        key = uri.rsplit("/", 1)[-1]
        for token in links:
            token.attrs["href"] = "cid:attachment-" + key
        mime, maintype, subtype = _mime(info.mime)
        attachments.append(
            _Attachment(
                data,
                maintype,
                subtype,
                f"attachment-{key}",
                _filename(label, uri, mime),
            )
        )

    email.set_content(_plain(tokens))
    email.add_alternative(
        "<!doctype html><html><body>" + _html(tokens) + "</body></html>",
        subtype="html",
    )
    html_part = email.get_body(preferencelist=("html",))
    for image in related:
        html_part.add_related(
            image.data,
            maintype=image.maintype,
            subtype=image.subtype,
            cid=f"<{image.cid}>",
            disposition="inline",
            filename=image.filename,
        )
    for attachment in attachments:
        email.add_attachment(
            attachment.data,
            maintype=attachment.maintype,
            subtype=attachment.subtype,
            cid=f"<{attachment.cid}>",
            filename=attachment.filename,
        )
    return email
