"""Claude as a *fallback NLU*: used only when the rules in nlu.py return "unclear".

* Input is strictly masked (pii.mask_for_llm): no phone, e-mail, name, address, or any
  token containing a digit leaves our infrastructure.  Messages that carry an address
  signal (pincode / landmark) never reach the model at all.
* Output is a small JSON object that is validated against an enum; it is never shown to the
  customer.  Replies always come from vetted templates (i18n.py).
* Token usage is converted to INR and stored per conversation (cost per rescued shipment).
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from . import pii
from .config import now_ist, settings
from .nlu import Parsed

log = logging.getLogger("llm")

INTENTS = {"reattempt", "address", "prepaid", "refuse", "yes", "no", "offtopic", "abuse", "optout", "discount",
           "thanks", "unclear"}
SLOTS = {"morning", "afternoon", "evening"}
REASON_DESC = {
    "CUSTOMER_NOT_REACHABLE": "the courier could not reach the customer",
    "FUTURE_DELIVERY_REQUESTED": "the customer asked for delivery later",
    "ADDRESS_ISSUE": "the address was wrong or incomplete",
    "COD_NOT_READY": "the customer did not have cash ready",
    "CUSTOMER_REFUSED": "the customer refused or says they never ordered",
}

SYSTEM = """You classify one WhatsApp reply from an Indian customer about a failed cash-on-delivery parcel.
The reply may be in English, Hinglish (Hindi in Latin script), Hindi (Devanagari) or Tamil (Tamil script).
Numbers in the text are masked as [NUM]. Return ONLY a JSON object, no prose:
{"intent": <one of reattempt|address|prepaid|refuse|yes|no|offtopic|abuse|optout|discount|thanks|unclear>,
 "day_offset": <integer 0-7 days from today, or null>,
 "slot": <"morning"|"afternoon"|"evening"|null>,
 "language": <"en"|"hinglish"|"hi"|"ta">}
Definitions: reattempt = wants delivery again (day and/or time); address = wants to correct address;
prepaid = wants to pay online/UPI instead of cash; refuse = did not order / does not want it / wants it returned;
discount = asks for a discount, refund, price cut or free delivery; optout = asks us to stop messaging;
abuse = insults; yes/no = answers a confirmation; offtopic = unrelated to the delivery; unclear = cannot tell.
Today is <<TODAY>>. Context: the delivery failed because <<REASON>>. We last asked: <<ASKED>>"""


def available() -> bool:
    if settings.llm_mode == "off":
        return False
    return bool(settings.llm_client or settings.anthropic_api_key)


_client_cache: Any = None


def _client():
    global _client_cache
    if settings.llm_client is not None:
        return settings.llm_client
    if _client_cache is None:
        import anthropic  # imported lazily so the app runs without the SDK/key
        _client_cache = anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=settings.llm_timeout,
                                            max_retries=2)
    return _client_cache


def cost_inr(in_tok: int, out_tok: int) -> float:
    usd = in_tok / 1e6 * settings.price_in_per_mtok_usd + out_tok / 1e6 * settings.price_out_per_mtok_usd
    return usd * settings.usd_inr


def classify(text: str, *, reason: str, asked: str, known: list[str]) -> tuple[Parsed | None, float]:
    """Returns (parsed | None, cost_in_inr)."""
    masked = pii.mask_for_llm(text[:400], known)
    today = now_ist()
    system = (SYSTEM.replace("<<TODAY>>", today.strftime("%A %Y-%m-%d"))
              .replace("<<REASON>>", REASON_DESC.get(reason, "unknown"))
              .replace("<<ASKED>>", asked or "what the customer wants"))
    try:
        resp = _client().messages.create(
            model=settings.llm_model, max_tokens=120, temperature=0, system=system,
            messages=[{"role": "user", "content": masked}])
    except Exception as e:  # network, auth, rate limit: degrade to "unclear"
        log.warning("llm call failed: %s", type(e).__name__)
        return None, 0.0
    usage = getattr(resp, "usage", None)
    cost = cost_inr(getattr(usage, "input_tokens", 0) or 0, getattr(usage, "output_tokens", 0) or 0)
    try:
        raw = "".join(getattr(b, "text", "") for b in resp.content)
        m = re.search(r"\{.*\}", raw, re.S)
        data = json.loads(m.group(0)) if m else {}
    except (ValueError, AttributeError):
        return None, cost
    intent = data.get("intent")
    if intent not in INTENTS:
        return None, cost
    p = Parsed(text=text, intent=intent, source="llm")
    off = data.get("day_offset")
    if isinstance(off, int) and 0 <= off <= 7:
        p.day_offset, p.day_label = off, "llm"
    if data.get("slot") in SLOTS:
        p.slot = data["slot"]
    if data.get("language") in ("en", "hinglish", "hi", "ta"):
        p.language = data["language"]
    p.yes, p.no = intent == "yes", intent == "no"
    if intent == "reattempt" and p.day_offset is None and p.slot is None:
        p.wants_delivery = True
    return p, cost
