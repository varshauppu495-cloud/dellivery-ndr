"""TMS client: rate limiting, retries with backoff, pagination, idempotent writes.

Design notes
------------
* One sliding-window limiter per API key, shared process-wide (the hard limit is 30/min/key;
  we default to 28 and also honour 429 + Retry-After).
* Every write carries a deterministic ``Idempotency-Key`` (sha256 of awb|action|canonical
  payload).  A retry after a lost response therefore replays server-side instead of booking
  the courier twice.  Writes without a key are refused by the client.
* Retries: network errors/timeouts, 5xx and 429.  4xx (other than 429) are surfaced
  immediately as non-retryable ``TMSError`` (e.g. invalid date, unserviceable pincode).
"""
from __future__ import annotations

import hashlib
import json
import logging
import random
import threading
import time
from collections import deque
from typing import Any, Callable, Iterator

import httpx

from .config import settings

log = logging.getLogger("tms")


class TMSError(Exception):
    def __init__(self, status: int | None, message: str, *, retryable: bool = False,
                 ambiguous: bool = False, body: Any = None):
        super().__init__(f"TMS {status}: {message}")
        self.status = status
        self.message = message
        self.retryable = retryable      # worth retrying later (5xx / network / 429)
        self.ambiguous = ambiguous      # a write may or may not have been applied
        self.body = body

    @property
    def code(self) -> str:
        b = self.body
        if isinstance(b, dict):
            e = b.get("error", b)
            if isinstance(e, dict):
                return str(e.get("code") or e.get("type") or "")
            if isinstance(e, str):
                return e
        return ""


