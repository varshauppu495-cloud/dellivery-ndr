"""Orchestrator: NDR ingestion (poll + webhook), periodic ticks, metrics, serialisation."""
from __future__ import annotations

import logging
import statistics
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import agent, pii
from .config import settings
from .db import KV, Conversation, Message, OptOut, TimelineEvent, WriteOp, add_timeline, utcnow
from .tms import TMSClient, TMSError

log = logging.getLogger("orchestrator")

RESOLVED_OUTCOMES = ("reattempt", "address_update", "prepaid", "rto")


# ----------------------------------------------------------------------------- ingestion
def ingest(db: Session, ndr: dict, *, tms_key: str, source: str, known_ids: set[str] | None = None) -> Conversation | None:
    nid = str(ndr.get("ndr_id") or ndr.get("awb"))
    if known_ids is not None:
        if nid in known_ids:
            return None
    elif db.execute(select(Conversation.id).where(Conversation.ndr_id == nid)).first():
        return None
    phone = (ndr.get("customer") or {}).get("phone")
    if db.get(OptOut, pii.phone_hash(phone)) is not None:
        add_timeline(db, None, "skipped_opted_out", {"ndr_id": nid}, awb=ndr.get("awb", ""))
        if known_ids is not None:
            known_ids.add(nid)
        return None
    conv, _ = agent.start(db, ndr, tms_key=tms_key, source=source)
    if known_ids is not None:
        known_ids.add(nid)
    return conv


def poll_once(db: Session, *, tms_key: str | None = None, max_pages: int = 8) -> dict:
    """Pull the next pages of the open-NDR feed (cursor persisted in the kv table)."""
    key = tms_key or settings.tms_api_key
    if not key:
        return {"error": "no TMS_API_KEY configured", "new": 0}
    kv = db.get(KV, "poll_cursor") or KV(key="poll_cursor", value={"page": 1})
    db.add(kv)
    page = int(kv.value.get("page", 1))
    known = set(db.execute(select(Conversation.ndr_id)).scalars())
    client = TMSClient(api_key=key)
    new = pages = 0
    wrapped = False
    try:
        while pages < max_pages and new < settings.max_new_conversations_per_poll:
            items, nxt = client.list_ndr(status="open", page=page, per_page=50)
            pages += 1
            for ndr in items:
                if ingest(db, ndr, tms_key=key, source="poll", known_ids=known):
                    new += 1
            db.commit()
            if nxt is None or not items:
                page, wrapped = 1, True
                break
            page = int(nxt)
    except TMSError as e:
        log.warning("poll aborted: %s", e.status)
        kv.value = {"page": page}
        return {"new": new, "pages": pages, "error": f"TMS {e.status}", "cursor": page}
    finally:
        client.close()
    kv.value = {"page": page}
    return {"new": new, "pages": pages, "wrapped": wrapped, "cursor": page}


def tick_all(db: Session) -> dict:
    sent = handed = 0
    rows = db.execute(select(Conversation).where(Conversation.status.in_(("open", "write_failed")),
                                                 Conversation.takeover.is_(False))).scalars().all()
    for conv in rows:
        before_status, before_rem = conv.status, conv.reminders_sent
        agent.handle_tick(db, conv)
        sent += int((conv.reminders_sent or 0) > (before_rem or 0))
        handed += int(conv.status == "handoff" and before_status != "handoff")
    recovered = agent.retry_failed_writes(db)
    return {"reminders": sent, "handoffs": handed, "writes_recovered": recovered}


