"""TMS write-back with an outbox row per write.

Every write is keyed by a deterministic idempotency key and recorded in ``write_ops`` *before*
the request is sent.  Consequences:
  * a retry (inside the client, by the tick job, or after a crash) re-uses the same key, so
    the TMS dedupes server-side - even when the first response was lost;
  * a successful write is never re-sent (local dedupe on the outbox row);
  * ops can see exactly what is pending/failed.
"""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from .config import settings
from .db import Conversation, WriteOp, add_timeline
from .tms import TMSClient, TMSError, make_idem_key

log = logging.getLogger("writeback")

NOTE = "Confirmed by customer on chat (Dellivery NDR agent)"


def tms_for(conv: Conversation) -> TMSClient:
    return TMSClient(api_key=conv.tms_key or settings.tms_api_key)


def build_payload(action: str, params: dict, conv: Conversation) -> dict:
    if action == "reattempt":
        return {"date": params["date"], "slot": params["slot"], "note": NOTE}
    if action == "address":
        return {"line1": params["line1"], "landmark": params.get("landmark") or "",
                "city": params.get("city") or (conv.ndr.get("address") or {}).get("city", ""),
                "pincode": params["pincode"]}
    if action == "payment-mode":
        return {"mode": "prepaid"}
    if action == "rto":
        return {"reason": params.get("reason", "customer_refused")}
    if action == "opt-out":
        return {}
    raise ValueError(action)


def _send(client: TMSClient, awb: str, action: str, payload: dict, key: str):
    if action == "reattempt":
        return client.reattempt(awb, payload["date"], payload["slot"], payload["note"], idem_key=key)
    if action == "address":
        return client.update_address(awb, payload["line1"], payload["landmark"], payload["city"],
                                     payload["pincode"], idem_key=key)
    if action == "payment-mode":
        return client.set_prepaid(awb, idem_key=key)
    if action == "rto":
        return client.rto(awb, payload["reason"], idem_key=key)
    if action == "opt-out":
        return client.opt_out(awb, idem_key=key)
    raise ValueError(action)


def perform(db: Session, conv: Conversation, action: str, params: dict) -> tuple[bool, TMSError | None]:
    payload = build_payload(action, params, conv)
    key = make_idem_key(conv.awb, action, payload)       # sent to the TMS as Idempotency-Key
    pk = f"{conv.id}:{key}"                               # outbox row is scoped to this conversation/tenant
    row = db.get(WriteOp, pk)
    if row is not None and row.status == "ok":
        add_timeline(db, conv, "write_deduped", {"action": action, "idem_key": key})
        return True, None
    if row is None:
        row = WriteOp(idem_key=pk, conv_id=conv.id, awb=conv.awb, action=action, payload=payload, status="pending")
        db.add(row)
    row.attempts = (row.attempts or 0) + 1
    add_timeline(db, conv, "write_attempt", {"action": action, "payload": payload, "idem_key": key,
                                             "attempt": row.attempts})
    db.commit()  # outbox row is durable before we touch the network
    client = tms_for(conv)
    try:
        resp = _send(client, conv.awb, action, payload, key)
    except TMSError as e:
        row.status = "failed" if (e.retryable or e.ambiguous) else "rejected"
        row.error = f"{e.status}: {e.message}"[:500]
        add_timeline(db, conv, "write_failed", {"action": action, "status": e.status, "retryable": e.retryable,
                                                "code": e.code, "idem_key": key, "tms_retries": client.retries})
        db.commit()
        return False, e
    finally:
        client.close()
    row.status = "ok"
    row.error = ""
    row.response = resp if isinstance(resp, dict) else {"data": resp}
    add_timeline(db, conv, "write_ok", {"action": action, "idem_key": key, "tms_retries": client.retries})
    db.commit()
    return True, None
