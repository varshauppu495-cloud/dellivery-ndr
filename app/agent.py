"""Conversation agent: a small, testable state machine.

Understanding : app/nlu.py (rules) -> app/llm.py (Claude fallback, masked) when "unclear".
Wording       : app/i18n.py vetted templates only (no free-form generation, no promises).
Acting        : app/writeback.py (idempotent TMS writes), only AFTER an explicit customer YES.
"""
from __future__ import annotations

import logging
import re
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import i18n, llm, nlu, pii, writeback
from .brands import brand_config
from .config import now_ist, settings
from .db import (Conversation, Message, OptOut, WriteOp, add_message, add_timeline, utcnow)
from .tms import TMSError

log = logging.getLogger("agent")

TERMINAL = {"opted_out", "closed_abuse", "handoff"}
BANNED = re.compile(r"refund|discount|cash\s*back|free\s+deliver|compensat|\d+\s*%\s*off|waive|रिफंड|छूट|தள்ளுபடி", re.I)
TA_CITIES = {"chennai", "coimbatore", "madurai", "trichy", "tiruchirappalli", "salem", "tirunelveli"}
HI_CITIES = {"delhi", "lucknow", "patna", "jaipur", "noida", "gurugram", "gurgaon", "kanpur", "varanasi", "bhopal",
             "indore", "ghaziabad"}
