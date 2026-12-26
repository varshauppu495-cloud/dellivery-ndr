"""Per-brand configuration (tone, allowed actions, languages) from config/brands.json."""
from __future__ import annotations

import json
from functools import lru_cache

from .config import ROOT

ALL_ACTIONS = ["reattempt", "address_update", "prepaid", "rto"]
ALL_LANGS = ["en", "hinglish", "hi", "ta"]


@lru_cache(maxsize=1)
def _load() -> dict:
    try:
        return json.loads((ROOT / "config" / "brands.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def reload() -> None:
    _load.cache_clear()


def brand_config(brand: str) -> dict:
    cfg = _load()
    base = {"tone": "friendly", "allowed_actions": ALL_ACTIONS, "languages": ALL_LANGS}
    base.update({k: v for k, v in cfg.get("default", {}).items() if not k.startswith("_")})
    base.update({k: v for k, v in cfg.get(brand, {}).items() if not k.startswith("_")})
    return base


def all_brand_configs() -> dict:
    return {k: brand_config(k) for k in _load() if not k.startswith("_")}
