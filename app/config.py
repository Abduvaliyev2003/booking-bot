from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    log_level: str = Field(default="INFO")


@lru_cache
def get_settings() -> Settings:
    return Settings()