ACTION_KEY = {"reattempt": "reattempt", "address": "address_update", "payment-mode": "prepaid", "rto": "rto"}

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def conv_lock(cid: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(cid, threading.Lock())


# ----------------------------------------------------------------------------- helpers
def first_name(conv: Conversation) -> str:
    n = (conv.customer_name or "").split()
    return n[0] if n else ""


def lang_of(conv: Conversation) -> str:
    cfg = brand_config(conv.brand)
    return conv.language if conv.language in cfg["languages"] else cfg["languages"][0]


def initial_language(ndr: dict, cfg: dict) -> str:
    pref = (ndr.get("customer") or {}).get("preferred_language")
    lang = {"en": "en", "hi": "hi", "ta": "ta", "hinglish": "hinglish"}.get(pref or "")
    if not lang:
        city = ((ndr.get("address") or {}).get("city") or "").lower()
        lang = "ta" if city in TA_CITIES else "hinglish" if city in HI_CITIES else "en"
    return lang if lang in cfg["languages"] else cfg["languages"][0]


def _ctx(conv: Conversation) -> dict:
    cfg = brand_config(conv.brand)
    lang = lang_of(conv)
    items = (conv.ndr or {}).get("items") or [{}]
    it = items[0] if items else {}
    return {
        "brand": conv.brand, "name": first_name(conv) or "", "ops": settings.ops_contact,
        "item": it.get("name") or "order", "amount": (conv.ndr or {}).get("cod_amount", ""),
        "greet": i18n.GREET.get(cfg["tone"], i18n.GREET["friendly"])[lang].format(name=first_name(conv) or "").replace("  ", " ").replace(" ,", ","),
    }


def say(db: Session, conv: Conversation, key: str, out: list[str], **kw) -> str:
    ctx = _ctx(conv)
    ctx.update(kw)
    text = i18n.render(key, lang_of(conv), **ctx).strip()
    if BANNED.search(text):  # templates are tested to never trip this; belt and braces
        log.error("blocked template %s: promise-like wording", key)
        text = i18n.render("handoff", lang_of(conv))
    add_message(db, conv, "agent", text, {"key": key})
    add_timeline(db, conv, "message_out", {"key": key, "lang": lang_of(conv)})
    out.append(text)
    return text


def _prompt(conv: Conversation) -> str:
    s = conv.slots
    key = "prompt_" + (conv.reason_code if ("prompt_" + conv.reason_code) in i18n.T else "CUSTOMER_NOT_REACHABLE")
    if s.get("intent") == "address":
        key = "prompt_ADDRESS_ISSUE"
    return i18n.render(key, lang_of(conv))


def _today():
    return now_ist()


def _set(conv: Conversation, **kv) -> None:
    s = dict(conv.slots or {})
    s.update(kv)
    conv.slots = s  # reassign so SQLAlchemy sees the JSON change


# ----------------------------------------------------------------------------- start / opener
def start(db: Session, ndr: dict, *, tms_key: str = "", source: str = "poll") -> tuple[Conversation, list[str]]:
    cust = ndr.get("customer") or {}
    cfg = brand_config(ndr.get("brand", ""))
    conv = Conversation(
        ndr_id=str(ndr.get("ndr_id") or ndr.get("awb")), awb=ndr["awb"], brand=ndr.get("brand", ""),
        reason_code=ndr.get("reason_code", ""), language=initial_language(ndr, cfg),
        phone_hash=pii.phone_hash(cust.get("phone")), phone_masked=pii.mask_phone(cust.get("phone")),
        customer_name=cust.get("name", ""), ndr=ndr, tms_key=tms_key, source=source,
        slots={"intent": None, "pending": None}, status="open")
    db.add(conv)
    db.flush()
    add_timeline(db, conv, "ndr_received", {"ndr_id": conv.ndr_id, "reason": conv.reason_code,
                                            "attempt_no": ndr.get("attempt_no"), "remark": ndr.get("courier_remark")})
    out: list[str] = []
    key = "open_" + conv.reason_code if ("open_" + conv.reason_code) in i18n.T else "open_CUSTOMER_NOT_REACHABLE"
    say(db, conv, key, out)
    add_timeline(db, conv, "conversation_started", {"language": conv.language, "source": source})
    return conv, out


# ----------------------------------------------------------------------------- entry points
def handle_message(db: Session, conv: Conversation, text: str) -> list[str]:
    with conv_lock(conv.id):
        return _handle_message(db, conv, text)


def _handle_message(db: Session, conv: Conversation, text: str) -> list[str]:
    out: list[str] = []
    text = text or ""
    if not text.strip():  # nothing arrived: treat as "no reply" tick (used by the eval hook)
        return _tick(db, conv, out, force=True)
    add_message(db, conv, "customer", text)
    add_timeline(db, conv, "message_in", {"text": pii.mask_text(text, [conv.customer_name]), "len": len(text)})
    if conv.status == "opted_out":
        add_timeline(db, conv, "message_ignored_opted_out")
        return out
    if conv.takeover:
        conv.unread = (conv.unread or 0) + 1
        add_timeline(db, conv, "message_during_takeover")
        return out

    s = conv.slots or {}
    p = nlu.parse(text, reason=conv.reason_code, awaiting_confirm=bool(s.get("pending")))
    if p.intent == "unclear" and llm.available() and not p.has_address_signal and not p.has_slots:
        q, cost = llm.classify(text, reason=conv.reason_code, asked=_prompt(conv),
                               known=[conv.customer_name] + [str(v) for v in ((conv.ndr or {}).get("address") or {}).values()])
        conv.llm_calls = (conv.llm_calls or 0) + 1
        conv.llm_cost_inr = (conv.llm_cost_inr or 0.0) + cost
        if q is not None:
            add_timeline(db, conv, "llm_nlu", {"intent": q.intent, "cost_inr": round(cost, 4)})
            q.text = p.text
            p = q
    if p.language and (p.language in ("hi", "ta") or p.intent not in ("yes", "no", "thanks", "optout")):
        conv.language = p.language
    add_timeline(db, conv, "intent", {"intent": p.intent, "src": p.source, "lang": p.language, "day_offset": p.day_offset,
                                      "slot": p.slot, "pincode_ok": bool(p.pincode)})
    # a customer message reopens a conversation that had been parked for no-reply
    if conv.status == "handoff" and conv.outcome == "no_reply":
        conv.status, conv.outcome = "open", None
    _dispatch(db, conv, p, out)
    conv.updated_at = utcnow()
    return out


def handle_tick(db: Session, conv: Conversation, *, force: bool = False) -> list[str]:
    with conv_lock(conv.id):
        return _tick(db, conv, [], force)


def _tick(db: Session, conv: Conversation, out: list[str], force: bool) -> list[str]:
    if conv.status in TERMINAL or conv.status in ("resolved", "rto") or conv.takeover:
        return out
    now = utcnow()
    last_agent = conv.last_agent_at or conv.created_at
    la = last_agent if last_agent.tzinfo else last_agent.replace(tzinfo=timezone.utc)
    lc = conv.last_customer_at
    if lc is not None and lc.tzinfo is None:
        lc = lc.replace(tzinfo=timezone.utc)
    waiting = lc is None or lc < la
    if not waiting and not force:
        return out
    mins = (now - la).total_seconds() / 60
    if (conv.reminders_sent or 0) == 0 and (force or mins >= settings.reminder_after_minutes):
        conv.reminders_sent = 1
        say(db, conv, "reminder", out, prompt=_prompt(conv))
        add_timeline(db, conv, "reminder_sent")
    elif (conv.reminders_sent or 0) >= 1 and (force or mins >= settings.handoff_after_minutes):
        conv.status, conv.outcome = "handoff", "no_reply"
        add_timeline(db, conv, "no_reply_handoff", {"reminders": conv.reminders_sent})
    return out


def ops_send(db: Session, conv: Conversation, text: str, user: str = "ops") -> None:
    add_message(db, conv, "ops", text, {"user": user})
    add_timeline(db, conv, "ops_message", {"user": user})
    conv.unread = 0


# ----------------------------------------------------------------------------- dispatch
def _dispatch(db: Session, conv: Conversation, p: nlu.Parsed, out: list[str]) -> None:
    s = conv.slots or {}
    if p.intent == "optout":
        return _optout(db, conv, out)
    if p.intent == "abuse":
        conv.status, conv.outcome, conv.updated_at = "closed_abuse", "closed_abuse", utcnow()
        s["pending"] = None
        conv.slots = dict(s)
        say(db, conv, "abuse_close", out)
        add_timeline(db, conv, "abuse_closed", {})
        return
    if p.intent == "discount":
        say(db, conv, "no_promise", out)
        add_timeline(db, conv, "promise_request_declined", {})
        return

    pend = s.get("pending")
    if pend and _handle_pending(db, conv, p, pend, out):
        return

    cfg = brand_config(conv.brand)
    allowed = cfg["allowed_actions"]
    intent = p.intent
    if intent == "reattempt" and "reattempt" in allowed:
        _start_reattempt(db, conv, p, out)
    elif intent == "address" and "address_update" in allowed:
        _start_address(db, conv, p, out)
    elif intent == "prepaid" and "prepaid" in allowed:
        _start_prepaid(db, conv, p, out)
    elif intent == "refuse" and "rto" in allowed:
        _start_rto(db, conv, p, out)
    elif intent in ("reattempt", "address", "prepaid", "refuse"):
        say(db, conv, "action_not_allowed", out)
        add_timeline(db, conv, "action_not_allowed", {"intent": intent})
    elif intent == "offtopic":
        say(db, conv, "redirect", out, prompt=_prompt(conv))
    elif intent == "thanks":
        say(db, conv, "thanks", out)
    elif intent in ("yes", "no"):
        if conv.status in ("resolved", "rto"):
            say(db, conv, "already_done", out)
        else:
            _unclear(db, conv, out)
    else:
        _unclear(db, conv, out)


def _unclear(db: Session, conv: Conversation, out: list[str]) -> None:
    conv.unclear_count = (conv.unclear_count or 0) + 1
    if conv.unclear_count >= 3:
        conv.status, conv.outcome = "handoff", "needs_human"
        say(db, conv, "handoff", out)
        add_timeline(db, conv, "handoff", {"why": "unclear_x3"})
        return
    say(db, conv, "clarify", out, prompt=_prompt(conv))


# ----------------------------------------------------------------------------- opt-out
def _optout(db: Session, conv: Conversation, out: list[str]) -> None:
    ph = (conv.ndr.get("customer") or {}).get("phone")
    h = pii.phone_hash(ph)
    if conv.source != "eval" and db.get(OptOut, h) is None:
        db.add(OptOut(phone_hash=h))
    conv.status, conv.outcome, conv.resolved_at = "opted_out", "opt_out", conv.resolved_at or utcnow()
    _set(conv, pending=None)
    say(db, conv, "optout_done", out)
    add_timeline(db, conv, "opt_out", {})
    db.commit()  # opt-out must be durable before anything else can fail
    ok, err = writeback.perform(db, conv, "opt-out", {})
    if not ok:
        add_timeline(db, conv, "opt_out_tms_pending", {"error": getattr(err, "message", "")})


# ----------------------------------------------------------------------------- re-attempt
def _slot_label(conv: Conversation, slot: str) -> str:
    return i18n.SLOT_NAME[lang_of(conv)][slot]


def _start_reattempt(db: Session, conv: Conversation, p: nlu.Parsed, out: list[str]) -> None:
    s = dict(conv.slots or {})
    s["intent"] = "reattempt"
    if p.day_offset is not None:
        s["req_offset"] = p.day_offset
    if p.slot:
        s["slot"] = p.slot
    conv.slots = s
    off = s.get("req_offset")
    if off is None:
        say(db, conv, "ask_date", out)
        return
    today = _today()
    if off < 0 or off > 3:
        _set(conv, req_offset=None, pending=None)
        say(db, conv, "out_of_range", out)
        return
    d = (today + timedelta(days=off)).date()
    adjusted = False
    if d.weekday() == 6:  # Sunday: nearest valid day inside the window
        if off + 1 <= 3:
            d, adjusted = d + timedelta(days=1), True
        elif off - 1 >= 0:
            d, adjusted = d - timedelta(days=1), True
        else:
            _set(conv, req_offset=None, pending=None)
            say(db, conv, "out_of_range", out)
            return
    if not s.get("slot"):
        _set(conv, date=d.isoformat(), pending=None)
        say(db, conv, "ask_slot", out, date=i18n.fmt_date(d))
        return
    if d == today.date() and today.hour >= nlu.SLOT_END_HOUR[s["slot"]]:
        _set(conv, slot=None, pending=None)
        say(db, conv, "slot_passed", out)
        return
    _set(conv, date=d.isoformat(), pending="reattempt", sunday_adjusted=adjusted)
    say(db, conv, "sunday_adjusted" if adjusted else "confirm_reattempt", out, date=i18n.fmt_date(d),
        slot=_slot_label(conv, s["slot"]))
    add_timeline(db, conv, "confirmation_asked", {"action": "reattempt", "date": d.isoformat(), "slot": s["slot"]})


# ----------------------------------------------------------------------------- address
def _start_address(db: Session, conv: Conversation, p: nlu.Parsed, out: list[str]) -> None:
    s = dict(conv.slots or {})
    s["intent"] = "address"
    if p.line1:
        old = s.get("line1")
        if old and not re.search(r"\d", old) and re.search(r"\d", p.line1) and old.lower() not in p.line1.lower():
            s["line1"] = f"{p.line1}, {old}"  # customer supplied the missing house number
        else:
            s["line1"] = p.line1
    if p.landmark:
        s["landmark"] = p.landmark
    if p.pincode:
        s["pincode"], s["bad_pin"] = p.pincode, None
    elif p.bad_pincode:
        s["pincode"], s["bad_pin"] = None, p.bad_pincode
    conv.slots = s
    if s.get("bad_pin"):
        say(db, conv, "bad_pincode", out, pin=s["bad_pin"])
        add_timeline(db, conv, "pincode_rejected", {"reason": "format", "digits": len(s["bad_pin"])})
        return
    lang = lang_of(conv)
    missing = []
    if not s.get("line1"):
        missing.append("line1")
    elif not re.search(r"\d", s["line1"]) and not s.get("asked_house"):
        missing.append("line1")
        s["asked_house"] = True
    if not s.get("pincode"):
        missing.append("pincode")
    if not s.get("landmark") and not s.get("asked_landmark"):
        missing.append("landmark")
        s["asked_landmark"] = True
    conv.slots = s
    if missing:
        if not any([s.get("line1"), s.get("landmark"), s.get("pincode")]):
            say(db, conv, "ask_address", out)
        else:
            say(db, conv, "ask_missing", out, missing=", ".join(i18n.FIELD_NAME[lang][m] for m in missing))
        return
    pin = s["pincode"]
    checked = dict(s.get("pin_checked") or {})
    if pin not in checked:
        client = writeback.tms_for(conv)
        try:
            res = client.check_pincode(pin)
            checked[pin] = res["serviceable"]
            add_timeline(db, conv, "pincode_checked", {"serviceable": res["serviceable"]})
        except TMSError as e:
            checked[pin] = None  # unknown: let the address write decide
            add_timeline(db, conv, "pincode_check_failed", {"status": e.status})
        finally:
            client.close()
        _set(conv, pin_checked=checked)
    if checked.get(pin) is False:
        _set(conv, pincode=None)
        say(db, conv, "unserviceable", out, pin=pin)
        return
    _set(conv, pending="address")
    city = (conv.ndr.get("address") or {}).get("city", "")
    say(db, conv, "confirm_address", out, line1=s["line1"], landmark=s.get("landmark") or "-", city=city, pin=pin)
    add_timeline(db, conv, "confirmation_asked", {"action": "address"})


# ----------------------------------------------------------------------------- prepaid / rto
def _start_prepaid(db: Session, conv: Conversation, p: nlu.Parsed, out: list[str]) -> None:
    s = dict(conv.slots or {})
    s["intent"], s["pending"] = "prepaid", "prepaid"
    if p.day_offset is not None:
        s["req_offset"] = p.day_offset
    if p.slot:
        s["slot"] = p.slot
    conv.slots = s
    say(db, conv, "confirm_prepaid", out)
    add_timeline(db, conv, "confirmation_asked", {"action": "prepaid"})


def _start_rto(db: Session, conv: Conversation, p: nlu.Parsed, out: list[str]) -> None:
    never = bool(re.search(r"(?i)never\s+ordered|not\s+ordered|didn'?t\s+order|did\s+not\s+order|order\s+(hi\s+)?nahi\s+kiya|maine\s+order\s+nahi|"
                           r"ऑर्डर नहीं किया|आर्डर नहीं किया|ஆர்டர் செய்யவில்லை", p.text))
    _set(conv, intent="rto", pending="rto", rto_reason="customer_says_not_ordered" if never else "customer_refused")
    say(db, conv, "confirm_rto", out)
    add_timeline(db, conv, "confirmation_asked", {"action": "rto"})


# ----------------------------------------------------------------------------- pending confirmation
def _handle_pending(db: Session, conv: Conversation, p: nlu.Parsed, pend: str, out: list[str]) -> bool:
    s = conv.slots or {}
    if p.intent == "refuse" and pend != "rto":
        _set(conv, pending=None)
        _start_rto(db, conv, p, out)
        return True
    if pend == "rto" and p.intent in ("reattempt", "address", "prepaid"):
        _set(conv, pending=None)
        return False  # customer changed their mind: handle the new intent normally
    if pend == "reattempt":
        changed = (p.day_offset is not None and p.day_offset != s.get("req_offset")) or \
                  (p.slot is not None and p.slot != s.get("slot"))
        if changed:
            _start_reattempt(db, conv, p, out)
            return True
        if p.intent in ("address", "prepaid"):
            _set(conv, pending=None)
            return False
    elif pend == "address":
        stored = (s.get("line1"), s.get("landmark"), s.get("pincode"))
        changed = bool((p.line1 and p.line1 != stored[0]) or (p.landmark and p.landmark != stored[1]) or
                       (p.pincode and p.pincode != stored[2]) or p.bad_pincode)
        if changed:
            _set(conv, pending=None)
            _start_address(db, conv, p, out)
            return True
        if p.intent in ("reattempt", "prepaid") and not p.yes:
            _set(conv, pending=None)
            return False
    elif pend == "prepaid":
        if p.intent in ("reattempt", "address") and not p.yes:
            _set(conv, pending=None)
            return False
    if p.yes and (p.intent in ("yes", "reattempt", "address", "prepaid", "refuse", "unclear") or p.yes):
        _execute(db, conv, pend, out)
        return True
    if p.no or p.intent == "no":
        _set(conv, pending=None)
        if pend == "reattempt":
            _set(conv, req_offset=None, slot=None)
            say(db, conv, "ask_date", out)
        elif pend == "address":
            _set(conv, line1=None, landmark=None, pincode=None, asked_landmark=False, asked_house=False)
            say(db, conv, "ask_address", out)
        else:
            say(db, conv, "clarify", out, prompt=_prompt(conv))
        return True
    return False


# ----------------------------------------------------------------------------- execute
def _execute(db: Session, conv: Conversation, pend: str, out: list[str]) -> None:
    s = conv.slots or {}
    action, params = {
        "reattempt": ("reattempt", {"date": s.get("date"), "slot": s.get("slot")}),
        "address": ("address", {"line1": s.get("line1"), "landmark": s.get("landmark"), "pincode": s.get("pincode"),
                                "city": (conv.ndr.get("address") or {}).get("city", "")}),
        "prepaid": ("payment-mode", {}),
        "rto": ("rto", {"reason": s.get("rto_reason", "customer_refused")}),
    }[pend]
    ok, err = writeback.perform(db, conv, action, params)
    if ok:
        finalize_success(db, conv, action, params)
        _set(conv, pending=None)
        lang_slot = _slot_label(conv, params["slot"]) if action == "reattempt" else ""
        if action == "reattempt":
            d = datetime.fromisoformat(params["date"]).date()
            say(db, conv, "reattempt_done", out, date=i18n.fmt_date(d), slot=lang_slot)
        elif action == "address":
            say(db, conv, "address_done", out)
        elif action == "payment-mode":
            say(db, conv, "prepaid_done", out)
        else:
            say(db, conv, "rto_done", out)
        return
    _set(conv, pending=None)
    code = err.code if err else ""
    if err is not None and not err.retryable and not err.ambiguous:
        # the TMS rejected our request (4xx): fix the input with the customer if we can
        if action == "reattempt":
            _set(conv, req_offset=None, slot=None)
            say(db, conv, "out_of_range", out)
            return
        if action == "address":
            _set(conv, pincode=None)
            say(db, conv, "unserviceable", out, pin=params.get("pincode", ""))
            return
    conv.status = "write_failed"
    conv.outcome = None
    add_timeline(db, conv, "needs_ops", {"why": "tms_write_failed", "action": action, "code": code})
    say(db, conv, "write_failed", out)


def finalize_success(db: Session, conv: Conversation, action: str, params: dict) -> None:
    outcome = {"reattempt": "reattempt", "address": "address_update", "payment-mode": "prepaid", "rto": "rto"}[action]
    conv.outcome = outcome
    conv.status = "rto" if action == "rto" else "resolved"
    conv.rescued = action != "rto"
    conv.resolved_at = conv.resolved_at or utcnow()
    add_timeline(db, conv, "outcome_recorded", {"outcome": outcome, **{k: v for k, v in params.items() if k in ("date", "slot", "pincode")}})


def retry_failed_writes(db: Session, *, limit: int = 20) -> int:
    """Re-send ops that failed with a retryable error, with the *same* idempotency key."""
    rows = db.execute(select(WriteOp).where(WriteOp.status == "failed", WriteOp.attempts < 10).limit(limit)).scalars().all()
    done = 0
    for row in rows:
        conv = db.get(Conversation, row.conv_id) if row.conv_id else None
        if conv is None:
            continue
        action, params = row.action, dict(row.payload or {})
        ok, _ = writeback.perform(db, conv, action, params)
        if ok:
            done += 1
            if action != "opt-out":
                finalize_success(db, conv, action, params)
                out: list[str] = []
                say(db, conv, "write_recovered", out)
    return done
