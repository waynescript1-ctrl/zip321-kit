"""kk / ru / en strings of the `privacy` and `monitor` commands (zip321/messages_cli.json)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

LANGS = ("en", "ru", "kk")


@lru_cache(maxsize=1)
def messages() -> dict:
    return json.loads((Path(__file__).with_name("messages_cli.json")).read_text(encoding="utf-8"))


def t(section: str, key: str, lang: str = "en", **params) -> str:
    entry = messages()[section][key]
    return entry.get(lang, entry["en"]).format(**params)


__all__ = ["LANGS", "messages", "t"]
