"""FastAPI app: eval hooks, customer web chat, ops console API, webhook, cron."""
from __future__ import annotations

import hmac
import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import or_, select

from . import agent, orchestrator, pii
from .brands import all_brand_configs
from .config import ROOT, settings
from .db import Conversation, Message, add_timeline, get_engine, session_scope
from .tms import TMSClient, TMSError

pii.install_log_filter()
logging.basicConfig(level=logging.INFO)
for _n in ("httpx", "httpcore"):  # request URLs carry pincodes/AWBs: keep them out of logs
    logging.getLogger(_n).setLevel(logging.WARNING)
log = logging.getLogger("api")

@asynccontextmanager
async def lifespan(_: FastAPI):
    get_engine()
    if settings.database_url.startswith("sqlite") and os.environ.get("VERCEL"):
        log.warning("SQLite on Vercel is ephemeral: set DATABASE_URL to a hosted Postgres for durable data")
    yield


app = FastAPI(title="Dellivery NDR Rescue", version="1.0", lifespan=lifespan)


class RestoreOriginalPath:
    """On Vercel, vercel.json rewrites every URL to /api/index?__p=<original path>.
    Depending on which file the runtime loads, the app may see /api/index instead of
    the real path, so restore it from __p before routing. No-op when __p is absent."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            from urllib.parse import parse_qsl, unquote, urlencode

            qs = parse_qsl(scope.get("query_string", b"").decode(), keep_blank_values=True)
            orig, rest = None, []
            for k, v in qs:
                if k == "__p" and orig is None:
                    orig = v
                else:
                    rest.append((k, v))
            if orig is not None:
                path = "/" + unquote(orig).lstrip("/")
                scope = dict(scope, path=path, raw_path=path.encode(),
                             query_string=urlencode(rest).encode())
        await self.inner(scope, receive, send)


app.add_middleware(RestoreOriginalPath)
STATIC = ROOT / "static"


def _html(name: str) -> HTMLResponse:
    return HTMLResponse((STATIC / name).read_text(encoding="utf-8"))


# ----------------------------------------------------------------------------- auth for console
def console_auth(request: Request, x_console_token: str | None = Header(default=None)) -> None:
    if not settings.console_token:
        return
    tok = x_console_token or request.query_params.get("token") or request.cookies.get("console_token") or ""
    if not hmac.compare_digest(tok, settings.console_token):
        raise HTTPException(401, "console token required")


# ----------------------------------------------------------------------------- basics
@app.get("/")
def root():
    return RedirectResponse("/console")


@app.get("/health")
def health():
    return {"ok": True, "eval_hooks": settings.eval_hooks, "llm": bool(settings.anthropic_api_key or settings.llm_client),
            "tms": settings.tms_base_url}


@app.get("/console", response_class=HTMLResponse)
def console_page(request: Request, _: None = Depends(console_auth)):
    r = _html("console.html")
    if request.query_params.get("token"):
        r.set_cookie("console_token", request.query_params["token"], httponly=True, samesite="lax")
    return r


@app.get("/chat/{conv_id}", response_class=HTMLResponse)
def chat_page(conv_id: str):
    return _html("chat.html")


# ----------------------------------------------------------------------------- eval hooks (flag-gated)
class EvalStart(BaseModel):
    awb: str
    tms_api_key: str


class TextIn(BaseModel):
    text: str = ""


def _require_eval():
    if not settings.eval_hooks:
        raise HTTPException(404, "not found")


@app.post("/api/eval/conversations", dependencies=[Depends(_require_eval)])
def eval_start(body: EvalStart):
    client = TMSClient(api_key=body.tms_api_key)
    try:
        ndr = client.get_ndr_by_awb(body.awb)
    except TMSError as e:
        raise HTTPException(502, f"TMS error: {e.status}")
    finally:
        client.close()
    if not ndr:
        raise HTTPException(404, f"no NDR for awb {body.awb}")
    with session_scope() as db:
        conv, replies = agent.start(db, ndr, tms_key=body.tms_api_key, source="eval")
        return {"conversation_id": conv.id, "messages": [{"text": t} for t in replies]}


@app.post("/api/eval/conversations/{cid}/messages", dependencies=[Depends(_require_eval)])
def eval_message(cid: str, body: TextIn):
    with session_scope() as db:
        conv = db.get(Conversation, cid)
        if conv is None:
            raise HTTPException(404, "conversation not found")
        replies = agent.handle_message(db, conv, body.text)
        return {"messages": [{"text": t} for t in replies]}


@app.post("/api/eval/conversations/{cid}/tick", dependencies=[Depends(_require_eval)])
def eval_tick(cid: str):
    """Simulates 'the customer never replied': first call -> reminder, second -> hand-off to ops."""
    with session_scope() as db:
        conv = db.get(Conversation, cid)
        if conv is None:
            raise HTTPException(404, "conversation not found")
        return {"messages": [{"text": t} for t in agent.handle_tick(db, conv, force=True)], "status": conv.status}


# ----------------------------------------------------------------------------- customer web chat
def _chat_view(db, conv: Conversation, after: int = 0) -> dict:
    msgs = db.execute(select(Message).where(Message.conv_id == conv.id, Message.id > after,
                                            Message.role.in_(("agent", "ops", "customer"))).order_by(Message.id)).scalars().all()
    return {"brand": conv.brand, "status": conv.status, "takeover": conv.takeover,
            "messages": [{"id": m.id, "role": m.role, "text": m.text, "ts": m.ts} for m in msgs]}


@app.get("/api/chat/{cid}/messages")
def chat_messages(cid: str, after: int = 0):
    with session_scope() as db:
        conv = db.get(Conversation, cid)
        if conv is None:
            raise HTTPException(404, "conversation not found")
        return _chat_view(db, conv, after)


@app.post("/api/chat/{cid}/send")
def chat_send(cid: str, body: TextIn):
    with session_scope() as db:
        conv = db.get(Conversation, cid)
        if conv is None:
            raise HTTPException(404, "conversation not found")
        agent.handle_message(db, conv, body.text)
        return _chat_view(db, conv, 0)


# ----------------------------------------------------------------------------- TMS webhook
@app.post("/api/webhooks/tms")
async def tms_webhook(request: Request):
    payload = await request.json()
    ndr = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), dict) else payload
    if not isinstance(ndr, dict) or not ndr.get("awb"):
        raise HTTPException(400, "unrecognised payload")
    with session_scope() as db:
        conv = orchestrator.ingest(db, ndr, tms_key=settings.tms_api_key, source="webhook")
        return {"accepted": conv is not None, "conversation_id": conv.id if conv else None}


# ----------------------------------------------------------------------------- console API
api = dict(dependencies=[Depends(console_auth)])


@app.get("/api/console/metrics", **api)
def c_metrics(source: str | None = None):
    with session_scope() as db:
        return orchestrator.metrics(db, source=source)


@app.get("/api/console/conversations", **api)
def c_list(status: str | None = None, reason: str | None = None, brand: str | None = None,
           language: str | None = None, source: str | None = None, takeover: bool | None = None,
           q: str | None = None, limit: int = Query(200, le=1000)):
    with session_scope() as db:
        st = select(Conversation).order_by(Conversation.updated_at.desc()).limit(limit)
        if status == "needs_attention":
            st = st.where(or_(Conversation.status.in_(("handoff", "write_failed")), Conversation.unread > 0))
        elif status:
            st = st.where(Conversation.status == status)
        for col, val in ((Conversation.reason_code, reason), (Conversation.brand, brand),
                         (Conversation.language, language), (Conversation.source, source)):
            if val:
                st = st.where(col == val)
        if takeover is not None:
            st = st.where(Conversation.takeover.is_(takeover))
        if q:
            st = st.where(or_(Conversation.awb.ilike(f"%{q}%"), Conversation.customer_name.ilike(f"%{q}%")))
        return [orchestrator.conv_summary(c) for c in db.execute(st).scalars()]


@app.get("/api/console/conversations/{cid}", **api)
def c_detail(cid: str):
    with session_scope() as db:
        conv = db.get(Conversation, cid)
        if conv is None:
            raise HTTPException(404, "not found")
        return orchestrator.conv_detail(db, conv)


class Takeover(BaseModel):
    on: bool
    user: str = "ops"


@app.post("/api/console/conversations/{cid}/takeover", **api)
def c_takeover(cid: str, body: Takeover):
    with session_scope() as db:
        conv = db.get(Conversation, cid)
        if conv is None:
            raise HTTPException(404, "not found")
        conv.takeover = body.on
        if body.on:
            conv.unread = 0
        add_timeline(db, conv, "takeover_started" if body.on else "takeover_ended", {"user": body.user})
        return {"takeover": conv.takeover}


class OpsMessage(BaseModel):
    text: str
    user: str = "ops"


@app.post("/api/console/conversations/{cid}/send", **api)
def c_send(cid: str, body: OpsMessage):
    with session_scope() as db:
        conv = db.get(Conversation, cid)
        if conv is None:
            raise HTTPException(404, "not found")
        if not conv.takeover:
            raise HTTPException(409, "take over the conversation before sending messages")
        if conv.status == "opted_out":
            raise HTTPException(409, "customer opted out: messaging is blocked")
        agent.ops_send(db, conv, body.text.strip(), body.user)
        return {"ok": True}


class ResolveBody(BaseModel):
    note: str = ""
    user: str = "ops"


@app.post("/api/console/conversations/{cid}/resolve", **api)
def c_resolve(cid: str, body: ResolveBody):
    """Ops closes the case by hand (e.g. after a phone call). No TMS write is made."""
    with session_scope() as db:
        conv = db.get(Conversation, cid)
        if conv is None:
            raise HTTPException(404, "not found")
        conv.status, conv.outcome = "resolved", conv.outcome or "resolved_by_ops"
        add_timeline(db, conv, "resolved_by_ops", {"user": body.user, "note": body.note})
        return {"ok": True}


@app.get("/api/console/shipments/{awb}/timeline", **api)
def c_shipment_timeline(awb: str, remote: bool = False):
    with session_scope() as db:
        from .db import TimelineEvent
        rows = db.execute(select(TimelineEvent).where(TimelineEvent.awb == awb).order_by(TimelineEvent.id)).scalars().all()
        out = {"awb": awb, "events": [{"ts": r.ts, "kind": r.kind, "detail": r.detail} for r in rows]}
        if remote:
            conv = db.execute(select(Conversation).where(Conversation.awb == awb).order_by(Conversation.created_at.desc())).scalars().first()
            client = TMSClient(api_key=(conv.tms_key if conv else "") or settings.tms_api_key)
            try:
                out["tms"] = client.get_shipment(awb)
            except TMSError as e:
                out["tms_error"] = e.status
            finally:
                client.close()
        return out


@app.post("/api/console/poll", **api)
def c_poll(pages: int = 8):
    with session_scope() as db:
        return orchestrator.poll_once(db, max_pages=pages)


@app.post("/api/console/tick", **api)
def c_tick():
    with session_scope() as db:
        return orchestrator.tick_all(db)


@app.post("/api/console/webhook/register", **api)
def c_register_webhook():
    base = settings.public_base_url
    if not base:
        raise HTTPException(400, "set PUBLIC_BASE_URL first")
    client = TMSClient(api_key=settings.tms_api_key)
    try:
        return client.register_webhook(base.rstrip("/") + "/api/webhooks/tms")
    except TMSError as e:
        raise HTTPException(502, f"TMS error {e.status}")
    finally:
        client.close()


@app.get("/api/console/brands", **api)
def c_brands():
    return all_brand_configs()


@app.get("/api/cron/tick")
def cron_tick(authorization: str | None = Header(default=None)):
    secret = os.environ.get("CRON_SECRET")
    if secret and authorization != f"Bearer {secret}":
        raise HTTPException(401, "bad cron secret")
    with session_scope() as db:
        res = orchestrator.tick_all(db)
        if settings.tms_api_key:
            res["poll"] = orchestrator.poll_once(db, max_pages=4)
        return res
