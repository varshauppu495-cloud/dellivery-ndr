"""Runtime settings. Everything is read from environment variables once at import time.

Tests and the eval harness mutate the module-level ``settings`` object directly.
"""
from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
IST = ZoneInfo("Asia/Kolkata")


def _flag(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _db_url() -> str:
    url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or ""
    if not url:
        # Vercel's filesystem is read-only except /tmp (and /tmp is NOT durable).
        # Use a hosted Postgres (DATABASE_URL) in production.
        if os.environ.get("VERCEL"):
            return "sqlite:////tmp/dellivery.db"
        return f"sqlite:///{ROOT / 'dellivery.db'}"
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


@dataclass
class Settings:
    database_url: str = field(default_factory=_db_url)
    # TMS
    tms_base_url: str = os.environ.get("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/")
    tms_api_key: str = os.environ.get("TMS_API_KEY", "")
    tms_rpm: int = int(os.environ.get("TMS_RPM", "28"))  # hard limit is 30/min/key; keep headroom
    tms_max_retries: int = int(os.environ.get("TMS_MAX_RETRIES", "6"))
    tms_backoff_base: float = float(os.environ.get("TMS_BACKOFF_BASE", "0.5"))
    tms_timeout: float = float(os.environ.get("TMS_TIMEOUT", "15"))
    tms_transport: Any = None  # injected in tests / eval harness (httpx transport)
    # Test hooks (must be switched on explicitly)
    eval_hooks: bool = _flag("EVAL_HOOKS")
    # LLM
    anthropic_api_key: str = os.environ.get("ANTHROPIC_API_KEY", "")
    llm_model: str = os.environ.get("LLM_MODEL", "claude-haiku-5-5")
    llm_mode: str = os.environ.get("LLM_MODE", "auto")  # auto | off
    llm_timeout: float = float(os.environ.get("LLM_TIMEOUT", "12"))
    llm_client: Any = None  # injected in tests
    # Cost model (all in INR). Override with the real contract numbers.
    usd_inr: float = float(os.environ.get("USD_INR", "86"))
    price_in_per_mtok_usd: float = float(os.environ.get("PRICE_IN_PER_MTOK_USD", "1.0"))
    price_out_per_mtok_usd: float = float(os.environ.get("PRICE_OUT_PER_MTOK_USD", "5.0"))
    channel_cost_per_msg_inr: float = float(os.environ.get("CHANNEL_COST_PER_MSG_INR", "0.35"))
    # Ops
    console_token: str = os.environ.get("CONSOLE_TOKEN", "")
    ops_contact: str = os.environ.get("OPS_CONTACT", "Dellivery Ops (ops@dellivery.example)")
    public_base_url: str = os.environ.get("PUBLIC_BASE_URL", "")
    reminder_after_minutes: int = int(os.environ.get("REMINDER_AFTER_MINUTES", "30"))
    handoff_after_minutes: int = int(os.environ.get("HANDOFF_AFTER_MINUTES", "120"))
    max_new_conversations_per_poll: int = int(os.environ.get("MAX_NEW_CONV_PER_POLL", "200"))
    phone_salt: str = os.environ.get("PHONE_SALT", "dellivery-pilot")


settings = Settings()

# Injectable clock so tests can pin "today" (IST).
_clock: Optional[Callable[[], datetime]] = None


def now_ist() -> datetime:
    return _clock() if _clock else datetime.now(IST)


def set_clock(fn: Optional[Callable[[], datetime]]) -> None:
    global _clock
    _clock = fn
