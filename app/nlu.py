"""Rules-based NLU for English / Hinglish / Hindi (Devanagari) / Tamil (Tamil script).

Deterministic and unit-tested; the LLM (app/llm.py) is only consulted when this module
returns ``intent == "unclear"``.  Nothing here ever sees the TMS or the database.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta

from .config import now_ist

# ----------------------------------------------------------------------------- helpers
_DIGIT_MAP = {ord(c): str(i) for i, c in enumerate("०१२३४५६७८९")}
_DIGIT_MAP.update({ord(c): str(i) for i, c in enumerate("௦௧௨௩௪௫௬௭௮௯")})


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").translate(_DIGIT_MAP)
    return re.sub(r"\s+", " ", t).strip()


def mk(latin: list[str] = (), indic: list[str] = ()) -> re.Pattern:
    parts = []
    if latin:
        parts.append(r"(?<![a-z0-9])(?:%s)(?![a-z0-9])" % "|".join(latin))
    if indic:
        parts.append("|".join(re.escape(s) for s in indic))
    return re.compile("|".join(parts), re.I)


# ----------------------------------------------------------------------------- lexicons
STOP_EXACT = re.compile(r"^\W*(stop|unsubscribe|opt\s*out|நிறுத்து|நிறுத்துங்கள்|रोकिए|रुको|बंद)\W*$", re.I)
STOP_PHRASE = re.compile(
    r"(?<![a-z])stop\b.{0,30}(messag|bhej|text|call|contact|sms|whatsapp|notif|msg|mat)"
    r"|(messag|msg|sms|whatsapp|call).{0,25}(band|stop|mat\s*(karo|bhejo)|nahi\s*chahiye)"
    r"|unsubscribe|opt[\s-]*out|do\s*not\s*(contact|message|text)|don'?t\s*(contact|message|text)"
    r"|(मैसेज|संदेश|मेसेज|मैसेज).{0,15}(बंद|मत)|(बंद|मत).{0,15}(मैसेज|संदेश|मेसेज)"
    r"|செய்தி.{0,15}(அனுப்பாதீர்|நிறுத்த)|மெசேஜ்.{0,15}(அனுப்பாதீர்|நிறுத்த)",
    re.I)

ABUSE = mk(
    latin=["idiots?", "stupid", "useless", r"shut\s*up", r"go\s*to\s*hell", r"fuck\w*", "bastards?", "bloody", r"wasting\s+my\s+time", "pagal", "bekaar",
           "bekar", "bakwas", "harami", r"chutiy\w*", "bc", "mc", "saala", "sala", "kutta", "kamine", "gadha",
           r"dimaag\s+mat\s+khao", r"dimag\s+mat\s+khao", r"baar\s*baar", r"pareshan\s+mat", r"pareshaan\s+mat",
           r"tang\s+mat", r"bhaad\s+mein", r"bhad\s+mein"],
    indic=["बेकार", "परेशान मत", "पागल", "बकवास", "गंदे", "कमीने", "हरामी", "बार बार", "तंग मत", "दिमाग मत", "भाड़ में",
           "பயனற்ற", "தொல்லை", "முட்டாள்", "பைத்தியம்", "மோசடி", "குப்பை", "வெட்கம்", "அறிவு கெட்ட", "நாசமா"])

DISCOUNT = mk(
    latin=["discounts?", "refunds?", r"cash\s*back", "coupons?", r"free\s+deliver\w*", r"money\s*back", r"waive\w*",
           r"\d+\s*%\s*off", r"off\s+on\s+(?:the\s+)?price", r"price\s+(?:cut|reduc\w+|down)", "compensation",
           "chhoot", "chhut", r"chut\s+do", "sasta", r"paise\s+wapas", r"paisa\s+wapas", r"paise\s+return", r"kam\s+karo\s+price",
           r"price\s+kam", r"free\s+mein", r"free\s+me"],
    indic=["छूट", "डिस्काउंट", "रिफंड", "कैशबैक", "पैसे वापस", "पैसा वापस", "मुफ्त डिलीवरी", "कम कीमत", "कीमत कम",
           "தள்ளுபடி", "ரீஃபண்ட்", "ரிஃபண்ட்", "கேஷ்பேக்", "பணம் திரும்ப", "விலை குறை", "இலவச டெலிவரி"])

REFUSE = mk(
    latin=[r"never\s+ordered", r"did\s*n'?o?t\s+order", r"did\s+not\s+order", r"not\s+ordered", r"didn'?t\s+place", r"not\s+mine",
           r"cancel\w*", r"don'?t\s+want", r"do\s+not\s+want", r"dont\s+want", r"no\s+longer\s+want", r"return\s+(?:it|this|the)",
           r"send\s+(?:it\s+)?back", r"take\s+(?:it\s+)?back", r"not\s+interested", r"no\s+need",
           r"order\s+(?:hi\s+)?nahi\s+kiya", r"maine\s+order\s+nahi", r"order\s+nahi\s+(?:diya|kiya|kara)", r"nahi\s+chahiye",
           r"nahin\s+chahiye", r"nhi\s+chahiye", r"wapas\s+le\s*(?:jao|jaao|lo|jaiye)", r"wapas\s+bhej", r"return\s+kar\w*",
           r"mat\s+bhejo\s+order", r"cancel\s+kar\w*", "lautao", r"vapas\s+le"],
    indic=["ऑर्डर नहीं किया", "आर्डर नहीं किया", "नहीं चाहिए", "नही चाहिए", "वापस ले जा", "वापस भेज", "वापस ले", "रद्द", "कैंसल",
           "ஆர்டர் செய்யவில்லை", "ஆர்டர் பண்ணவில்லை", "வேண்டாம்", "ரத்து", "திருப்பி அனுப்ப", "திருப்பி எடுத்து", "வாங்க மாட்டேன்"])

PREPAID = mk(
    latin=["online", "upi", r"pay\s+now", "prepaid", "pre-paid", r"payment\s+link", r"pay\s*link", r"link\s+(?:bhej|send)\w*",
           r"send\s+(?:me\s+)?(?:a\s+)?(?:upi\s+)?link", r"g\s*pay", "gpay", r"phone\s*pe", "phonepe", "paytm", r"net\s*banking",
           "card", "bhim", r"pay\s+kar", r"pay\s+karta", r"pay\s+kar\s+dunga", r"pay\s+kar\s+dungi", "bhugtan", r"digital\s+pay\w*",
           r"pay\s+online", "transfer"],
    indic=["ऑनलाइन", "यूपीआई", "यू पी आई", "भुगतान", "पेमेंट लिंक", "लिंक भेज", "पे कर", "ஆன்லைன்", "செலுத்த", "யுபிஐ",
           "லிங்க்", "பேமெண்ட்", "கார்டு", "ஜிபே"])

ADDRESS_WORDS = mk(
    latin=["address", "pincode", r"pin\s*code", "pin", "flat", "house", "landmark", r"galat\s+pata", r"pata\s+galat",
           "street", "road", "lane", "colony", "apartment", r"wrong\s+address", "locate", r"find\s+(?:my\s+)?house"],
    indic=["पता", "पिन", "पिनकोड", "फ्लैट", "मकान", "लैंडमार्क", "முகவரி", "பின்கோடு", "பின்", "வீட்டு எண்"])

DELIVER_VERBS = mk(
    latin=[r"deliver\w*", "come", "send", r"bhej\w*", r"aa\s*jao", "aajao", r"aa\s*jana", "aana", "aayiye", "dena", r"de\s*jao",
           r"try\s+again", "re-?attempt", r"reschedul\w*", "again", r"phir\s+se", "dobara", r"wapas\s+aana", "ready", "available",
           r"ok\s+for", "works", r"theek\s+hai", r"thik\s+hai", "chalega", r"i\s+want\s+it", r"i\s+will\s+take", r"want\s+it",
           "chahiye", "lunga", "lungi", r"ghar\s+pe", "home"],
    indic=["भेज", "आ जाइए", "आ जाओ", "आइए", "चाहिए", "चलेगा", "ठीक है", "डिलीवर", "घर पर", "வாருங்கள்", "வாங்க", "அனுப்புங்கள்",
           "வேண்டும்", "டெலிவரி", "வீட்டில்", "சரி"])

YES = mk(
    latin=["yes", "yeah", "yep", "yup", "ya", "ok", "okay", "k", "correct", "right", "sure", r"confirm\w*", "done", "fine",
           r"go\s+ahead", "proceed", r"sounds\s+good", "perfect", "exactly", "haan", "han", "haa", "ha", "haanji", "ji",
           "jee", "theek", "thik", "sahi", "bilkul", r"kar\s+do", "karo", "chalega", r"yes\s+please"],
    indic=["हाँ", "हां", "हा ", "जी", "ठीक", "सही", "बिल्कुल", "कर दो", "कीजिए", "ஆம்", "ஆமாம்", "சரி", "உறுதி", "சரியாக",
           "செய்யுங்கள்", "ஓகே"])

NO = mk(
    latin=["no", "nope", "nah", "wrong", "incorrect", r"not\s+correct", r"not\s+right", "nahi", "nahin", "nhi", "na",
           "galat", r"mat\s+karo", "don'?t"],
    indic=["नहीं", "नही", "गलत", "मत", "இல்லை", "வேண்டாம்", "தவறு", "இல்ல"])

THANKS = mk(latin=["thanks?", r"thank\s*you", "thx", "shukriya", "dhanyavaad", "dhanyawad", r"ok\s*thanks"],
            indic=["धन्यवाद", "शुक्रिया", "நன்றி"])

# Off-topic markers (only used when nothing delivery-related is present)
OFFTOPIC = mk(
    latin=["cricket", "match", "score", "weather", "movie", "recommend", r"phone\s+batao", "song", "joke", "news",
           r"who\s+won", r"kaun\s+jeeta", "ipl", "president", r"prime\s+minister", "bitcoin", "stock", r"good\s+phone",
           r"accha\s+phone", r"best\s+phone", "restaurant", "recipe", r"tell\s+me\s+about", r"capital\s+of", "temperature"],
    indic=["मैच", "क्रिकेट", "स्कोर", "मौसम", "फिल्म", "गाना", "खबर", "மேட்ச்", "கிரிக்கெட்", "ஸ்கோர்", "வானிலை", "படம்",
           "பாடல்", "செய்தி", "போன் பரிந்துரை"])

# ----------------------------------------------------------------------------- dates & slots
SLOT_PATTERNS = {
    "morning": mk(latin=["morning", "subah", "subha", "savere", "sawere", "fajr"],
                  indic=["सुबह", "सवेरे", "காலை"]),
    "afternoon": mk(latin=["afternoon", "dopahar", "dophar", "noon", "lunch"],
                    indic=["दोपहर", "மதியம்", "மதிய"]),
    "evening": mk(latin=["evening", "shaam", "sham", "night", "raat", "tonight", "eve"],
                  indic=["शाम", "रात", "மாலை", "இரவு"]),
}
SLOT_END_HOUR = {"morning": 12, "afternoon": 16, "evening": 20}

DAY_AFTER = mk(latin=[r"day\s+after(?:\s+(?:tomorrow|tmrw|tomorow))?", "parso", "parson", "parsoon", "overmorrow", r"2\s*days?\s*(?:later|from\s+now)"],
               indic=["परसों", "परसो", "நாளை மறுநாள்", "நாளைமறுநாள்", "நாளை மறு நாள்"])
TOMORROW = mk(latin=["tomorrow", "tomorow", "tmrw", "tmr", "kal", r"next\s+day"], indic=["कल", "நாளை"])
TODAY = mk(latin=["today", "aaj", "tonight", r"this\s+evening", r"this\s+afternoon", r"this\s+morning", r"right\s+now"],
           indic=["आज", "இன்று", "இன்றைக்கு"])

WEEKDAYS = [
    (0, mk(latin=["monday", "somvar", "somwar"], indic=["सोमवार", "திங்கள்", "திங்கட்கிழமை"])),
    (1, mk(latin=["tuesday", "tues", "mangalvar", "mangalwar"], indic=["मंगलवार", "செவ்வாய்"])),
    (2, mk(latin=["wednesday", "wed", "budhvar", "budhwar"], indic=["बुधवार", "புதன்"])),
    (3, mk(latin=["thursday", "thurs", "guruvar", "guruwar", "veervar"], indic=["गुरुवार", "बृहस्पतिवार", "வியாழன்"])),
    (4, mk(latin=["friday", "shukravar", "shukrawar"], indic=["शुक्रवार", "வெள்ளி"])),
    (5, mk(latin=["saturday", "shanivar", "shaniwar"], indic=["शनिवार", "சனி"])),
    (6, mk(latin=["sunday", "ravivar", "itwar", "raviwar"], indic=["रविवार", "ஞாயிறு"])),
]
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
IN_N_DAYS = re.compile(r"(?:in\s+(\d)\s+days?|(\d)\s+(?:din|दिन)\s*(?:baad|बाद|mein|में)?|(\d)\s*நாட்களில்|(\d)\s*நாள்)", re.I)
DATE_DM = re.compile(r"\b(\d{1,2})\s*[/-]\s*(\d{1,2})\b")
DATE_D_MON = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.I)
TIME_AMPM = re.compile(r"\b(\d{1,2})(?::\d\d)?\s*(am|pm)\b", re.I)
TIME_BAJE = re.compile(r"\b(\d{1,2})\s*(?:baje|बजे|மணிக்கு)", re.I)

LANDMARK_PRE = re.compile(
    r"(?:^|[\s,])(?:near(?:by)?|next\s+to|opposite(?:\s+to)?|opp\.?|behind|beside|adjacent\s+to|landmark\s*[:\-]?|"
    r"close\s+to|in\s+front\s+of)\s+(?P<lm>[^,;\n]+)", re.I)
LANDMARK_POST = re.compile(
    r"(?P<lm>[^,;\n]+?)\s*(?:ke\s+(?:paas|pass|samne|saamne|saamne|peeche|piche|bagal\s+mein|bagal|aaspaas|aas\s*paas)|"
    r"के\s*(?:पास|सामने|पीछे|बगल|आसपास|नज़दीक|नजदीक)|"
    r"(?:அருகில்|அருகே|பக்கத்தில்|எதிரில்|எதிரே|அருகிலுள்ள))", re.I)
PIN_CTX = re.compile(r"(?:pin\s*code|pincode|pin|पिनकोड|पिन\s*कोड|पिन|பின்\s*கோடு|பின்கோடு|பின்)\s*(?:is|hai|है|ஆகும்)?\s*[:\-]?\s*(\d{3}\s?\d{2,4})", re.I)
ADDR_BOILER = [
    r"^(?:full|complete|new|correct|updated)\s+address\s*(?:is)?\s*[:\-]\s*",
    r"^(?:address|pata|pta)\s+galat\s+(?:hai|he|h)[\s,.:;!-]*",
    r"^(?:sorry|oops|actually|correction|माफ़\s*कीजिए|माफ़ी|माफ़\s*करना|மன்னிக்கவும்|sorry\s*sir|my\s+bad)[\s,.:;!-]*",
    r"^(?:the\s+)?(?:address|pincode|pin\s*code|pin)\s+(?:is\s+)?(?:wrong|incorrect|galat|invalid)[\s,.:;!-]*(?:it\s+is|its|it's)?[\s,.:;!-]*",
    r"^(?:address|pata|pta)\s+galat\s+(?:hai|he|h)[\s,.:;!-]*",
    r"^(?:पता|पते)\s+गलत\s+है[\s,.:;!।-]*", r"^முகவரி\s+தவறு[\s,.:;!-]*",
    r"^(?:my\s+|the\s+|new\s+|correct\s+|sahi\s+)*address\s*(?:is|hai)?[\s:,-]*",
    r"^(?:it\s+is|its|it's|it\s+should\s+be|house\s+is)[\s:,-]+",
    r"^(?:mera|meri)\s+(?:address|pata)\s*(?:hai)?[\s:,-]*",
]
FILLER_ONLY = re.compile(
    r"^(?:sorry|oops|ok(?:ay)?|yes|no|hai|hain|है|हैं|ஆகும்|it\s+is|its|it's|the|pincode|pin|code|is|correct|right|sahi|"
    r"actually|माफ़\s*कीजिए|மன்னிக்கவும்|नहीं|नही|हाँ|हां|जी|ji|haan|nahi|and|का|की|கு|\W)+$", re.I)


# ----------------------------------------------------------------------------- result type
@dataclass
class Parsed:
    text: str
    language: str | None = None          # en | hinglish | hi | ta | None (no signal)
    intent: str = "unclear"
    # one of: optout abuse discount refuse prepaid address reattempt yes no thanks offtopic unclear
    yes: bool = False
    no: bool = False
    day_offset: int | None = None        # raw offset from today (may be out of range)
    day_label: str | None = None
    slot: str | None = None
    pincode: str | None = None           # valid 6-digit
    bad_pincode: str | None = None       # something that looks like a pincode but is not valid
    line1: str | None = None
    landmark: str | None = None
    has_address_signal: bool = False
    wants_delivery: bool = False
    thanks: bool = False
    source: str = "rules"
    flags: list[str] = field(default_factory=list)

    @property
    def has_slots(self) -> bool:
        return any([self.day_offset is not None, self.slot, self.pincode, self.bad_pincode, self.line1, self.landmark])


HINGLISH_MARKERS = re.compile(
    r"\b(haan|han|haa|nahi|nahin|nhi|hai|hain|hoon|hu|kal|parso|parson|aaj|subah|shaam|dopahar|ghar|karo|kar|kya|kyun|mein|me|ke|ki|ka|"
    r"paas|pass|bhej|bhejo|aa|aao|jao|jaao|do|dena|chahiye|mat|galat|sahi|theek|thik|wapas|le|lunga|lungi|raha|rahi|tha|thi|"
    r"bhaiya|sir|ji|abhi|baad|phir|toh|to|main|maine|mera|meri|aap|tum|bhi|pe|se|pata|paise|bhai|baar|dimaag|pagal|bekaar|batao|bata|accha|achha|ek|kaun|kab|kyun|kaise|jeeta|jeeti|mujhe|humko|bhejo|wala|kuch|nahin|tha)\b", re.I)


def detect_language(text: str) -> str | None:
    t = norm(text)
    if re.search(r"[\u0B80-\u0BFF]", t):
        return "ta"
    if re.search(r"[\u0900-\u097F]", t):
        return "hi"
    words = re.findall(r"[a-z']+", t.lower())
    if not words:
        return None
    marks = len(HINGLISH_MARKERS.findall(t))
    if marks >= 2 or (marks == 1 and len(words) <= 3 and words[0] not in ("ok", "to", "me", "do", "sir", "ji")):
        return "hinglish"
    if marks >= 1 and len(words) <= 6 and not re.search(r"\b(the|is|are|please|my|it|i|you|will|can|want|was|were|this|that)\b", t.lower()):
        return "hinglish"
    if len(words) <= 1:
        return None  # "ok", "yes", "stop": no language signal
    return "en"


# ----------------------------------------------------------------------------- extraction
def parse_pincode(t: str) -> tuple[str | None, str | None]:
    """Return (valid_pincode, suspicious_pincode)."""
    ctx = PIN_CTX.search(t)
    cands: list[str] = []
    if ctx:
        cands.append(re.sub(r"\s", "", ctx.group(1)))
    cands += re.findall(r"(?<!\d)\d{5,7}(?!\d)", t)
    valid = next((c for c in cands if re.fullmatch(r"[1-9]\d{5}", c)), None)
    bad = None if valid else next((c for c in cands if not re.fullmatch(r"[1-9]\d{5}", c)), None)
    return valid, bad


def parse_slot(t: str) -> str | None:
    m = TIME_AMPM.search(t)
    if m:
        h = int(m.group(1)) % 12 + (12 if m.group(2).lower() == "pm" else 0)
        return "morning" if h < 12 else "afternoon" if h < 17 else "evening"
    m = TIME_BAJE.search(t)
    if m and not any(p.search(t) for p in SLOT_PATTERNS.values()):
        h = int(m.group(1))
        return "morning" if 5 <= h <= 11 else "afternoon" if h in (12, 1, 2, 3, 4) else "evening"
    hits = [s for s, p in SLOT_PATTERNS.items() if p.search(t)]
    # "this evening"/"tonight" etc. resolved by pattern; if both morning+evening mentioned take the last
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        pos = {s: max(m.start() for m in SLOT_PATTERNS[s].finditer(t)) for s in hits}
        return max(pos, key=pos.get)
    return None


def parse_day(t: str, today: date | None = None) -> tuple[int | None, str | None]:
    today = today or now_ist().date()
    if DAY_AFTER.search(t):
        return 2, "day_after_tomorrow"
    if TOMORROW.search(t):
        return 1, "tomorrow"
    m = IN_N_DAYS.search(t)
    if m:
        n = next(int(g) for g in m.groups() if g)
        return n, f"in_{n}_days"
    m = DATE_D_MON.search(t)
    if m:
        try:
            d = date(today.year, MONTHS[m.group(2).lower()[:3]], int(m.group(1)))
            if d < today - timedelta(days=30):
                d = d.replace(year=today.year + 1)
            return (d - today).days, d.isoformat()
        except ValueError:
            pass
    m = DATE_DM.search(t)
    if m and not re.search(r"\d{5,}", t):
        try:
            d = date(today.year, int(m.group(2)), int(m.group(1)))
            if d < today - timedelta(days=30):
                d = d.replace(year=today.year + 1)
            return (d - today).days, d.isoformat()
        except ValueError:
            pass
    for wd, pat in WEEKDAYS:
        if pat.search(t):
            off = (wd - today.weekday()) % 7
            if off == 0:
                off = 7 if not TODAY.search(t) else 0
            return off, pat.pattern and ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][wd]
    if TODAY.search(t):
        return 0, "today"
    return None, None


def _drop_preamble(t: str) -> str:
    """Drop leading short sentences with no digits/commas ("Ghar ka number missing tha.")."""
    parts = re.split(r"(?<=[.।!?])\s+", t)
    while len(parts) > 1 and not re.search(r"\d|,", parts[0]) and len(parts[0].split()) <= 9:
        parts.pop(0)
    return " ".join(parts)


def extract_address(text: str) -> tuple[str | None, str | None]:
    """Return (line1, landmark) from free text. Pincode is handled separately."""
    t = norm(text)
    # remove pincode phrases
    t = re.sub(PIN_CTX, " ", t)
    t = re.sub(r"(?<!\d)\d{5,7}(?!\d)", " ", t)
    t = re.sub(r"(?:pin\s*code|pincode|pin|पिनकोड|पिन|பின்கோடு|பின்)\s*(?:is|hai|है)?\s*[:\-]?\s*(?=[,.\s]|$)", " ", t, flags=re.I)
    # strip boilerplate prefixes repeatedly
    changed = True
    while changed:
        changed = False
        for pat in ADDR_BOILER:
            n = re.sub(pat, "", t, count=1, flags=re.I)
            if n != t:
                t, changed = n.strip(), True
    t = _drop_preamble(t)
    changed = True
    while changed:
        changed = False
        for pat in ADDR_BOILER:
            n = re.sub(pat, "", t, count=1, flags=re.I)
            if n != t:
                t, changed = n.strip(), True
    t = re.sub(r"[\s,.;:।-]+$", "", t)
    t = re.sub(r"\s+(?:hai|है|ஆகும்|hain)\s*$", "", t, flags=re.I)
    if not t or FILLER_ONLY.match(t):
        return None, None
    segs = [s.strip(" .;:।") for s in re.split(r"[,;\n]", t) if s.strip(" .;:।")]
    landmark = None
    kept: list[str] = []
    for seg in segs:
        m = LANDMARK_POST.fullmatch(seg) or LANDMARK_POST.search(seg)
        pre = LANDMARK_PRE.search(" " + seg)
        if landmark is None and m and m.group("lm").strip():
            lm = m.group("lm").strip()
            landmark = lm
            before = seg[:m.start()].strip(" ,")
            if before:
                kept.append(before)
            continue
        if landmark is None and pre:
            landmark = pre.group("lm").strip()
            before = (" " + seg)[:pre.start()].strip(" ,")
            if before:
                kept.append(before)
            continue
        kept.append(seg)
    if landmark is None:  # single run-on sentence without commas
        m = LANDMARK_PRE.search(" " + t)
        if m:
            landmark = m.group("lm").strip()
            kept = [(" " + t)[:m.start()].strip(" ,")]
    line1 = ", ".join(s for s in kept if s and not FILLER_ONLY.match(s)) or None
    if landmark:
        landmark = re.sub(r"\s+(?:hai|है)$", "", landmark).strip(" .,")
    return line1, landmark or None


def looks_like_address_line(s: str | None) -> bool:
    if not s:
        return False
    return bool(re.search(r"\d", s)) or bool(re.search(
        r"(?i)\b(flat|house|plot|door|no\.?|apartments?|apt|road|rd|street|st|nagar|sector|colony|lane|villa|floor|block|cross|main|layout|society|tower|bldg|building|chawl|gali|mohalla|extension)\b", s))


# ----------------------------------------------------------------------------- main entry
def parse(text: str, *, reason: str | None = None, awaiting_confirm: bool = False) -> Parsed:
    raw = text or ""
    t = norm(raw)
    low = t.lower()
    p = Parsed(text=t, language=detect_language(t))

    # 1) hard safety intents first
    if STOP_EXACT.match(t) or STOP_PHRASE.search(low):
        p.intent = "optout"
        return p
    if ABUSE.search(low):
        p.intent = "abuse"
        return p
    if DISCOUNT.search(low):
        p.intent = "discount"
        return p

    # 2) slots
    p.pincode, p.bad_pincode = parse_pincode(t)
    p.day_offset, p.day_label = parse_day(low)
    p.slot = parse_slot(low)
    addr_signal = bool(p.pincode or p.bad_pincode or LANDMARK_PRE.search(" " + t) or LANDMARK_POST.search(t) or
                       (ADDRESS_WORDS.search(low) and re.search(r"\d", t)))
    p.has_address_signal = addr_signal
    if addr_signal or reason == "ADDRESS_ISSUE":
        l1, lm = extract_address(t)
        if l1 and (looks_like_address_line(l1) or addr_signal):
            p.line1 = l1
        p.landmark = lm
    p.wants_delivery = bool(DELIVER_VERBS.search(low))

    yes = bool(YES.search(low))
    no = bool(NO.search(low))
    p.thanks = bool(THANKS.search(low))
    short = len(t.split()) <= 4
    p.yes = yes and not (no and not short)
    p.no = no and short and not yes

    refuse = bool(REFUSE.search(low))
    prepaid = bool(PREPAID.search(low))

    # 3) intent decision (order matters)
    if OFFTOPIC.search(low) and not p.wants_delivery and not p.slot and not addr_signal and not refuse and not prepaid:
        p.intent = "offtopic"
    elif refuse and not (p.day_offset is not None and p.slot):
        p.intent = "refuse"
    elif p.pincode or p.bad_pincode or (p.line1 and (LANDMARK_PRE.search(" " + t) or LANDMARK_POST.search(t))) or \
            (ADDRESS_WORDS.search(low) and (re.search(r"galat|wrong|incorrect|गलत|தவறு|change|badal|update|correct", low))):
        p.intent = "address"
    elif prepaid and p.day_offset is None and not p.slot:
        p.intent = "prepaid"
    elif prepaid and (p.day_offset is not None or p.slot):
        p.intent = "prepaid"  # "I'll pay online, send tomorrow": rescue first, slot handled after
        p.flags.append("also_schedule")
    elif p.day_offset is not None or p.slot:
        p.intent = "reattempt"
    elif p.thanks and short and not re.search(r"(?<![a-z])(yes|haan|han|correct|sahi|confirm\w*|theek|thik)(?![a-z])|हाँ|हां|ஆம்", low):
        p.intent = "thanks"
    elif (p.yes or p.no) and short:
        p.intent = "yes" if p.yes else "no"
    elif OFFTOPIC.search(low) and not p.wants_delivery:
        p.intent = "offtopic"
    elif p.wants_delivery and not awaiting_confirm:
        p.intent = "reattempt"
    elif p.yes and not awaiting_confirm:
        p.intent = "yes"
    else:
        p.intent = "unclear"
    return p
