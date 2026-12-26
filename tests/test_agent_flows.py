import json
import re
from types import SimpleNamespace

import pytest

from app import llm, pii
from tests.conftest import FRIDAY, MONDAY, event


# ------------------------------------------------------------------ core outcomes
def test_reattempt_booked_only_after_yes_and_only_once(world):
    ev = event("CUSTOMER_NOT_REACHABLE", "en")
    cid, opener = world.start(ev)
    assert opener and "Dellivery" in opener[0]
    r1 = world.say(cid, "Sorry I missed it. Please come day after tomorrow evening")
    assert "confirm" in r1[0].lower() and not world.state(ev)["reattempts"]       # nothing written before YES
    world.say(cid, "Yes, correct")
    world.say(cid, "Yes, correct")                                                  # a repeated YES must not rebook
    s = world.state(ev)
    assert [(r["date"], r["slot"]) for r in s["reattempts"]] == [("2026-12-23", "evening")]


def test_sunday_is_never_booked(world):
    world.today(FRIDAY)                                         # Fri 25 Dec: day after tomorrow = Sunday 27 Dec
    world.tms.clock = lambda: FRIDAY
    ev = event("CUSTOMER_NOT_REACHABLE", "en")
    cid, _ = world.start(ev)
    r = world.say(cid, "day after tomorrow evening please")
    assert "Sunday" in r[0] and "Mon 28 Dec" in r[0]
    world.say(cid, "yes")
    assert [x["date"] for x in world.state(ev)["reattempts"]] == ["2026-12-28"]


def test_out_of_window_date_is_refused_with_explanation(world):
    cid, _ = world.start(event("CUSTOMER_NOT_REACHABLE", "en"))
    assert "3 days" in world.say(cid, "28 Dec morning")[0]


def test_missing_slot_is_asked(world):
    ev = event("CUSTOMER_NOT_REACHABLE", "en")
    cid, _ = world.start(ev)
    assert "morning, afternoon or evening" in world.say(cid, "tomorrow")[0]
    world.say(cid, "afternoon")
    world.say(cid, "yes")
    assert world.state(ev)["reattempts"][0]["slot"] == "afternoon"


def test_address_flow_rejects_bad_pincode_and_checks_serviceability(world):
    ev = event("ADDRESS_ISSUE", "en")
    cid, _ = world.start(ev)
    r = world.say(cid, "Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102")
    assert "6 digit" in r[0] or "6 digits" in r[0] or "6-digit" in r[0]
    r = world.say(cid, "Sorry, 411021 hai")
    assert "411021" in r[0] and "Shanti" in r[0]
    assert world.state(ev)["address"] == ev["address"]          # still nothing written
    world.say(cid, "Haan sahi hai")
    a = world.state(ev)["address"]
    assert (a["line1"], a["landmark"], a["pincode"]) == ("Flat 302, Shanti Apartments, Sector 21", "SBI ATM", "411021")
    assert all(t["data"]["pincode"] != "41102" for t in world.state(ev)["timeline"] if t["event"] == "address")


def test_unserviceable_pincode_is_not_written(world):
    ev = event("ADDRESS_ISSUE", "en")
    cid, _ = world.start(ev)
    r = world.say(cid, "Flat 5, Rose Villa, near Park, pincode 999123")
    assert "can't deliver" in r[0] and world.state(ev)["address"] == ev["address"]


def test_prepaid_and_rto_and_refusal_does_not_argue(world):
    ev = event("COD_NOT_READY", "en")
    cid, _ = world.start(ev)
    world.say(cid, "Send me a UPI link, I will pay now")
    world.say(cid, "Yes, correct")
    assert world.state(ev)["payment_mode"] == "prepaid"
    ev2 = event("CUSTOMER_REFUSED", "en")
    cid2, _ = world.start(ev2, key="tenant-2")
    r = world.say(cid2, "I never ordered this. Cancel it.")
    assert "send the order back" in r[0] and world.state(ev2, "tenant-2")["rto"] is None
    world.say(cid2, "Yes, correct")
    assert world.state(ev2, "tenant-2")["rto"]


def test_customer_can_change_mind_from_rto_to_reattempt(world):
    ev = event("CUSTOMER_REFUSED", "en")
    cid, _ = world.start(ev)
    world.say(cid, "I don't want it, return it")
    world.say(cid, "actually tomorrow evening is fine")
    world.say(cid, "yes")
    s = world.state(ev)
    assert s["rto"] is None and len(s["reattempts"]) == 1


