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

`to`、`cc`、`bcc` 至少填一位收件人。主题行为与旧版一致：优先使用非空的实例 `subject`，否则使用正文中的首个 Markdown 标题（旧 `StructTitle` 的映射），再回退为 `Pushikoo notification`；消息元数据的 `title` 会随 SDK 默认模板进入正文，但不会自动成为邮件主题。Bcc 只用于 SMTP 收件人信封，不加入邮件头。正文使用 SDK 默认消息头尾模板，并按旧版规则生成 multipart/alternative：Struct 块对应的纯文字段落之间保留空行，普通链接输出“标题: 地址”，HTML 中正文换行渲染为 `<br>`。

图片默认从 `context.files[].internal_url` 读取，并按出现次数依次生成独立 CID 内嵌部分（相同图片重复出现也不合并）。`embed_images=false` 时使用收件人可访问的 `public_url`；没有公网地址时，为避免发送不可访问的 `pushikoo://` URI，回退为 CID 内嵌。图片地址无效或读取失败时，正文降级为 `[图片：说明]`；若有公网地址则保留为该文字指向公网地址的链接。普通文件链接有 `public_url` 时保持链接，没有时下载为 MIME 附件。

SMTP 认证失败返回 `action_required`，请检查账号和授权码。连接失败、明确的 SMTP 临时拒绝可重试；超时或发送途中断开不自动重试，请先确认投递情况。与旧版 `smtplib.send_message` 一致，仅部分收件人被拒绝时，已接受的投递仍按成功处理；To/Cc/Bcc 的信封顺序保持不变，发送完成后尝试正常 `QUIT`。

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
