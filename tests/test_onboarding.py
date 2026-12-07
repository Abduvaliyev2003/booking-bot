import json
from pathlib import Path
import sys
import types
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.dialects import postgresql

from app.repositories.customer import CustomerRepository
from app.utils.commands import _commands
from app.utils.i18n import translator
from app.utils.qr import make_qr_png
from app.handlers.help import send_help
from app.handlers.admin.menu import send_link


class _Rows:
    def all(self):
        return []


class _Session:
    def __init__(self):
        self.statement = None

    async def execute(self, statement):
        self.statement = statement
        return _Rows()


@pytest.mark.asyncio
async def test_recent_customer_business_query_filters_visits_and_limits():
    session = _Session()
    await CustomerRepository(session).businesses_for_telegram_user(123, limit=5)
    sql = str(session.statement.compile(dialect=postgresql.dialect()))
    assert "customers.tg_id" in sql and "customers.is_active" in sql
    assert "businesses.status" in sql
    assert "bookings.start_at <" in sql
    literal_sql = str(session.statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert "bookings.status IN" in sql
    assert "'done', 'confirmed'" in literal_sql
    assert "last_visit DESC NULLS LAST" in sql
    assert list(session.statement.compile(dialect=postgresql.dialect()).params.values())[-1] == 5


def test_help_copy_is_available_in_uzbek_and_russian():
    for language in ("uz", "ru"):
        t = translator(language)
        assert "<b>" in t("help_customer")
        assert "/book" in t("help_customer")
        assert "/today" in t("help_admin")
        assert "/sa_stats" in t("help_superadmin")


def test_command_menu_contains_role_specific_commands_and_locales():
    assert [item.command for item in _commands("uz")] == ["start", "book", "mybookings", "language", "help"]
    assert "link" in [item.command for item in _commands("ru", admin=True)]
    assert "sa_payments" in [item.command for item in _commands("uz", admin=True, superadmin=True)]
    assert _commands("uz")[0].description != _commands("ru")[0].description


def test_locale_json_catalogs_are_valid_and_have_unknown_reply():
    root = Path(__file__).parents[1] / "app" / "locales"
    for language in ("uz", "ru"):
        data = json.loads((root / f"{language}.json").read_text(encoding="utf-8"))
        assert data["unknown_message"]
        assert "{date}" in data["start_recent_business_with_visit"]


def test_qr_helper_returns_png_bytes_in_memory(monkeypatch):
    class FakeQr:
        def save(self, output, **options):
            assert options == {"kind": "png", "scale": 10, "border": 4, "dark": "black", "light": "white"}
            output.write(b"\x89PNG\r\n\x1a\nencoded")

    fake_segno = types.SimpleNamespace(make=lambda link, error: FakeQr() if link == "https://example.test" and error == "M" else None)
    monkeypatch.setitem(sys.modules, "segno", fake_segno)
    png = make_qr_png("https://example.test")
    assert png.startswith(b"\x89PNG\r\n\x1a\n")


@pytest.mark.asyncio
async def test_help_varies_by_business_and_superadmin_role(monkeypatch):
    from app.handlers import help as help_handler
    class AdminRepo:
        def __init__(self, _session):
            pass

        async def businesses_for_user(self, _tg_id):
            return [object()] if _tg_id == 2 else []

    monkeypatch.setattr(help_handler, "BusinessUserRepository", AdminRepo)
    monkeypatch.setattr(help_handler, "get_settings", lambda: types.SimpleNamespace(superadmin_ids=[3], support_username=None))
    for tg_id, has_admin, has_superadmin in ((1, False, False), (2, True, False), (3, False, True)):
        message = types.SimpleNamespace(answer=AsyncMock())
        await send_help(message, object(), tg_id, translator("uz"))
        text = message.answer.await_args.args[0]
        assert ("/today" in text) is has_admin
        assert ("/sa_stats" in text) is has_superadmin


@pytest.mark.asyncio
async def test_link_reports_missing_bot_username_without_throwing(monkeypatch):
    from app.handlers.admin import menu

    monkeypatch.setattr(menu, "get_settings", lambda: types.SimpleNamespace(bot_username=None, miniapp_name=None))
    message = types.SimpleNamespace(answer=AsyncMock())

    class Bot:
        async def get_me(self):
            raise RuntimeError("not configured")

    business = types.SimpleNamespace(id=5, slug="demo")
    await send_link(message, business, Bot(), translator("uz"))
    assert message.answer.await_args.args[0] == translator("uz")("link_unavailable")