# ----------------------------------------------------------------------------- metrics
def _aware(d: datetime | None) -> datetime | None:
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def metrics(db: Session, *, source: str | None = None) -> dict:
    q = select(Conversation)
    if source:
        q = q.where(Conversation.source == source)
    convs = db.execute(q).scalars().all()
    n = len(convs)
    resolved = [c for c in convs if c.outcome in RESOLVED_OUTCOMES]
    rescued = [c for c in convs if c.rescued]
    replied_ids = set(db.execute(select(Message.conv_id).where(Message.role == "customer").distinct()).scalars())
    replied = sum(1 for c in convs if c.id in replied_ids)
    mins = sorted(((_aware(c.resolved_at) - _aware(c.created_at)).total_seconds() / 60) for c in resolved
                  if c.resolved_at and c.created_at)
    llm_cost = sum(c.llm_cost_inr or 0 for c in convs)
    msg_cost = sum((c.msgs_out or 0) for c in convs) * settings.channel_cost_per_msg_inr
    by_reason: dict[str, dict] = {}
    for c in convs:
        r = by_reason.setdefault(c.reason_code, {"contacted": 0, "rescued": 0, "resolved": 0})
        r["contacted"] += 1
        r["rescued"] += int(c.rescued)
        r["resolved"] += int(c.outcome in RESOLVED_OUTCOMES)
    status_counts: dict[str, int] = {}
    for c in convs:
        status_counts[c.status] = status_counts.get(c.status, 0) + 1
    pend_writes = db.execute(select(func.count()).select_from(WriteOp).where(WriteOp.status.in_(("pending", "failed")))).scalar()
    return {
        "contacted": n, "replied": replied, "reply_rate": round(replied / n, 3) if n else 0,
        "resolved": len(resolved), "resolved_pct": round(len(resolved) / n, 3) if n else 0,
        "rescued": len(rescued), "rescued_pct": round(len(rescued) / n, 3) if n else 0,
        "rto_confirmed": sum(1 for c in convs if c.outcome == "rto"),
        "opted_out": status_counts.get("opted_out", 0), "closed_abuse": status_counts.get("closed_abuse", 0),
        "handoff": status_counts.get("handoff", 0), "write_failed": status_counts.get("write_failed", 0),
        "takeover_active": sum(1 for c in convs if c.takeover), "pending_writes": pend_writes,
        "median_minutes_to_resolve": round(statistics.median(mins), 1) if mins else None,
        "p90_minutes_to_resolve": round(mins[int(0.9 * (len(mins) - 1))], 1) if mins else None,
        "llm_cost_inr": round(llm_cost, 3), "channel_cost_inr": round(msg_cost, 2),
        "cost_per_rescued_inr": round((llm_cost + msg_cost) / len(rescued), 2) if rescued else None,
        "by_reason": by_reason, "status_counts": status_counts,
    }


# ----------------------------------------------------------------------------- serialisation
def conv_summary(c: Conversation) -> dict:
    return {
        "id": c.id, "awb": c.awb, "brand": c.brand, "reason_code": c.reason_code, "language": c.language,
        "status": c.status, "outcome": c.outcome, "rescued": c.rescued, "takeover": c.takeover,
        "customer": c.customer_name, "phone": c.phone_masked, "unread": c.unread, "source": c.source,
        "reminders_sent": c.reminders_sent, "llm_calls": c.llm_calls, "created_at": c.created_at,
        "updated_at": c.updated_at, "resolved_at": c.resolved_at,
    }


def conv_detail(db: Session, c: Conversation) -> dict:
    msgs = db.execute(select(Message).where(Message.conv_id == c.id).order_by(Message.id)).scalars().all()
    tl = db.execute(select(TimelineEvent).where(TimelineEvent.awb == c.awb).order_by(TimelineEvent.id)).scalars().all()
    d = conv_summary(c)
    ndr = c.ndr or {}
    d["ndr"] = {"courier_remark": ndr.get("courier_remark"), "attempt_no": ndr.get("attempt_no"),
                "attempted_at": ndr.get("attempted_at"), "cod_amount": ndr.get("cod_amount"),
                "items": ndr.get("items"), "city": (ndr.get("address") or {}).get("city")}
    d["slots"] = {k: v for k, v in (c.slots or {}).items() if k in ("intent", "pending", "date", "slot", "pincode", "landmark", "line1")}
    d["messages"] = [{"id": m.id, "role": m.role, "text": m.text, "ts": m.ts, "meta": m.meta} for m in msgs]
    d["timeline"] = [{"id": t.id, "ts": t.ts, "kind": t.kind, "detail": t.detail, "conv_id": t.conv_id} for t in tl]
    return d
