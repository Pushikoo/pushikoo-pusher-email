"""Accept only the conformance checker's sample; never relay mail."""

from email import policy
from email.parser import BytesParser


class Sink:
    async def handle_DATA(self, server, session, envelope):
        mail = BytesParser(policy=policy.default).parsebytes(envelope.content)
        if (
            envelope.rcpt_tos != ["recipient@example.test"]
            or mail.get_body(preferencelist=("plain",)) is None
            or mail.get_body(preferencelist=("html",)) is None
            or not any(
                part.get_filename() == "sample.txt"
                and part.get_payload(decode=True) == b"Pushikoo fixture"
                for part in mail.iter_attachments()
            )
        ):
            return "550 unexpected conformance message"
        return "250 accepted by isolated test sink"
