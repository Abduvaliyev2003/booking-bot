import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

Translator = Callable[..., str]


@lru_cache(maxsize=1)
def load_catalogs() -> dict[str, dict[str, str]]:
    locale_dir = Path(__file__).resolve().parents[1] / "locales"
    return {
        language: json.loads((locale_dir / f"{language}.json").read_text(encoding="utf-8"))
        for language in ("uz", "ru")
    }


def translate(language: str, key: str, **values: Any) -> str:
    catalog = load_catalogs().get(language, load_catalogs()["uz"])
    return catalog[key].format(**values) if values else catalog[key]


def translator(language: str) -> Callable[..., str]:
    def t(key: str, **values: Any) -> str:
        return translate(language, key, **values)

    return t
