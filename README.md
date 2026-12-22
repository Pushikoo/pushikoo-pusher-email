# pushikoo-pusher-email

[Pushikoo](https://github.com/Pushikoo/Pushikoo) pusher that sends messages by SMTP, with a plain text and an HTML part.

## Configuration

Plugin, for each entry in `accounts`:

| Field | Default | Meaning |
|---|---|---|
| `host`, `port` | `smtp.example.com`, `465` | SMTP server |
| `username`, `password` | empty | Login. An empty username skips authentication |
| `from_address`, `from_name` | `pushikoo@example.com`, `Pushikoo` | Sender |
| `security` | `ssl` | `ssl`, `starttls` or `none` |
| `timeout_seconds` | `30` | Timeout of SMTP operations and file downloads, at least 1 |

Instance:

| Field | Default | Meaning |
|---|---|---|
| `account` | `default` | Name of an entry in `accounts` |
| `to`, `cc`, `bcc` | sample address in `to` | Recipients, at least one in total |
| `subject` | `null` | Fixed subject. Otherwise the first heading in the body, or `Pushikoo notification` |
| `embed_images` | `true` | Embed images. If disabled, link to their public address, or embed them if there is none |

The system proxy is used if it has an entry for `smtps` (with `ssl`), `smtp`, `all`, or `https`/`http`, in this order. HTTP CONNECT, SOCKS4 and SOCKS5 are supported.

Attachments are linked if the host provides public links, and attached otherwise. An image that cannot be read becomes text.

## Errors

| Situation | Result |
|---|---|
| Login rejected | `action_required` |
| No connection, temporary SMTP rejection (4xx) | Retryable |
| Permanent SMTP rejection, TLS failure | Not retried |
| Timeout or lost connection while sending | `push_uncertain`. Check the delivery before resending |

If the server refuses only some of the recipients, the push counts as successful.

## Deployment

Add the service to the Compose project of the [Pushikoo](https://github.com/Pushikoo/Pushikoo) host:

```yaml
services:
  email:
    image: ghcr.io/pushikoo/pushikoo-pusher-email:<version>
    restart: unless-stopped
    environment:
      PUSHIKOO_URL: http://pushikoo:8000
      PUSHIKOO_PLUGIN_URL: http://email:8000
      PUSHIKOO_JOIN_SECRET: ${PUSHIKOO_JOIN_SECRET}
```

`PUSHIKOO_JOIN_SECRET` is the registration secret of the host. The plugin registers itself; do not publish its port. The plugin keeps no state and needs no volume.

## Development

```sh
uv sync --locked
uv run ruff check && uv run ruff format --check
uv run pytest -q
docker build -t pushikoo-pusher-email:local .
```

Tests use the SDK's fake host and local SMTP servers. The SMTP server in `test/mock/` accepts only the test message. CI also runs the [conformance checker](https://github.com/Pushikoo/Pushikoo/blob/main/protocol/README.md#conformance-checker) against the image. A `vX.Y.Z` tag publishes the image and creates a GitHub release.
