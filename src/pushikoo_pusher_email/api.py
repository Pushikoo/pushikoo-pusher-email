import asyncio
import mimetypes
import re
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from pathlib import PureWindowsPath
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pushikoo_sdk import Message
from pushikoo_sdk.context import CallContext
from pushikoo_sdk.markdown import escape, parser, to_text, walk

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
    tokens = parser().parse(source)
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
    tokens = parser().parse(source)
    return next(token.children for token in tokens if token.type == "inline")


def _document(body: str):
    tokens = parser(inspect=True).parse(body)
    images = []
    attachments: dict[str, tuple[str, list]] = {}
    for block in tokens:
        if block.type != "inline":
            continue
        children = block.children or []
        for index, token in enumerate(children):
            if token.type == "image":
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
    links = []
    for token in children:
        if token.type in ("text", "code_inline"):
            parts.append(token.content)
        elif token.type == "image":
            parts.append(
                to_text(token.content)
                or token.meta.get("plain_source", token.attrs["src"])
            )
        elif token.type == "softbreak":
            parts.append(" ")
        elif token.type == "hardbreak":
            parts.append("\n")
        elif token.type == "html_inline":
            parts.append("[x]" if "checked=" in token.content else "[ ]")
        elif token.type == "link_open":
            links.append((token.attrs["href"], len(parts)))
        elif token.type == "link_close" and links:
            href, start = links.pop()
            label = "".join(parts[start:])
            if urlsplit(href).scheme in ("http", "https", "mailto") and href not in (
                label,
                "mailto:" + label,
            ):
                parts.append(f" ({href})")
    return "".join(parts)


def _plain(tokens: list) -> str:
    parts = []
    for token in tokens:
        if token.type == "inline":
            parts.append(_inline_text(token.children or []))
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


def _link(url: str) -> str:
    """A clickable link; bare URLs are text in pushikoo-md-1."""
    if re.fullmatch(r"https?://[^\s<>]+", url):
        return f"<{url}>"
    return escape(url)


def compose(message: Message, timezone: str) -> str:
    """Title, body and footer as one Markdown document."""
    author = message.author.name if message.author else None
    time = message.ts.astimezone(ZoneInfo(timezone)).strftime("%H:%M")
    meta = " · ".join(value for value in (author, time, *message.details) if value)
    footer = "\\\n".join(
        [escape(meta), *(_link(str(url)) for url in message.urls if url)]
    )
    blocks = [escape(message.title or ""), message.body.strip(), footer]
    return "\n\n".join(block for block in blocks if block)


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

    tokens, images, attachment_links = _document(compose(message, ctx.timezone))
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
