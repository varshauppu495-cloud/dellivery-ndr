"""PII handling: masking for LLM prompts and logs, phone hashing for the opt-out list.

Policy (see docs/discovery.md):
* Nothing the model sees contains a phone number, e-mail, customer name, the stored
  address, or any digit sequence (house numbers, pincodes).  Customer free text is only
  sent to the LLM when the rules NLU could not classify it AND it contains no address
  signal (pincode / landmark marker), and then only in this masked form.
* Application logs pass through ``LogMaskFilter``.
* The console shows phones as ``XXXXXX1234``.
"""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Iterable

from .config import settings

PHONE_RE = re.compile(r"(?<![\w])(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
LONG_DIGITS_RE = re.compile(r"\d{5,}")
ANY_DIGITS_TOKEN_RE = re.compile(r"\S*\d\S*")


def normalize_phone(phone: str | None) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return digits[-10:]


def phone_hash(phone: str | None) -> str:
    return hashlib.sha256((settings.phone_salt + normalize_phone(phone)).encode()).hexdigest()


def mask_phone(phone: str | None) -> str:
    p = normalize_phone(phone)
    return ("X" * (len(p) - 4) + p[-4:]) if len(p) >= 4 else "XXXX"


def mask_text(text: str, known: Iterable[str] = ()) -> str:
    """Light masking used for logs: phones, e-mails and any known sensitive strings."""
    out = text or ""
    for k in known:
        if k and len(k) >= 3:
            out = re.sub(re.escape(k), "[REDACTED]", out, flags=re.I)
    out = EMAIL_RE.sub("[EMAIL]", out)
    out = PHONE_RE.sub("[PHONE]", out)
    out = LONG_DIGITS_RE.sub("[NUM]", out)
    return out


def mask_for_llm(text: str, known: Iterable[str] = ()) -> str:
    """Strict masking for anything that leaves our infrastructure.

    Removes known names/addresses, phones, e-mails and every token containing a digit.
    """
    out = mask_text(text, known)
    out = ANY_DIGITS_TOKEN_RE.sub("[NUM]", out)
    return out


class LogMaskFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # pragma: no cover
            return True
        record.msg = mask_text(msg)
        record.args = ()
        return True


def install_log_filter() -> None:
    root = logging.getLogger()
    if not any(isinstance(f, LogMaskFilter) for f in root.filters):
        root.addFilter(LogMaskFilter())
    for h in root.handlers:
        if not any(isinstance(f, LogMaskFilter) for f in h.filters):
            h.addFilter(LogMaskFilter())
