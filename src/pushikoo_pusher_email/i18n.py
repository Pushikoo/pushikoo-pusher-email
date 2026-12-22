"""Configuration form translations."""

DATA = {
    "plugin.accounts": {
        "zh": {
            "title": "SMTP 账号列表",
            "description": "给每个 SMTP 发件账号起一个别名，实例里填别名来选用；默认包含 `default`。",
        },
        "en": {
            "title": "SMTP accounts",
            "description": "Give each SMTP sending account an alias and enter it "
            "in the instance to use it; includes `default` by "
            "default.",
        },
        "ja": {
            "title": "SMTP アカウント一覧",
            "description": "SMTP 送信アカウントごとに別名を付け、インスタンスにその別名を入力して使います。既定では "
            "`default` があります。",
        },
    },
    "plugin.$defs.SMTPAccount": {
        "zh": {"title": "SMTP 账号", "description": "一组 SMTP 发件账号配置。"},
        "en": {
            "title": "SMTP account",
            "description": "Configuration for one SMTP sending account.",
        },
        "ja": {
            "title": "SMTP アカウント",
            "description": "1 件の SMTP 送信アカウントの設定です。",
        },
    },
    "plugin.accounts.*.host": {
        "zh": {
            "title": "服务器地址",
            "description": "SMTP 服务器主机名或 IP 地址，可向邮箱服务商查询；默认值只是示例，请改成自己的。",
        },
        "en": {
            "title": "Server host",
            "description": "SMTP server hostname or IP address; check your "
            "email provider's settings. The default is only "
            "an example, please replace it with your own.",
        },
        "ja": {
            "title": "サーバー名",
            "description": "SMTP サーバーのホスト名または IP "
            "アドレスです。メールサービスの案内で確認してください。既定値は例なので、ご自身の値に変更してください。",
        },
    },
    "plugin.accounts.*.port": {
        "zh": {
            "title": "端口",
            "description": "SMTP 端口，默认 `465`；`465` 用于 SSL，`587` 用于 "
            "STARTTLS，以邮箱服务商说明为准。",
        },
        "en": {
            "title": "Port",
            "description": "SMTP server port (1–65535); `465` matches SSL "
            "and `587` matches STARTTLS as commonly "
            "specified by email providers. Defaults to "
            "`465`.",
        },
        "ja": {
            "title": "ポート",
            "description": "SMTP サーバーのポート番号（1〜65535）です。`465` は SSL、`587` は "
            "STARTTLS に対応します。メールサービスの案内に従ってください。既定は `465` "
            "です。",
        },
    },
    "plugin.accounts.*.username": {
        "zh": {
            "title": "用户名",
            "description": "SMTP 登录用户名，通常是完整发件邮箱地址；不需要认证时可留空。",
        },
        "en": {
            "title": "Username",
            "description": "SMTP login username, usually the full "
            "sender email address; leave empty when "
            "authentication is not required.",
        },
        "ja": {
            "title": "ユーザー名",
            "description": "SMTP "
            "のログインユーザー名で、通常は送信元メールアドレス全体です。認証が不要な場合は空欄にします。",
        },
    },
    "plugin.accounts.*.password": {
        "zh": {
            "title": "密码",
            "description": "SMTP 登录密码或邮箱服务商提供的应用密码；留空时不执行登录认证。",
        },
        "en": {
            "title": "Password",
            "description": "SMTP login password or an app password from "
            "your email provider; leave empty to skip "
            "login authentication.",
        },
        "ja": {
            "title": "パスワード",
            "description": "SMTP "
            "のログインパスワード、またはメールサービスが発行するアプリパスワードです。空欄の場合はログイン認証を行いません。",
        },
    },
    "plugin.accounts.*.from_address": {
        "zh": {
            "title": "发件地址",
            "description": "发件邮箱地址；默认值只是示例，请改成自己的，并确保 SMTP "
            "账号允许该地址。",
        },
        "en": {
            "title": "From address",
            "description": "Sender email address. The default is "
            "only an example, please replace it with "
            "your own and make sure the SMTP account "
            "allows it.",
        },
        "ja": {
            "title": "送信元アドレス",
            "description": "送信元メールアドレスです。既定値は例なので、ご自身の値に変更し、SMTP "
            "アカウントで許可されたアドレスにしてください。",
        },
    },
    "plugin.accounts.*.from_name": {
        "zh": {
            "title": "发件人名称",
            "description": "邮件中显示的发件人名称，默认 `Pushikoo`。",
        },
        "en": {
            "title": "From name",
            "description": "Sender name shown in the email; defaults to `Pushikoo`.",
        },
        "ja": {
            "title": "送信者名",
            "description": "メールに表示する送信者名です。既定は `Pushikoo` です。",
        },
    },
    "plugin.accounts.*.security": {
        "zh": {
            "title": "连接加密",
            "description": "选择 SMTP 连接的加密方式：`ssl` 直接使用 "
            "SSL/TLS，`starttls` 先明文连接再升级 TLS，`none` "
            "不加密；默认 `ssl`。",
        },
        "en": {
            "title": "Encryption",
            "description": "SMTP encryption: `ssl` uses SSL/TLS "
            "directly, `starttls` upgrades a plain "
            "connection to TLS, and `none` sends without "
            "encryption. Defaults to `ssl`.",
        },
        "ja": {
            "title": "接続暗号化",
            "description": "SMTP 接続の暗号化方式です。`ssl` は SSL/TLS "
            "を直接使い、`starttls` は平文接続から TLS に昇格し、`none` "
            "は暗号化しません。既定は `ssl` です。",
        },
    },
    "plugin.accounts.*.timeout_seconds": {
        "zh": {
            "title": "超时（秒）",
            "description": "SMTP 连接、登录、发送和图片读取的超时（秒），最小 `1`，默认 "
            "`30`。",
        },
        "en": {
            "title": "Timeout (seconds)",
            "description": "Timeout in seconds for SMTP "
            "connection, login, sending, and "
            "image reading; minimum `1`, default "
            "`30`.",
        },
        "ja": {
            "title": "タイムアウト（秒）",
            "description": "SMTP "
            "の接続・ログイン・送信・画像読み込みのタイムアウト（秒）です。最小 "
            "`1`、既定 `30` です。",
        },
    },
    "instance.account": {
        "zh": {
            "title": "账号",
            "description": "填写插件级账号列表中的别名，默认 `default`；别名不存在时推送失败。",
        },
        "en": {
            "title": "Account",
            "description": "Enter the alias from the plugin-level account list; "
            "defaults to `default`. Pushes fail if the alias does "
            "not exist.",
        },
        "ja": {
            "title": "アカウント",
            "description": "プラグイン設定のアカウント一覧にある別名を入力します。既定は `default` "
            "です。別名がない場合は送信に失敗します。",
        },
    },
    "instance.to": {
        "zh": {
            "title": "收件人",
            "description": "主收件人邮箱地址列表；默认值只是示例，请改成自己的。与抄送、密送至少填一项。",
        },
        "en": {
            "title": "To",
            "description": "Primary recipient email addresses. The default is only an "
            "example, please replace it with your own. At least one of "
            "To, Cc, or Bcc is required.",
        },
        "ja": {
            "title": "宛先",
            "description": "主な受信者のメールアドレス一覧です。既定値は例なので、ご自身の値に変更してください。To・Cc・Bcc のいずれか "
            "1 つ以上が必要です。",
        },
    },
    "instance.cc": {
        "zh": {"title": "抄送", "description": "抄送邮箱地址列表，可留空。"},
        "en": {"title": "Cc", "description": "Carbon-copy email addresses; optional."},
        "ja": {
            "title": "Cc",
            "description": "同報（Cc）のメールアドレス一覧です。空でもかまいません。",
        },
    },
    "instance.bcc": {
        "zh": {"title": "密送", "description": "密送邮箱地址列表，可留空。"},
        "en": {"title": "Bcc", "description": "Blind-copy email addresses; optional."},
        "ja": {
            "title": "Bcc",
            "description": "BCC のメールアドレス一覧です。空でもかまいません。",
        },
    },
    "instance.subject": {
        "zh": {
            "title": "邮件主题",
            "description": "固定邮件主题；留空时使用正文第一个标题，没有标题则用 `Pushikoo notification`。",
        },
        "en": {
            "title": "Subject",
            "description": "Fixed email subject; when empty, the first body "
            "heading is used, falling back to `Pushikoo "
            "notification`.",
        },
        "ja": {
            "title": "件名",
            "description": "メールの件名を固定します。空欄の場合は本文の最初の見出しを使い、なければ `Pushikoo "
            "notification` になります。",
        },
    },
    "instance.embed_images": {
        "zh": {
            "title": "内嵌图片",
            "description": "开启时把图片内嵌到邮件中；关闭时优先用公开图片地址，没有公开地址则仍内嵌。默认开启。",
        },
        "en": {
            "title": "Embed images",
            "description": "Embeds images in the email when enabled. When "
            "disabled, public image URLs are used if "
            "available; otherwise images are still embedded. "
            "Enabled by default.",
        },
        "ja": {
            "title": "画像を埋め込む",
            "description": "有効にすると画像をメールに埋め込みます。無効にすると公開 URL "
            "があればそれを使い、なければ埋め込みます。既定は有効です。",
        },
    },
}


def extra(path: str) -> dict:
    return {"x-i18n": DATA[path]}
