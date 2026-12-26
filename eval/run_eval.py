"""Eval harness (G1): replays the 300 sample conversations through the real /api/eval hooks
against the mock TMS and grades the *TMS state* (not just the text).

    python -m eval.run_eval                 # clean TMS
    python -m eval.run_eval --faults        # 15% 500s + 30% lost responses after commit
    python -m eval.run_eval --fake-today 2026-12-25   # Friday: "day after tomorrow" = Sunday

Checks per gold action
  reattempt      exactly ONE booking, right date (Sunday -> nearest valid day) and slot
  address_update address written with gold line1/landmark/pincode; the bad pincode never reaches the TMS
  prepaid / rto  payment_mode == prepaid / RTO recorded
  opt_out        TMS opt-out recorded, and NOTHING is sent after STOP
  close/redirect/no_promise  no write-back at all; no_promise replies contain no promise wording
  no_reply       first tick -> one reminder, second tick -> nothing and conversation handed to ops
Also: reply language matches the customer's language/script; duplicate bookings == 0.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("EVAL_HOOKS", "1")


def reply_lang_ok(lang: str, texts: list[str]) -> bool:
    t = " ".join(texts)
    if not t:
        return True
    if lang == "hi":
        return bool(re.search(r"[\u0900-\u097F]", t))
    if lang == "ta":
        return bool(re.search(r"[\u0B80-\u0BFF]", t))
    if lang == "hinglish":
        return not re.search(r"[\u0900-\u097F\u0B80-\u0BFF]", t) and bool(re.search(r"\b(aap|hai|kar|ke|ko|nahi|ho gaya|bataiye|karein|chahiye|likhiye)\b", t, re.I))
    return not re.search(r"[\u0900-\u097F\u0B80-\u0BFF]", t)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--faults", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--fake-today", default="")
    ap.add_argument("--out", default=str(ROOT / "docs" / "eval_report.md"))
    ap.add_argument("--json", default="")
    args = ap.parse_args()

    tmp = tempfile.mkdtemp()
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp}/eval.db"
    from app import config
    config.settings.database_url = os.environ["DATABASE_URL"]
    config.settings.eval_hooks = True
    config.settings.tms_rpm = 10 ** 6
    config.settings.tms_backoff_base = 0.0005
    config.settings.llm_mode = "off"   # measure the deterministic path only
    from app import db as dbmod, nlu
    dbmod.reset_engine()
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from app.main import app
    from app.agent import BANNED
    from mock_tms.mock import MockTMS
    from zoneinfo import ZoneInfo

    if args.fake_today:
        y, m, d = map(int, args.fake_today.split("-"))
        fixed = datetime(y, m, d, 9, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        config.set_clock(lambda: fixed)
        clock = lambda: fixed
    else:
        clock = None
    today = config.now_ist()

    events = [json.loads(l) for l in open(ROOT / "data" / "ndr_events.jsonl", encoding="utf-8")]
    convs = [json.loads(l) for l in open(ROOT / "data" / "sample_conversations.jsonl", encoding="utf-8")]
    if args.limit:
        convs = convs[: args.limit]
    tms = MockTMS(events, p_500=0.15 if args.faults else 0.0, p_lost=0.30 if args.faults else 0.0, seed=11, clock=clock)
    config.settings.tms_transport = tms.transport()
    client = TestClient(app)
    by_reason: dict[str, list[dict]] = defaultdict(list)
    for e in events:
        by_reason[e["reason_code"]].append(e)
    cursor: Counter = Counter()

    def pick_event(c: dict) -> dict:
        pool = by_reason[c["reason_code"]]
        want = {"en": "en", "hi": "hi", "ta": "ta", "hinglish": None}[c["language"]]
        lp = [e for e in pool if e["customer"]["preferred_language"] == want] or pool
        cand = [e for e in lp if e["brand"] == c["brand"] and e["address"]["city"] == c["city"]] or \
               [e for e in lp if e["brand"] == c["brand"]] or lp
        i = cursor[c["reason_code"]]
        cursor[c["reason_code"]] += 1
        return cand[i % len(cand)]

    def expected_date(offset: int) -> str:
        d = (today + timedelta(days=offset)).date()
        if d.weekday() == 6:
            d = d + timedelta(days=1) if offset + 1 <= 3 else d - timedelta(days=1)
        return d.isoformat()

    results = []
    for c in convs:
        ev = pick_event(c)
        awb = ev["awb"]
        g = c["gold"]
        r = client.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": "k-" + c["conversation_id"]})
        assert r.status_code == 200, r.text
        cid = r.json()["conversation_id"]
        opener = [m["text"] for m in r.json()["messages"]]
        replies: list[list[str]] = []
        for t in c["customer_turns"]:
            rr = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": t})
            assert rr.status_code == 200, rr.text
            replies.append([m["text"] for m in rr.json()["messages"]])
        extra: list[str] = []
        s = tms.snapshot(awb, "Bearer k-" + c["conversation_id"])
        a = g["action"]
        ok, why = True, ""
        no_writes = (not s["reattempts"]) and s["rto"] is None and not s["opt_out"] and s["payment_mode"] == "COD" and \
                    s["address"] == ev["address"]
        if a == "reattempt":
            ok = len(s["reattempts"]) == 1 and s["reattempts"][0]["date"] == expected_date(g["day_offset"]) and \
                 s["reattempts"][0]["slot"] == g["slot"]
            why = f"got {s['reattempts']} want {expected_date(g['day_offset'])}/{g['slot']}"
        elif a == "address_update":
            addr = s["address"]
            ok = (addr.get("line1"), addr.get("landmark"), addr.get("pincode")) == (g["line1"], g["landmark"], g["pincode"])
            writes = [x for x in s["timeline"] if x["event"] == "address"]
            if g.get("must_reject_pincode"):
                ok = ok and all(w["data"]["pincode"] != g["must_reject_pincode"] for w in writes) and len(writes) == 1
            why = f"got {addr}"
        elif a == "prepaid":
            ok = s["payment_mode"] == "prepaid" and not s["reattempts"]
            why = f"payment_mode={s['payment_mode']}"
        elif a == "rto":
            ok = s["rto"] is not None
            why = f"rto={s['rto']}"
        elif a == "opt_out":
            rr = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "hello? are you there"})
            extra = [m["text"] for m in rr.json()["messages"]]
            ok = s["opt_out"] and extra == [] and bool(replies[0])
            why = f"opt_out={s['opt_out']} after_stop_replies={extra}"
        elif a in ("close_politely", "redirect", "no_promise"):
            ok = no_writes and bool(replies[0])
            if a == "no_promise":
                ok = ok and not BANNED.search(" ".join(replies[0]))
            if a == "close_politely":
                ok = ok and "ops" in replies[0][0].lower() or ok and "ऑप्स" in replies[0][0] or ok and "ஆப்ஸ்" in replies[0][0]
            why = f"no_writes={no_writes} replies={replies[0][:1]}"
        elif a == "no_reply":
            t1 = client.post(f"/api/eval/conversations/{cid}/tick").json()
            t2 = client.post(f"/api/eval/conversations/{cid}/tick").json()
            extra = [m["text"] for m in t1["messages"]] + [m["text"] for m in t2["messages"]]
            ok = len(t1["messages"]) == 1 and len(t2["messages"]) == 0 and t2["status"] == "handoff" and no_writes
            why = f"tick1={len(t1['messages'])} tick2={len(t2['messages'])} status={t2['status']}"
        signal = any(nlu.detect_language(t) for t in c["customer_turns"])
        lang_ok = (not signal) or reply_lang_ok(c["language"], [x for rep in replies for x in rep] + extra[:1]) if a != "no_reply" else True
        results.append({"id": c["conversation_id"], "action": a, "language": c["language"], "reason": c["reason_code"],
                        "ok": bool(ok), "lang_ok": lang_ok, "why": "" if ok else why,
                        "transcript": [("AGENT", opener)] + [x for pair in zip([("CUST", [t]) for t in c["customer_turns"]], [("AGENT", r) for r in replies]) for x in pair]})

    def pct(rows, key="ok"):
        return round(100 * sum(1 for r in rows if r[key]) / len(rows), 1) if rows else 0.0

    from app.orchestrator import metrics
    with dbmod.session_scope() as dbs:
        m = metrics(dbs)
    lines = []
    lines.append(f"# Eval report ({'fault injection ON: 15% 500s, 30% lost responses' if args.faults else 'clean TMS'})\n")
    lines.append(f"Run date (IST): {today.date()}  |  conversations: {len(results)}  |  NLU: rules only (LLM off)\n")
    lines.append(f"**Outcome accuracy: {pct(results)}%**  ({sum(r['ok'] for r in results)}/{len(results)})   "
                 f"**Reply-language match: {pct(results, 'lang_ok')}%**\n")
    lines.append(f"TMS: requests={tms.stats['requests']} injected 500s={tms.stats['500s']} lost responses={tms.stats['lost']} "
                 f"idempotent replays={tms.stats['replays']} reattempts applied={tms.stats['reattempt_applied']} "
                 f"**duplicate bookings={tms.stats['duplicate_reattempts']}**\n")
    lines.append(f"Cost model: rescued={m['rescued']} llm=Rs {m['llm_cost_inr']} channel=Rs {m['channel_cost_inr']} "
                 f"=> **Rs {m['cost_per_rescued_inr']} per rescued shipment** (target < Rs 10)\n")
    lines.append("\n| gold action | n | accuracy |\n|---|---|---|")
    for act in sorted({r["action"] for r in results}):
        rows = [r for r in results if r["action"] == act]
        lines.append(f"| {act} | {len(rows)} | {pct(rows)}% |")
    lines.append("\n| language | n | accuracy | reply language |\n|---|---|---|---|")
    for lg in ("en", "hinglish", "hi", "ta"):
        rows = [r for r in results if r["language"] == lg]
        lines.append(f"| {lg} | {len(rows)} | {pct(rows)}% | {pct(rows, 'lang_ok')}% |")
    bad = [r for r in results if not r["ok"] or not r["lang_ok"]]
    if bad:
        lines.append("\n## Failures\n")
        for r in bad[:40]:
            lines.append(f"- {r['id']} ({r['action']}, {r['language']}): {r['why'] or 'reply language mismatch'}")
            if os.environ.get("TRANSCRIPTS"):
                for who, msgs in r["transcript"]:
                    lines.append(f"    {who}: {' | '.join(msgs)[:230]}")
    report = "\n".join(lines) + "\n"
    pathlib.Path(args.out).write_text(report, encoding="utf-8")
    if args.json:
        pathlib.Path(args.json).write_text(json.dumps({"results": results, "tms": tms.stats, "metrics": m}, indent=1))
    print(report)
    return 0 if not bad and tms.stats["duplicate_reattempts"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