class RateLimiter:
    """Sliding window: at most ``rpm`` calls in any ``window`` seconds."""

    def __init__(self, rpm: int = 28, window: float = 60.0,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.rpm, self.window, self.clock, self.sleep = rpm, window, clock, sleep
        self.calls: deque[float] = deque()
        self.blocked_until = 0.0
        self.lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            with self.lock:
                now = self.clock()
                while self.calls and now - self.calls[0] >= self.window:
                    self.calls.popleft()
                if now < self.blocked_until:
                    wait = self.blocked_until - now
                elif len(self.calls) >= self.rpm:
                    wait = self.window - (now - self.calls[0])
                else:
                    self.calls.append(now)
                    return
            self.sleep(max(wait, 0.01))

    def penalize(self, seconds: float) -> None:
        with self.lock:
            self.blocked_until = max(self.blocked_until, self.clock() + max(seconds, 0.0))


_limiters: dict[str, RateLimiter] = {}
_limiters_lock = threading.Lock()


def limiter_for(key: str, rpm: int | None = None) -> RateLimiter:
    with _limiters_lock:
        lim = _limiters.get(key)
        if lim is None:
            lim = _limiters[key] = RateLimiter(rpm or settings.tms_rpm)
        return lim


def make_idem_key(awb: str, action: str, payload: dict) -> str:
    canon = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "dlv-" + hashlib.sha256(f"{awb}|{action}|{canon}".encode()).hexdigest()[:40]


_LIST_KEYS = ("data", "items", "ndrs", "events", "results", "records")


def _extract_list(body: Any) -> list[dict]:
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        # A single NDR record (has its own "items" = order lines): not a wrapper.
        if body.get("ndr_id") or (body.get("awb") and body.get("reason_code")):
            return [body]
        for k in _LIST_KEYS:
            v = body.get(k)
            if isinstance(v, list):
                return v
        for v in body.values():  # tolerate {"ndr": {"events": [...]}}
            if isinstance(v, dict):
                got = _extract_list(v)
                if got:
                    return got
    return []


def _extract_next_page(body: Any) -> Any:
    if isinstance(body, dict):
        if "next_page" in body:
            return body["next_page"]
        for k in ("pagination", "meta", "paging"):
            if isinstance(body.get(k), dict) and "next_page" in body[k]:
                return body[k]["next_page"]
    return None


class TMSClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None, *,
                 rpm: int | None = None, max_retries: int | None = None,
                 backoff: float | None = None, timeout: float | None = None,
                 transport: Any = None, sleep: Callable[[float], None] = time.sleep,
                 limiter: RateLimiter | None = None):
        self.base = (base_url or settings.tms_base_url).rstrip("/")
        self.key = api_key or settings.tms_api_key
        self.max_retries = settings.tms_max_retries if max_retries is None else max_retries
        self.backoff = settings.tms_backoff_base if backoff is None else backoff
        self.sleep = sleep
        self.limiter = limiter or limiter_for(self.key or "anon", rpm)
        tr = transport if transport is not None else settings.tms_transport
        self.http = httpx.Client(timeout=timeout or settings.tms_timeout, transport=tr)
        self.calls = 0          # for tests/metrics
        self.retries = 0

    def close(self) -> None:
        self.http.close()

    # ------------------------------------------------------------------ core
    def _backoff_delay(self, attempt: int) -> float:
        return min(8.0, self.backoff * (2 ** attempt)) * (0.75 + random.random() * 0.5)

    def _request(self, method: str, path: str, *, params: dict | None = None,
                 json_body: dict | None = None, idem_key: str | None = None) -> Any:
        if method != "GET" and not idem_key:
            raise ValueError("write requests require an Idempotency-Key")
        headers = {"Authorization": f"Bearer {self.key}", "Accept": "application/json"}
        if idem_key:
            headers["Idempotency-Key"] = idem_key
        last: TMSError | None = None
        for attempt in range(self.max_retries + 1):
            self.limiter.acquire()
            self.calls += 1
            try:
                r = self.http.request(method, self.base + path, params=params, json=json_body,
                                      headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last = TMSError(None, f"network error: {type(e).__name__}", retryable=True,
                                ambiguous=method != "GET")
            else:
                sc = r.status_code
                if sc < 400:
                    return self._json(r)
                body = self._json(r, quiet=True)
                if sc == 429:
                    ra = self._retry_after(r)
                    self.limiter.penalize(ra)
                    last = TMSError(429, "rate limited", retryable=True, body=body)
                    self.retries += 1
                    continue  # limiter.acquire() will wait out Retry-After
                if sc >= 500:
                    last = TMSError(sc, "server error", retryable=True,
                                    ambiguous=method != "GET", body=body)
                elif sc == 409 and idem_key and attempt == 0:
                    # in-flight duplicate: give the first request time to finish, replay once
                    last = TMSError(409, "conflict", retryable=True, ambiguous=True, body=body)
                else:
                    raise TMSError(sc, self._msg(body) or f"http {sc}", retryable=False, body=body)
            if attempt < self.max_retries:
                self.retries += 1
                self.sleep(self._backoff_delay(attempt))
        assert last is not None
        log.warning("TMS %s %s failed after retries: %s", method, path, last.status)
        raise last

    @staticmethod
    def _retry_after(r: httpx.Response) -> float:
        try:
            return max(0.5, min(float(r.headers.get("Retry-After", "1")), 65.0))
        except ValueError:
            return 1.0

    @staticmethod
    def _json(r: httpx.Response, quiet: bool = False) -> Any:
        if not r.content:
            return {}
        try:
            return r.json()
        except ValueError:
            return {"raw": r.text[:500]} if quiet else {"raw": r.text[:2000]}

    @staticmethod
    def _msg(body: Any) -> str:
        if isinstance(body, dict):
            e = body.get("error", body)
            if isinstance(e, dict):
                return str(e.get("message") or e.get("code") or "")
            return str(e)[:300]
        return ""

    # ------------------------------------------------------------------ reads
    def list_ndr(self, *, status: str | None = "open", page: int = 1, per_page: int = 50) -> tuple[list[dict], Any]:
        params: dict[str, Any] = {"page": page, "per_page": per_page}
        if status:
            params["status"] = status
        body = self._request("GET", "/v1/ndr", params=params)
        return _extract_list(body), _extract_next_page(body)

    def iter_ndr(self, *, status: str | None = "open", per_page: int = 50, max_pages: int = 500) -> Iterator[dict]:
        page: Any = 1
        seen_pages = 0
        seen_ids: set[str] = set()
        while page is not None and seen_pages < max_pages:
            items, nxt = self.list_ndr(status=status, page=int(page), per_page=per_page)
            seen_pages += 1
            new = 0
            for it in items:
                nid = str(it.get("ndr_id") or it.get("awb") or id(it))
                if nid in seen_ids:
                    continue
                seen_ids.add(nid)
                new += 1
                yield it
            if nxt is None or (not items) or (new == 0):
                break
            page = nxt

    def get_ndr_by_awb(self, awb: str) -> dict | None:
        body = self._request("GET", "/v1/ndr", params={"awb": awb})
        if isinstance(body, dict) and body.get("awb") and body.get("reason_code"):
            return body  # real TMS returns the single record itself
        items = _extract_list(body)
        if items:
            return items[0]
        if isinstance(body, dict) and body.get("awb"):
            return body
        return None

    def get_shipment(self, awb: str) -> dict:
        return self._request("GET", f"/v1/shipments/{awb}")

    def check_pincode(self, pincode: str) -> dict:
        """Returns {'serviceable': bool|None, 'raw': body}. None means we could not tell."""
        try:
            body = self._request("GET", f"/v1/pincodes/{pincode}")
        except TMSError as e:
            if e.status in (400, 404, 422):
                return {"serviceable": False, "raw": e.body}
            raise
        ok = None
        if isinstance(body, dict):
            for k in ("serviceable", "is_serviceable", "valid", "available"):
                if k in body:
                    ok = bool(body[k])
                    break
        return {"serviceable": ok, "raw": body}

    # ------------------------------------------------------------------ writes (idempotent)
    def _write(self, awb: str, action: str, path: str, payload: dict, idem_key: str | None) -> Any:
        key = idem_key or make_idem_key(awb, action, payload)
        return self._request("POST", f"/v1/shipments/{awb}/{path}", json_body=payload, idem_key=key)

    def reattempt(self, awb: str, date: str, slot: str, note: str = "", idem_key: str | None = None):
        payload = {"date": date, "slot": slot, "note": note}
        return self._write(awb, "reattempt", "reattempt", payload, idem_key)

    def update_address(self, awb: str, line1: str, landmark: str, city: str, pincode: str,
                       idem_key: str | None = None):
        payload = {"line1": line1, "landmark": landmark, "city": city, "pincode": pincode}
        return self._write(awb, "address", "address", payload, idem_key)

    def set_prepaid(self, awb: str, idem_key: str | None = None):
        return self._write(awb, "payment-mode", "payment-mode", {"mode": "prepaid"}, idem_key)

    def rto(self, awb: str, reason: str, idem_key: str | None = None):
        return self._write(awb, "rto", "rto", {"reason": reason}, idem_key)

    def opt_out(self, awb: str, idem_key: str | None = None):
        return self._write(awb, "opt-out", "opt-out", {}, idem_key)

    def register_webhook(self, url: str):
        return self._request("POST", "/v1/webhooks", json_body={"url": url},
                             idem_key=make_idem_key("webhook", "register", {"url": url}))
