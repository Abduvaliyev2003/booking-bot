import hashlib
import hmac
import json
from urllib.parse import urlencode

import pytest

from app.api.auth import InvalidInitData, validate_init_data
from app.api.deps import enforce_rate_limit, get_user
from app.api.main import app
from tests.api.helpers import api_client


BOT_TOKEN = "123456:local-test-token"


def signed_init_data(*, auth_date: int = 1_700_000_000) -> str:
    values = {
        "auth_date": str(auth_date),
        "query_id": "AAE-test-query",
        "user": json.dumps({"id": 42, "first_name": "Test", "username": "tester"}, separators=(",", ":")),
    }
    check_string = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


def test_valid_init_data_returns_verified_user() -> None:
    user = validate_init_data(signed_init_data(), BOT_TOKEN, now=1_700_000_100)
    assert user.id == 42
    assert user.first_name == "Test"
    assert user.username == "tester"


def test_tampered_init_data_is_rejected() -> None:
    tampered = signed_init_data().replace("first_name%22%3A%22Test", "first_name%22%3A%22Evil")
    with pytest.raises(InvalidInitData, match="invalid_hash"):
        validate_init_data(tampered, BOT_TOKEN, now=1_700_000_100)


def test_expired_init_data_is_rejected() -> None:
    with pytest.raises(InvalidInitData, match="init_data_expired"):
        validate_init_data(signed_init_data(auth_date=1_700_000_000), BOT_TOKEN, now=1_700_003_601)


@pytest.mark.asyncio
async def test_invalid_tma_header_returns_standard_401() -> None:
    client = api_client()
    app.dependency_overrides.pop(get_user, None)
    app.dependency_overrides.pop(enforce_rate_limit, None)
    response = await client.get("/api/business", headers={
        "Authorization": "tma auth_date=1&user=%7B%7D&hash=bad",
        "X-Business-Slug": "clinic",
    })
    await client.aclose()
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
