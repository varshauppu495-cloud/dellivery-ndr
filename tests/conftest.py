import json
import pathlib
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, db as dbmod  # noqa: E402
from mock_tms.mock import MockTMS  # noqa: E402

EVENTS = [json.loads(l) for l in open(ROOT / "data" / "ndr_events.jsonl", encoding="utf-8")]
IST = ZoneInfo("Asia/Kolkata")
MONDAY = datetime(2026, 12, 21, 9, 0, tzinfo=IST)
FRIDAY = datetime(2026, 12, 25, 9, 0, tzinfo=IST)


def event(reason: str, lang=None, brand=None):
    for e in EVENTS:
        if e["reason_code"] == reason and (lang is None or e["customer"]["preferred_language"] == lang) and \
                (brand is None or e["brand"] == brand):
            return e
    raise LookupError(reason)


@pytest.fixture
def world(tmp_path):
    """Fresh DB + mock TMS + API client.  world.today(dt) pins 'now' (IST)."""
    from fastapi.testclient import TestClient
    s = config.settings
    saved = (s.database_url, s.eval_hooks, s.tms_rpm, s.tms_backoff_base, s.llm_mode, s.llm_client, s.tms_transport,
             s.console_token, s.anthropic_api_key)
    s.database_url = f"sqlite:///{tmp_path}/t.db"
    s.eval_hooks, s.tms_rpm, s.tms_backoff_base, s.llm_mode, s.llm_client = True, 10 ** 6, 0.0005, "off", None
    s.console_token = ""
    dbmod.reset_engine()
    config.set_clock(lambda: MONDAY)
    from app.main import app

    class W:
        pass

    w = W()
    w.tms = MockTMS(EVENTS, clock=lambda: config.now_ist())
    s.tms_transport = w.tms.transport()
    w.client = TestClient(app)
    w.settings = s
    w.key = "tenant-1"
    w.today = lambda dt: config.set_clock(lambda: dt)

    def start(ev, key=None):
        r = w.client.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": key or w.key})
        assert r.status_code == 200, r.text
        return r.json()["conversation_id"], [m["text"] for m in r.json()["messages"]]

    def say(cid, text):
        r = w.client.post(f"/api/eval/conversations/{cid}/messages", json={"text": text})
        assert r.status_code == 200, r.text
        return [m["text"] for m in r.json()["messages"]]

    w.start, w.say = start, say
    w.state = lambda ev, key=None: w.tms.snapshot(ev["awb"], "Bearer " + (key or w.key))
    yield w
    (s.database_url, s.eval_hooks, s.tms_rpm, s.tms_backoff_base, s.llm_mode, s.llm_client, s.tms_transport,
     s.console_token, s.anthropic_api_key) = saved
    config.set_clock(None)
    dbmod.reset_engine()
