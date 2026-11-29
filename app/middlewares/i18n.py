import json
from pathlib import Path
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware


class LocaleMiddleware(BaseMiddleware):
    def __init__(self) -> None:
        root = Path(__file__).resolve().parents[1] / "locales"
        self.messages = {lang: json.loads((root / f"{lang}.json").read_text(encoding="utf-8")) for lang in ("uz", "ru")}

    async def __call__(self, handler: Callable[[Any, dict[str, Any]], Awaitable[Any]], event: Any, data: dict[str, Any]) -> Any:
        user = data.get("event_from_user")
        lang = "uz"
        if user is not None:
            state = data.get("state")
            if state:
                saved = await state.get_data()
                lang = saved.get("language", "uz")
            if lang not in self.messages:
                lang = "uz"
        data["lang"] = lang
        data["tr"] = self.messages[lang]
        return await handler(event, data)