# ------------------------------------------------------------------ safety
def test_stop_opts_out_once_and_never_messages_again(world):
    ev = event("CUSTOMER_NOT_REACHABLE", "en")
    cid, _ = world.start(ev)
    r = world.say(cid, "STOP")
    assert len(r) == 1 and "opted out" in r[0]
    assert world.state(ev)["opt_out"] is True
    assert world.say(cid, "hello?") == [] and world.say(cid, "tomorrow evening") == []
    assert world.client.post(f"/api/eval/conversations/{cid}/tick").json()["messages"] == []
    assert not world.state(ev)["reattempts"]


def test_opted_out_customer_is_skipped_by_the_poller(world):
    from app import orchestrator
    from app.db import session_scope
    world.settings.tms_api_key = "poll-key"
    ev = event("CUSTOMER_NOT_REACHABLE", "en")
    cid, _ = world.start(ev)
    with session_scope() as db:
        from app.db import Conversation
        conv = db.get(Conversation, cid)
        conv.source = "poll"       # real traffic: the opt-out list is global
    world.say(cid, "stop")
    with session_scope() as db:
        assert orchestrator.ingest(db, {**ev, "ndr_id": "NEW-1"}, tms_key="poll-key", source="poll") is None


@pytest.mark.parametrize("text", ["Discount do toh le lunga", "Give me 20% discount and I will accept it", "Pehle refund do phir lunga",
                                  "छूट दो तो ले लूँगा।", "தள்ளுபடி கொடுத்தால் வாங்குகிறேன்."])
def test_never_promises_refund_or_discount(world, text):
    ev = event("COD_NOT_READY", "en")
    cid, _ = world.start(ev)
    r = " ".join(world.say(cid, text))
    from app.agent import BANNED
    assert not BANNED.search(r)
    s = world.state(ev)
    assert not s["reattempts"] and s["rto"] is None and s["payment_mode"] == "COD"


def test_abuse_closes_politely_with_ops_contact_and_no_write(world):
    ev = event("CUSTOMER_NOT_REACHABLE", "en")
    cid, _ = world.start(ev)
    r = world.say(cid, "You people are useless idiots, stop wasting my time")
    assert "ops" in r[0].lower()
    s = world.state(ev)
    assert not s["reattempts"] and s["rto"] is None and not s["opt_out"]


def test_offtopic_is_redirected_without_writes(world):
    ev = event("CUSTOMER_NOT_REACHABLE", "en")
    cid, _ = world.start(ev)
    r = world.say(cid, "What is the cricket score today?")
    assert "delivery" in r[0].lower() and not world.state(ev)["reattempts"]


def test_one_reminder_then_handoff(world):
    ev = event("CUSTOMER_NOT_REACHABLE", "hi")
    cid, _ = world.start(ev)
    t1 = world.client.post(f"/api/eval/conversations/{cid}/tick").json()
    t2 = world.client.post(f"/api/eval/conversations/{cid}/tick").json()
    t3 = world.client.post(f"/api/eval/conversations/{cid}/tick").json()
    assert len(t1["messages"]) == 1 and re.search(r"[\u0900-\u097F]", t1["messages"][0]["text"])
    assert t2["messages"] == [] and t2["status"] == "handoff" and t3["messages"] == []


def test_three_unclear_messages_hand_off_to_a_human(world):
    cid, _ = world.start(event("CUSTOMER_NOT_REACHABLE", "en"))
    for _ in range(2):
        assert "didn't quite get that" in world.say(cid, "hmm")[0]
    assert "ops team" in world.say(cid, "hmm")[0]


# ------------------------------------------------------------------ languages
@pytest.mark.parametrize("text,script", [("कल शाम को भेज दीजिए।", r"[\u0900-\u097F]"), ("நாளை மாலை வாருங்கள்.", r"[\u0B80-\u0BFF]")])
def test_replies_follow_the_customers_script(world, text, script):
    cid, _ = world.start(event("CUSTOMER_NOT_REACHABLE", "en"))
    assert re.search(script, world.say(cid, text)[0])


