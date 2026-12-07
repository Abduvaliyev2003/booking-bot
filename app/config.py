from functools import lru_cache
from typing import Annotated, Literal

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from pydantic import field_validator


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    bot_token: SecretStr
    database_url: str
    redis_url: str
    mode: Literal["polling", "webhook"] = "polling"
    webhook_base_url: AnyHttpUrl | None = None
    webhook_path: str = "/telegram/webhook"
    webhook_secret: SecretStr | None = None
    bot_username: str | None = None
    miniapp_name: str | None = None
    support_username: str | None = None
    log_level: str = Field(default="INFO")
    superadmin_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)
    sentry_dsn: SecretStr | None = None
    frontend_origin: str | None = None
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, ge=1, le=65535)

    @field_validator("superadmin_ids", mode="before")
    @classmethod
    def parse_superadmin_ids(cls, value: object) -> object:
        if isinstance(value, str):
            return [int(part.strip()) for part in value.split(",") if part.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
