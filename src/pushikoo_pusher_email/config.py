from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .i18n import extra

Credential = Annotated[str, Field(json_schema_extra={"writeOnly": True})]


class SecurityMode(str, Enum):
    SSL = "ssl"
    STARTTLS = "starttls"
    NONE = "none"


class SMTPAccount(BaseModel):
    model_config = ConfigDict(json_schema_extra=extra("plugin.$defs.SMTPAccount"))
    host: str = Field(
        default="smtp.example.com",
        description="SMTP server hostname",
        json_schema_extra=extra("plugin.accounts.*.host"),
    )
    port: int = Field(
        default=465,
        ge=1,
        le=65535,
        description="SMTP server port",
        json_schema_extra=extra("plugin.accounts.*.port"),
    )
    username: str = Field(
        default="",
        description="SMTP login username",
        json_schema_extra=extra("plugin.accounts.*.username"),
    )
    password: Credential = Field(
        default="",
        repr=False,
        description="SMTP login password or application password",
        json_schema_extra=extra("plugin.accounts.*.password"),
    )
    from_address: str = Field(
        default="pushikoo@example.com",
        description="Envelope and From email address",
        json_schema_extra=extra("plugin.accounts.*.from_address"),
    )
    from_name: str = Field(
        default="Pushikoo",
        description="Display name in From header",
        json_schema_extra=extra("plugin.accounts.*.from_name"),
    )
    security: SecurityMode = Field(
        default=SecurityMode.SSL,
        description="SMTP transport security",
        json_schema_extra=extra("plugin.accounts.*.security"),
    )
    timeout_seconds: float = Field(
        default=30,
        ge=1,
        description="SMTP connection, transfer, and image timeout",
        json_schema_extra=extra("plugin.accounts.*.timeout_seconds"),
    )


class AdapterConfig(BaseModel):
    accounts: dict[str, SMTPAccount] = Field(
        default_factory=lambda: {"default": SMTPAccount()},
        description="SMTP accounts",
        json_schema_extra=extra("plugin.accounts"),
    )


class InstanceConfig(BaseModel):
    account: str = Field(
        default="default",
        description="SMTP account to use",
        json_schema_extra=extra("instance.account"),
    )
    to: list[str] = Field(
        default_factory=lambda: ["recipient@example.com"],
        description="Primary recipients",
        json_schema_extra=extra("instance.to"),
    )
    cc: list[str] = Field(
        default_factory=list,
        description="Carbon-copy recipients",
        json_schema_extra=extra("instance.cc"),
    )
    bcc: list[str] = Field(
        default_factory=list,
        description="Blind-copy recipients",
        json_schema_extra=extra("instance.bcc"),
    )
    subject: str | None = Field(
        default=None,
        description="Fixed subject; otherwise the first body heading or Pushikoo notification is used",
        json_schema_extra=extra("instance.subject"),
    )
    embed_images: bool = Field(
        default=True,
        description="Embed images; when disabled use public URLs or fall back to embedding",
        json_schema_extra=extra("instance.embed_images"),
    )

    @model_validator(mode="after")
    def validate_recipients(self):
        if not self.to and not self.cc and not self.bcc:
            raise ValueError("At least one recipient is required")
        return self