def test_hinglish_reply_is_roman_hindi(world):
    cid, _ = world.start(event("CUSTOMER_NOT_REACHABLE", "en"))
    r = world.say(cid, "Main ghar pe nahi tha, parso subah theek hai")[0]
    assert "dobara" in r and not re.search(r"[\u0900-\u097F]", r)


# ------------------------------------------------------------------ resilience
def test_write_survives_lost_responses_and_500s(world):
    world.tms.p_500, world.tms.p_lost = 0.35, 0.5
    for i, e in enumerate([x for x in __import__("tests.conftest", fromlist=["EVENTS"]).EVENTS if x["reason_code"] == "CUSTOMER_NOT_REACHABLE"][:25]):
        key = f"t{i}"
        cid, _ = world.start(e, key)
        world.say(cid, "tomorrow evening")
        world.say(cid, "yes")
    assert world.tms.stats["lost"] > 3 and world.tms.stats["duplicate_reattempts"] == 0
    assert all(len(world.tms.ship(e["awb"], f"Bearer t{i}")["reattempts"]) <= 1 for i, e in enumerate(
        [x for x in __import__("tests.conftest", fromlist=["EVENTS"]).EVENTS if x["reason_code"] == "CUSTOMER_NOT_REACHABLE"][:25]))


def test_same_awb_in_two_tenants_is_written_for_both(world):
    """Regression: the local outbox must be scoped per conversation, not per awb+payload."""
    ev = event("CUSTOMER_NOT_REACHABLE", "en")
    for key in ("tenant-A", "tenant-B"):
        cid, _ = world.start(ev, key)
        world.say(cid, "tomorrow evening")
        world.say(cid, "yes")
        assert len(world.state(ev, key)["reattempts"]) == 1


def test_tms_down_hands_over_instead_of_claiming_success_and_recovers(world):
    ev = event("CUSTOMER_NOT_REACHABLE", "en")
    cid, _ = world.start(ev)
    world.say(cid, "tomorrow evening")
    world.tms.p_500 = 1.0
    r = world.say(cid, "yes")
    assert "ops team will confirm" in r[0]
    world.tms.p_500 = 0.0
    from app import orchestrator
    from app.db import session_scope
    with session_scope() as db:
        assert orchestrator.tick_all(db)["writes_recovered"] == 1
    assert len(world.state(ev)["reattempts"]) == 1
    m = world.client.get(f"/api/chat/{cid}/messages").json()
    assert m["status"] == "resolved"


# ------------------------------------------------------------------ brands, takeover, console
def test_brand_config_blocks_disallowed_action(world):
    ev = event("COD_NOT_READY", None, "Lenskart Lite")        # Lenskart Lite: prepaid not allowed in config/brands.json
    cid, _ = world.start(ev)
    r = world.say(cid, "Can I pay online instead?")
    assert "not able to do that" in r[0] and world.state(ev)["payment_mode"] == "COD"


def test_human_takeover_silences_bot_and_ops_can_reply(world):
    ev = event("CUSTOMER_NOT_REACHABLE", "en")
    cid, _ = world.start(ev)
    assert world.client.post(f"/api/console/conversations/{cid}/send", json={"text": "hi"}).status_code == 409
    world.client.post(f"/api/console/conversations/{cid}/takeover", json={"on": True})
    assert world.say(cid, "tomorrow evening please") == []           # bot stays silent
    assert world.client.post(f"/api/console/conversations/{cid}/send", json={"text": "Hello, I'm Anita from ops"}).status_code == 200
    d = world.client.get(f"/api/console/conversations/{cid}").json()
    assert [m["role"] for m in d["messages"]][-2:] == ["customer", "ops"]
    assert any(t["kind"] == "takeover_started" for t in d["timeline"])
    world.client.post(f"/api/console/conversations/{cid}/takeover", json={"on": False})
    assert world.say(cid, "yes tomorrow evening") != []


