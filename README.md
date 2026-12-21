# pushikoo-pusher-email

独立 HTTP 插件：把 Pushikoo 的 `pushikoo-md-1` 消息发送为带纯文字与 HTML 两部分的 SMTP 邮件。镜像由 GitHub Actions 发布至 `ghcr.io/pushikoo/pushikoo-pusher-email:rewrite`。

## 配置

插件级配置保留旧结构 `accounts`。密码是 `writeOnly` 字段；部署配置时使用你自己的 SMTP 账号，不要将真实密码提交到仓库。

```json
{
  "accounts": {
    "default": {
      "host": "smtp.example.com",
      "port": 465,
      "username": "sender@example.com",
      "password": "",
      "from_address": "sender@example.com",
      "from_name": "Pushikoo",
      "security": "ssl",
      "timeout_seconds": 30
    }
  }
}
```

`security` 可选 `ssl`、`starttls` 或 `none`。`timeout_seconds`（至少 1 秒）限制 SMTP 和插件侧文件读取操作；同时受主程序调用 deadline 限制。插件读取 `context.proxy`：SSL 优先取 `smtps`，其他模式取 `smtp`；依次回退到 `smtp`、`all`、`https`（SSL）或 `http`（其他模式）。代理地址须含端口，支持 HTTP CONNECT、SOCKS4 和 SOCKS5。内网文件由 SDK 直连主程序下载。

实例级配置沿用旧字段：

```json
{
  "account": "default",
  "to": ["recipient@example.com"],
  "cc": [],
  "bcc": [],
  "subject": null,
  "embed_images": true
}
```

`to`、`cc`、`bcc` 至少填一位收件人。主题优先级为实例 `subject`、消息标题、固定的 `Pushikoo notification`。Bcc 只用于 SMTP 收件人信封，不加入邮件头。正文使用 SDK 默认消息头尾模板，生成 multipart/alternative 的纯文字与 HTML 两部分。

图片引用用 SDK 提供的 `context.files` 处理：`embed_images=true` 时用 `internal_url` 下载并以 CID 内嵌；关闭时优先用 `public_url`，没有公网地址则改为 CID 内嵌。Markdown 中的 `pushikoo://` 附件链接会由 `internal_url` 下载并作为 MIME 附件发送。SMTP 认证失败返回 `action_required`，请检查账号和授权码。连接失败、明确的 SMTP 临时拒绝可重试；超时、发送途中断开或仅部分收件人被接受时不自动重试，请先确认投递情况。

## 镜像运行

容器监听 `8000`，基于 `ghcr.io/pushikoo/plugin-base:py3.12`。部署时注入 `PUSHIKOO_URL`、`PUSHIKOO_PLUGIN_URL` 和 `PUSHIKOO_JOIN_SECRET`。插件无持久状态，不需要数据卷。

```yaml
services:
  email:
    image: ghcr.io/pushikoo/pushikoo-pusher-email:rewrite
    restart: unless-stopped
    environment:
      PUSHIKOO_URL: http://pushikoo:8000
      PUSHIKOO_PLUGIN_URL: http://email:8000
      PUSHIKOO_JOIN_SECRET: ${PUSHIKOO_JOIN_SECRET}
```

`test/mock/` 提供仅供 CI 的假 SMTP 和隔离收件人配置；CI 不访问真实邮件服务。
