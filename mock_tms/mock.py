"""In-process mock of the Dellivery TMS sandbox (from the docs page) with fault injection.

Faults (all seeded, all optional):
  p_500        random 500 *before* the write is applied
  p_lost       the write IS applied, then the response is lost (ReadError / 502)
  rate_limit   30 requests per rolling minute per key -> 429 + Retry-After
Idempotency: a write with an Idempotency-Key that was already applied replays the original
response (header ``Idempotent-Replay: true``); a write without a key is applied every time,
which is how the "same shipment twice in the courier's run" incident happens.
"""
from __future__ import annotations

import json
import random
import re
import threading
import time
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

IST = ZoneInfo("Asia/Kolkata")
SLOTS = {"morning", "afternoon", "evening"}


class LostResponse(Exception):
    pass


class MockTMS:
    def __init__(self, events: list[dict] | None = None, *, seed: int = 7, p_500: float = 0.0,
                 p_lost: float = 0.0, rate_limit: bool = False, clock=None, unserviceable_prefixes=("999", "000")):
        self.events = events or []
        self.rng = random.Random(seed)
        self.p_500, self.p_lost, self.rate_limit = p_500, p_lost, rate_limit
        self.unserviceable_prefixes = tuple(unserviceable_prefixes)
        self.clock = clock or (lambda: datetime.now(IST))
        self.lock = threading.Lock()
        self.state: dict[tuple[str, str], dict] = {}   # (tenant, awb) -> shipment state
        self._tenant = "anon"
        self.idem: dict[str, tuple[int, Any]] = {}
        self.hits: dict[str, list[float]] = {}
        self.stats = {"requests": 0, "500s": 0, "lost": 0, "429s": 0, "replays": 0,
                      "reattempt_applied": 0, "duplicate_reattempts": 0}
        self.by_awb = {e["awb"]: e for e in self.events}

    # ------------------------------------------------------------ helpers
    def ship(self, awb: str, tenant: str | None = None) -> dict:
        k = (tenant or self._tenant, awb)
        s = self.state.get(k)
        if s is None:
            ev = self.by_awb.get(awb, {})
            s = self.state[k] = {
                "awb": awb, "status": "ndr", "payment_mode": ev.get("payment_mode", "COD"),
                "address": dict(ev.get("address", {})), "reattempts": [], "rto": None,
                "opt_out": False, "timeline": [{"ts": self._now().isoformat(), "event": "ndr_raised"}],
            }
        return s

    def _now(self) -> datetime:
        return self.clock()

    def snapshot(self, awb: str, tenant: str | None = None) -> dict:
        return json.loads(json.dumps(self.ship(awb, tenant)))

    @staticmethod
    def _resp(status: int, body: Any, headers: dict | None = None):
        return status, headers or {}, body

    # ------------------------------------------------------------ dispatch
    def handle(self, method: str, path: str, query: dict, headers: dict, body: Any):
        with self.lock:
            self.stats["requests"] += 1
            key = (headers.get("authorization") or "anon")
            self._tenant = key
            if self.rate_limit:
                now = time.monotonic()
                h = [t for t in self.hits.get(key, []) if now - t < 60]
                if len(h) >= 30:
                    self.stats["429s"] += 1
                    self.hits[key] = h
                    return self._resp(429, {"error": {"code": "rate_limited"}}, {"Retry-After": "2"})
                h.append(now)
                self.hits[key] = h
            if self.rng.random() < self.p_500:
                self.stats["500s"] += 1
                return self._resp(500, {"error": {"code": "internal"}})
            try:
                status, hdr, out = self._route(method, path, query, headers, body)
            except KeyError:
                return self._resp(404, {"error": {"code": "not_found"}})
            if method == "POST" and status < 300 and self.rng.random() < self.p_lost:
                self.stats["lost"] += 1
                raise LostResponse()
            return status, hdr, out

    def _route(self, method, path, query, headers, body):
        m = re.fullmatch(r"/v1/shipments/([^/]+)/(reattempt|address|payment-mode|rto|opt-out)", path)
        if method == "GET" and path == "/v1/ndr":
            return self._list(query)
        if method == "GET" and (m2 := re.fullmatch(r"/v1/shipments/([^/]+)", path)):
            awb = m2.group(1)
            if awb not in self.by_awb:
                raise KeyError(awb)
            return self._resp(200, self.snapshot(awb))
        if method == "GET" and (m3 := re.fullmatch(r"/v1/pincodes/([^/]+)", path)):
            pin = m3.group(1)
            ok = bool(re.fullmatch(r"[1-9]\d{5}", pin)) and not pin.startswith(self.unserviceable_prefixes)
            return self._resp(200, {"pincode": pin, "serviceable": ok})
        if method == "POST" and path == "/v1/sandbox/tenants":
            return self._resp(201, {"api_key": "mock-key", "name": (body or {}).get("name")})
        if method == "POST" and path == "/v1/webhooks":
            return self._resp(201, {"id": "wh_1", "url": (body or {}).get("url")})
        if method == "POST" and m:
            awb, action = m.group(1), m.group(2)
            if awb not in self.by_awb:
                raise KeyError(awb)
            return self._write(awb, action, body or {}, headers)
        raise KeyError(path)

    def _list(self, query):
        if query.get("awb"):
            ev = self.by_awb.get(query["awb"])
            return self._resp(200, {"data": [ev] if ev else [], "next_page": None})
        status = query.get("status", "open")
        pool = [e for e in self.events if self.ship(e["awb"]).get("rto") is None] if status == "open" else \
               [e for e in self.events if self.ship(e["awb"]).get("rto") is not None]  # tenant-scoped
        page = int(query.get("page", 1))
        per = int(query.get("per_page", 50))
        chunk = pool[(page - 1) * per: page * per]
        nxt = page + 1 if page * per < len(pool) else None
        return self._resp(200, {"data": chunk, "page": page, "per_page": per, "total": len(pool),
                                "next_page": nxt})

    def _write(self, awb, action, body, headers):
        idem = headers.get("idempotency-key")
        idem = f"{self._tenant}|{idem}" if idem else None
        if idem and idem in self.idem:
            self.stats["replays"] += 1
            st, out = self.idem[idem]
            return self._resp(st, out, {"Idempotent-Replay": "true"})
        st, out = self._apply(awb, action, body)
        if idem and st < 300:
            self.idem[idem] = (st, out)
        return self._resp(st, out)

    def _apply(self, awb, action, body):
        s = self.ship(awb)
        now = self._now()
        if action == "reattempt":
            slot = body.get("slot")
            try:
                d = date.fromisoformat(str(body.get("date")))
            except ValueError:
                return 422, {"error": {"code": "invalid_date", "message": "date must be YYYY-MM-DD"}}
            today = now.date()
            if slot not in SLOTS:
                return 422, {"error": {"code": "invalid_slot", "message": "slot"}}
            if d < today or d > today + timedelta(days=3):
                return 422, {"error": {"code": "date_out_of_range", "message": "today..+3 days"}}
            if d.weekday() == 6:
                return 422, {"error": {"code": "sunday", "message": "no Sundays"}}
            if any(r["date"] == d.isoformat() and r["slot"] == slot for r in s["reattempts"]):
                self.stats["duplicate_reattempts"] += 1
            s["reattempts"].append({"date": d.isoformat(), "slot": slot, "note": body.get("note", "")})
            s["status"] = "reattempt_scheduled"
            self.stats["reattempt_applied"] += 1
        elif action == "address":
            pin = str(body.get("pincode", ""))
            if not re.fullmatch(r"[1-9]\d{5}", pin) or pin.startswith(self.unserviceable_prefixes):
                return 422, {"error": {"code": "pincode_unserviceable", "message": "pincode"}}
            s["address"] = {k: body.get(k) for k in ("line1", "landmark", "city", "pincode")}
        elif action == "payment-mode":
            s["payment_mode"] = body.get("mode")
        elif action == "rto":
            s["rto"] = body.get("reason", "")
            s["status"] = "rto"
        elif action == "opt-out":
            s["opt_out"] = True
        s["timeline"].append({"ts": now.isoformat(), "event": action, "data": body})
        return 200, {"ok": True, "awb": awb, "action": action}

    # ------------------------------------------------------------ transports
    def transport(self) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            body = None
            if request.content:
                try:
                    body = json.loads(request.content)
                except ValueError:
                    body = None
            query = dict(request.url.params)
            headers = {k.lower(): v for k, v in request.headers.items()}
            try:
                st, hdr, out = self.handle(request.method, request.url.path, query, headers, body)
            except LostResponse:
                raise httpx.ReadError("connection reset (response lost)", request=request)
            return httpx.Response(st, json=out, headers=hdr)
        return httpx.MockTransport(handler)