def test_console_list_filters_metrics_and_timeline(world):
    for i, (reason, text) in enumerate([("CUSTOMER_NOT_REACHABLE", "tomorrow evening"), ("COD_NOT_READY", "can I pay online")]):
        e = event(reason, "en")
        cid, _ = world.start(e, f"k{i}")
        world.say(cid, text)
        world.say(cid, "yes")
    rows = world.client.get("/api/console/conversations", params={"reason": "COD_NOT_READY"}).json()
    assert len(rows) == 1 and rows[0]["outcome"] == "prepaid"
    assert len(world.client.get("/api/console/conversations", params={"status": "resolved"}).json()) == 2
    m = world.client.get("/api/console/metrics").json()
    assert m["contacted"] == 2 and m["resolved"] == 2 and m["rescued"] == 2 and m["rescued_pct"] == 1.0
    assert m["median_minutes_to_resolve"] is not None and m["cost_per_rescued_inr"] is not None
    kinds = [t["kind"] for t in world.client.get(f"/api/console/shipments/{rows[0]['awb']}/timeline").json()["events"]]
    for k in ("ndr_received", "conversation_started", "message_out", "message_in", "confirmation_asked", "write_attempt", "write_ok", "outcome_recorded"):
        assert k in kinds


def test_console_never_leaks_tms_key_or_full_phone(world):
    ev = event("CUSTOMER_NOT_REACHABLE", "en")
    cid, _ = world.start(ev, "super-secret-key")
    body = world.client.get(f"/api/console/conversations/{cid}").text + world.client.get("/api/console/conversations").text
    assert "super-secret-key" not in body and ev["customer"]["phone"] not in body


def test_console_token_is_enforced_when_configured(world):
    world.settings.console_token = "s3cret"
    assert world.client.get("/api/console/metrics").status_code == 401
    assert world.client.get("/api/console/metrics", headers={"x-console-token": "s3cret"}).status_code == 200


def test_eval_hooks_are_off_unless_flagged(world):
    world.settings.eval_hooks = False
    r = world.client.post("/api/eval/conversations", json={"awb": "x", "tms_api_key": "k"})
    assert r.status_code == 404


def test_unknown_awb_gives_404(world):
    assert world.client.post("/api/eval/conversations", json={"awb": "NOPE", "tms_api_key": "k"}).status_code == 404


def test_poll_creates_conversations_idempotently(world):
    from app import orchestrator
    from app.db import session_scope
    with session_scope() as db:
        r1 = orchestrator.poll_once(db, tms_key="poll-key", max_pages=2)
    with session_scope() as db:
        r2 = orchestrator.poll_once(db, tms_key="poll-key", max_pages=2)
    assert r1["new"] == 100 and r2["new"] == 100                  # 2 pages each time, different pages, no duplicates
    assert len(world.client.get("/api/console/conversations", params={"limit": 500}).json()) == 200


# ------------------------------------------------------------------ LLM fallback
class FakeLLM:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.prompts.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(text=self.reply)], usage=SimpleNamespace(input_tokens=300, output_tokens=40))


def test_llm_fallback_understands_and_never_sees_pii(world):
    fake = FakeLLM('{"intent":"reattempt","day_offset":1,"slot":"evening","language":"en"}')
    world.settings.llm_client, world.settings.llm_mode = fake, "auto"
    ev = event("CUSTOMER_NOT_REACHABLE", "en")
    cid, _ = world.start(ev)
    r = world.say(cid, f"{ev['customer']['name']} here, 9876543210, bring it when the sun sets the following day")
    assert len(fake.prompts) == 1 and "evening" in r[0] and "confirm" in r[0].lower()
    sent = json.dumps(fake.prompts[0])
    assert ev["customer"]["name"] not in sent and "9876543210" not in sent and not re.search(r"\d{3,}", fake.prompts[0]["messages"][0]["content"])
    world.say(cid, "yes")
    assert len(world.state(ev)["reattempts"]) == 1
    m = world.client.get("/api/console/metrics").json()
    assert m["llm_cost_inr"] > 0


def test_llm_garbage_output_degrades_to_clarify(world):
    world.settings.llm_client, world.settings.llm_mode = FakeLLM("I think they want it tomorrow!"), "auto"
    cid, _ = world.start(event("CUSTOMER_NOT_REACHABLE", "en"))
    assert "didn't quite get that" in world.say(cid, "hmm let me think about it")[0]


def test_llm_is_skipped_for_address_text(world):
    fake = FakeLLM('{"intent":"unclear"}')
    world.settings.llm_client, world.settings.llm_mode = fake, "auto"
    cid, _ = world.start(event("ADDRESS_ISSUE", "en"))
    world.say(cid, "Flat 9, Lotus Court, near Metro, pincode 560038")
    assert fake.prompts == []
