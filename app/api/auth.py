from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl


MAX_INIT_DATA_AGE_SECONDS = 60 * 60


class InvalidInitData(ValueError):
    """Telegram Web App initData failed validation."""


@dataclass(frozen=True, slots=True)
class TelegramWebAppUser:
    id: int
    first_name: str
    last_name: str | None = None
    username: str | None = None
    language_code: str | None = None


def validate_init_data(
    init_data: str,
    bot_token: str,
    *,
    now: int | None = None,
    max_age_seconds: int = MAX_INIT_DATA_AGE_SECONDS,
) -> TelegramWebAppUser:
    """Validate Telegram Mini App initData using Telegram's documented HMAC scheme."""
    if len(init_data) > 16_384:
        raise InvalidInitData("init_data_too_large")
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True, max_num_fields=64)
        data: dict[str, str] = {}
        for key, value in pairs:
            if key in data:
                raise InvalidInitData("duplicate_field")
            data[key] = value
        received_hash = data.pop("hash")
        auth_date = int(data["auth_date"])
        user_raw = data["user"]
    except (ValueError, KeyError, TypeError) as exc:
        if isinstance(exc, InvalidInitData):
            raise
        raise InvalidInitData("malformed_init_data") from exc

    check_string = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_hash, received_hash):
        raise InvalidInitData("invalid_hash")

    current_time = int(time.time()) if now is None else now
    if current_time - auth_date > max_age_seconds:
        raise InvalidInitData("init_data_expired")

    try:
        user_data: Any = json.loads(user_raw)
        user_id = int(user_data["id"])
        first_name = str(user_data["first_name"])
        if user_id <= 0 or not first_name:
            raise ValueError("invalid_user")
        return TelegramWebAppUser(
            id=user_id,
            first_name=first_name,
            last_name=_optional_string(user_data.get("last_name")),
            username=_optional_string(user_data.get("username")),
            language_code=_optional_string(user_data.get("language_code")),
        )
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise InvalidInitData("invalid_user") from exc


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) else None
