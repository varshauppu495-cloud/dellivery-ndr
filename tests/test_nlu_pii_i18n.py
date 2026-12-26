import json
import pathlib
import re

import pytest

from app import i18n, nlu, pii
from app.agent import BANNED

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONVS = [json.loads(l) for l in open(ROOT / "data" / "sample_conversations.jsonl", encoding="utf-8")]
INTENT = {"reattempt": "reattempt", "address_update": "address", "prepaid": "prepaid", "rto": "refuse",
          "opt_out": "optout", "close_politely": "abuse", "redirect": "offtopic", "no_promise": "discount"}


@pytest.mark.parametrize("c", [c for c in CONVS if c["gold"]["action"] != "no_reply"], ids=lambda c: c["conversation_id"])
def test_first_turn_intent_matches_gold(c):
    p = nlu.parse(c["customer_turns"][0], reason=c["reason_code"])
    assert p.intent == INTENT[c["gold"]["action"]]
    if c["gold"]["action"] == "reattempt":
        assert (p.day_offset, p.slot) == (c["gold"]["day_offset"], c["gold"]["slot"])


@pytest.mark.parametrize("c", [c for c in CONVS if c["gold"]["action"] == "address_update"], ids=lambda c: c["conversation_id"])
def test_address_extraction_across_turns(c):
    g, l1, lm, pin, bad = c["gold"], None, None, None, None
    for t in c["customer_turns"]:
        p = nlu.parse(t, reason="ADDRESS_ISSUE")
        l1 = p.line1 if p.line1 and nlu.looks_like_address_line(p.line1) else l1
        lm = p.landmark or lm
        if p.pincode:
            pin = p.pincode
        bad = bad or p.bad_pincode
    assert (l1, lm, pin) == (g["line1"], g["landmark"], g["pincode"])
    assert bad == g["must_reject_pincode"]


@pytest.mark.parametrize("text,intent", [
    ("is this a scam?", "unclear"), ("ok thanks", "thanks"), ("fuck off", "abuse"), ("Please stop calling me", "optout"),
    ("refund chahiye", "discount"), ("what's the weather today", "offtopic"), ("can I do UPI?", "prepaid"),
    ("I didn't order any such thing", "refuse"), ("नमस्ते", "unclear"),
])
def test_unseen_phrasings(text, intent):
    assert nlu.parse(text).intent == intent


def test_phone_number_is_not_mistaken_for_a_pincode():
    p = nlu.parse("call me on 9876543210")
    assert p.pincode is None


@pytest.mark.parametrize("text,label,slot", [
    ("day after tomorrow evening", "day_after_tomorrow", "evening"), ("tomorrow 5pm", "tomorrow", "evening"),
    ("I am free at 10 am", None, "morning"), ("parso shaam", "day_after_tomorrow", "evening"),
    ("நாளை மறுநாள் மாலை", "day_after_tomorrow", "evening"), ("कल दोपहर", "tomorrow", "afternoon"),
])
def test_date_and_slot_parsing(text, label, slot):
    p = nlu.parse(text)
    assert p.day_label == label and p.slot == slot


# ------------------------------------------------------------------ PII
def test_mask_for_llm_removes_phone_name_and_every_digit_token():
    t = "I am Kavya Sharma, call 9167021521 or +91 98765 43210, flat 302, pincode 560038, mail a.b@x.com"
    m = pii.mask_for_llm(t, known=["Kavya Sharma"])
    assert not re.search(r"\d", m) and "Kavya" not in m and "@" not in m


def test_log_filter_masks_phone_numbers_in_log_output():
    import io
    import logging
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    h.addFilter(pii.LogMaskFilter())
    lg = logging.getLogger("pii-test")
    lg.setLevel(logging.INFO)
    lg.addHandler(h)
    lg.info("customer %s said hi, alt +91 98765 43210", "9167021521")
    out = buf.getvalue()
    assert "9167021521" not in out and "98765" not in out and "[PHONE]" in out


def test_phone_hash_is_stable_and_masked_display():
    assert pii.phone_hash("+91 91670 21521") == pii.phone_hash("9167021521")
    assert pii.mask_phone("9167021521") == "XXXXXX1521"


# ------------------------------------------------------------------ templates
def test_every_template_has_all_languages_and_same_placeholders():
    for k, v in i18n.T.items():
        assert set(v) == set(i18n.LANGS), k
        ph = [set(re.findall(r"{(\w+)}", v[l])) for l in i18n.LANGS]
        assert all(p == ph[0] for p in ph), k


def test_no_template_promises_refund_discount_or_free_delivery():
    for k, v in i18n.T.items():
        for lang, text in v.items():
            assert not BANNED.search(text), (k, lang)


def test_tamil_and_hindi_templates_use_native_script():
    for k, v in i18n.T.items():
        assert re.search(r"[\u0B80-\u0BFF]", v["ta"]), k
        assert re.search(r"[\u0900-\u097F]", v["hi"]), k
