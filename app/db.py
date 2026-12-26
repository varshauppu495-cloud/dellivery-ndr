"""SQLAlchemy models. SQLite locally, Postgres (DATABASE_URL) in production."""
from __future__ import annotations

import json
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text,
                        create_engine, select)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from .config import settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class Base(DeclarativeBase):
    pass


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    ndr_id: Mapped[str] = mapped_column(String(64), index=True)
    awb: Mapped[str] = mapped_column(String(64), index=True)
    brand: Mapped[str] = mapped_column(String(80), default="", index=True)
    reason_code: Mapped[str] = mapped_column(String(64), default="", index=True)
    language: Mapped[str] = mapped_column(String(16), default="en", index=True)  # en|hinglish|hi|ta
    status: Mapped[str] = mapped_column(String(24), default="open", index=True)
    # open | resolved | rto | opted_out | closed_abuse | handoff | write_failed
    outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)
    rescued: Mapped[bool] = mapped_column(Boolean, default=False)
    takeover: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    phone_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    phone_masked: Mapped[str] = mapped_column(String(20), default="")
    customer_name: Mapped[str] = mapped_column(String(120), default="")
    ndr: Mapped[dict] = mapped_column(JSON, default=dict)
    slots: Mapped[dict] = mapped_column(JSON, default=dict)
    tms_key: Mapped[str] = mapped_column(String(200), default="")
    reminders_sent: Mapped[int] = mapped_column(Integer, default=0)
    unclear_count: Mapped[int] = mapped_column(Integer, default=0)
    unread: Mapped[int] = mapped_column(Integer, default=0)
    llm_calls: Mapped[int] = mapped_column(Integer, default=0)
    llm_cost_inr: Mapped[float] = mapped_column(Float, default=0.0)
    msgs_out: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(16), default="poll")  # poll | webhook | eval
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    last_customer_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_agent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conv_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    role: Mapped[str] = mapped_column(String(12))  # agent | customer | ops | system
    text: Mapped[str] = mapped_column(Text)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class TimelineEvent(Base):
    __tablename__ = "timeline"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conv_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    awb: Mapped[str] = mapped_column(String(64), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class OptOut(Base):
    __tablename__ = "optouts"
    phone_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WriteOp(Base):
    """Outbox row for every TMS write: the idempotency key is the primary key."""
    __tablename__ = "write_ops"
    idem_key: Mapped[str] = mapped_column(String(120), primary_key=True)  # "<conv_id>:<idempotency key>"
    conv_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    awb: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(24))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)  # pending|ok|failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    response: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class KV(Base):
    __tablename__ = "kv"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


_engine = None
_Session = None
_init_lock = threading.Lock()


def get_engine():
    global _engine, _Session
    if _engine is None:
        with _init_lock:
            if _engine is None:
                url = settings.database_url
                kw: dict = {"future": True}
                if url.startswith("sqlite"):
                    kw["connect_args"] = {"check_same_thread": False, "timeout": 30}
                    if ":memory:" in url:
                        kw["poolclass"] = StaticPool
                else:
                    kw["poolclass"] = NullPool  # serverless friendly
                    kw["pool_pre_ping"] = True
                _engine = create_engine(url, **kw)
                _Session = sessionmaker(_engine, expire_on_commit=False)
                Base.metadata.create_all(_engine)
    return _engine


def reset_engine() -> None:
    """For tests: drop the engine so a new settings.database_url takes effect."""
    global _engine, _Session
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _Session = None


@contextmanager
def session_scope():
    get_engine()
    s: Session = _Session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def add_timeline(db: Session, conv: Conversation | None, kind: str, detail: dict | None = None,
                 awb: str | None = None) -> None:
    db.add(TimelineEvent(conv_id=conv.id if conv else None, awb=awb or (conv.awb if conv else ""),
                         kind=kind, detail=detail or {}))


def add_message(db: Session, conv: Conversation, role: str, text: str, meta: dict | None = None) -> Message:
    m = Message(conv_id=conv.id, role=role, text=text, meta=meta or {})
    db.add(m)
    now = utcnow()
    if role == "customer":
        conv.last_customer_at = now
    elif role in ("agent", "ops"):
        conv.last_agent_at = now
        conv.msgs_out = (conv.msgs_out or 0) + 1
    return m


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False, default=str)
