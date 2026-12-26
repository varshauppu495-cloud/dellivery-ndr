import httpx
import pytest

from app.tms import RateLimiter, TMSClient, TMSError, make_idem_key
from mock_tms.mock import MockTMS
from tests.conftest import EVENTS, MONDAY


def client(mock, **kw):
    return TMSClient("http://tms", "k", transport=mock.transport(), sleep=lambda s: None,
                     limiter=RateLimiter(10 ** 6), **kw)


def test_pagination_reads_every_event_once():
    m = MockTMS(EVENTS)
    got = list(client(m).iter_ndr(per_page=50))
    assert len(got) == 2000 and len({g["ndr_id"] for g in got}) == 2000
    assert m.stats["requests"] == 40


def test_pagination_survives_random_500s():
    m = MockTMS(EVENTS, p_500=0.3, seed=1)
    c = client(m)
    assert len(list(c.iter_ndr())) == 2000
    assert m.stats["500s"] > 0 and c.retries > 0


def test_lost_response_never_double_books():
    """The write succeeds server-side but the response is lost; the retry must replay, not re-apply."""
    m = MockTMS(EVENTS, p_lost=0.6, p_500=0.2, seed=5, clock=lambda: MONDAY)
    c = client(m)
    for e in EVENTS[:40]:
        c.reattempt(e["awb"], "2026-12-22", "evening", "n")
    assert m.stats["lost"] > 5 and m.stats["replays"] > 5
    assert m.stats["duplicate_reattempts"] == 0
    assert all(len(m.ship(e["awb"], "Bearer k")["reattempts"]) == 1 for e in EVENTS[:40])


def test_writes_without_idempotency_key_are_refused():
    with pytest.raises(ValueError):
        client(MockTMS(EVENTS))._request("POST", "/v1/shipments/x/rto", json_body={"reason": "r"})


def test_idempotency_key_is_deterministic_and_payload_sensitive():
    a = make_idem_key("A1", "reattempt", {"date": "2026-12-22", "slot": "evening"})
    assert a == make_idem_key("A1", "reattempt", {"slot": "evening", "date": "2026-12-22"})
    assert a != make_idem_key("A1", "reattempt", {"date": "2026-12-23", "slot": "evening"})
    assert a != make_idem_key("A2", "reattempt", {"date": "2026-12-22", "slot": "evening"})


def test_4xx_is_not_retried():
    m = MockTMS(EVENTS, clock=lambda: MONDAY)
    c = client(m)
    with pytest.raises(TMSError) as ei:
        c.reattempt(EVENTS[0]["awb"], "2026-12-27", "evening", "")  # a Sunday
    assert ei.value.status == 422 and not ei.value.retryable and c.calls == 1


def test_exhausted_retries_raise_ambiguous_for_writes():
    m = MockTMS(EVENTS, p_500=1.0)
    c = client(m, max_retries=3)
    with pytest.raises(TMSError) as ei:
        c.rto(EVENTS[0]["awb"], "x")
    assert ei.value.retryable and ei.value.ambiguous and c.calls == 4


def test_rate_limiter_never_exceeds_window():
    t = [0.0]
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        t[0] += s

    lim = RateLimiter(rpm=5, window=60, clock=lambda: t[0], sleep=sleep)
    stamps = []
    for _ in range(12):
        lim.acquire()
        stamps.append(t[0])
    for i, s in enumerate(stamps):
        assert sum(1 for x in stamps if s - 60 < x <= s) <= 5
    assert sleeps  # it did have to wait


def test_429_retry_after_is_honoured():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "7"}, json={})
        return httpx.Response(200, json={"data": [], "next_page": None})

    t = [0.0]
    lim = RateLimiter(rpm=100, clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
    c = TMSClient("http://x", "k", transport=httpx.MockTransport(handler), sleep=lambda s: None, limiter=lim)
    c.list_ndr()
    assert calls["n"] == 2 and t[0] >= 7  # waited out Retry-After before retrying


# ---- regression: real sandbox returns a single record for ?awb= (it has its own "items") ----
REAL_NDR = {
    "ndr_id": "NDRFA3A00001", "awb": "DLVFA3A100000", "brand": "Wakefit",
    "reason_code": "CUSTOMER_NOT_REACHABLE", "attempt_no": 2, "payment_mode": "COD",
    "cod_amount": 399, "customer": {"name": "K S", "phone": "9167021521", "preferred_language": None},
    "address": {"line1": "108, Civil Lines", "city": "Mumbai", "pincode": "400013"},
    "items": [{"sku": "SKU8413", "name": "Kurta", "qty": 1}], "status": "open",
}


def test_get_ndr_by_awb_single_record_with_items_field():
    import httpx
    from app.tms import TMSClient

    def handler(req):
        return httpx.Response(200, json=REAL_NDR)

    c = TMSClient("http://x", "k", transport=httpx.MockTransport(handler), sleep=lambda s: None)
    got = c.get_ndr_by_awb("DLVFA3A100000")
    assert got["awb"] == "DLVFA3A100000" and got["reason_code"] == "CUSTOMER_NOT_REACHABLE"
    assert got["customer"]["name"] == "K S"


def test_extract_list_single_record_not_mistaken_for_wrapper():
    from app.tms import _extract_list
    assert _extract_list(REAL_NDR) == [REAL_NDR]
