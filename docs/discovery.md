# Discovery note: Dellivery NDR Rescue pilot

*Sources: client brief, kick-off transcript, 2,000 NDR events, TMS sandbox docs. (data) = computed from the pilot pack.*

## 1. Users

| Who | What they need |
|---|---|
| **Ritu Malhotra**, Head of Last-Mile Ops (buyer) | One screen: every conversation, who was rescued, cost per rescue (finance asks if > Rs 10). |
| **Fatima + the 40-person NDR desk, Gurugram** | Take over any chat in one click; see why the agent did what it did; stop doing spreadsheets. |
| **Karan**, TMS engineer | An integration that never double-books and never hammers a slow, 30 req/min API. |
| **Customers** (COD buyers, 4 language groups) | A short, polite chat in their language and script. Half reply in Hinglish, UP/Bihar in Hindi script, Tamil Nadu in Tamil. |
| **Brands (2,000)**, **couriers** | Brands: no promises in their name, lower RTO. Couriers: penalised for duplicate bookings. |
| **Legal** | No phone numbers or addresses in third-party AI logs; STOP is final. |

## 2. Today's process and the gap

A failed COD attempt becomes an NDR. The desk calls from a spreadsheet and reaches about **35%**, usually after the courier has already marked the shipment for RTO. About 18% of COD first attempts fail and each RTO costs the brand Rs 150-200. Pilot brands run at **31% RTO**.
Pilot data (data): 2,000 events, all COD, average COD value Rs 926. Reasons: not reachable 37.9%, address 23.1%, future delivery requested 13.5%, refused 13.3%, cash not ready 12.2%. Preferred language: Hindi 33.8%, English 22.6%, Tamil 13.0%, unknown 30.6%. **51% are already on attempt 2**, so the window to act is short. About **87%** of events (not reachable, address, future delivery, cash) can be fixed by one customer answer; refusals (13%) are mostly "confirm and close".

## 3. Success metrics

| Metric | Definition | Target (week 4) |
|---|---|---|
| **RTO rate** (pilot brands) | RTO shipments / NDR shipments, by brand | 31% -> **< 24%** |
| **Re-attempt success** | agent-booked re-attempts delivered on that attempt / agent-booked re-attempts (needs TMS delivery status) | **> 70%** |
| **Time to resolve** | first NDR event -> confirmed write-back, median and p90 | median **< 2 h** |
| Contact within 30 min | conversations opened <= 30 min after the failed attempt | 100% |
| Reply rate, rescued % | customers who replied / contacted; confirmed re-attempt, address fix or prepaid / contacted | tracked from day 1 |
| **Cost per rescued shipment** | (LLM tokens + channel messages) / rescued | **< Rs 10** |
| Guardrails | wrong writes reported by ops, duplicate bookings, messages after STOP, promise wording | **all 0** |

"Rescued" is counted at the confirmed write-back (an intermediate proxy). The real outcome, delivered vs RTO, is joined from TMS status later.

## 4. Scope

**In (built):** NDR ingestion by polling (webhook endpoint too); a conversation per failure reason in 4 languages/scripts; slot / address (with pincode serviceability check) / prepaid / RTO outcomes, each confirmed with the customer before any write; one reminder then hand-off; STOP, abuse, off-topic and discount-request handling; idempotent TMS write-back with an outbox; per-shipment timeline; ops console; per-brand config; eval harness and cost model.

**Out (deliberately):** real WhatsApp Business API (template approval takes weeks; the channel is an adapter, the pilot uses a web chat); outbound voice; refunds, discounts, pricing (never); creating payment links (the TMS does); courier re-routing; multi-issue negotiations (a second change simply restarts the flow); console SSO (shared token only); proactive prevention before the first attempt.

**Trade-offs made:** (1) *templates over free-form generation*: every customer-facing sentence is pre-written and tested, so promises are impossible by construction; (2) *confirm before write*: one extra turn per rescue, but wrong reschedules are the costly failure; (3) *rules first, LLM only as masked fallback*: cheap, fast, testable, with Claude covering phrasing the rules miss; (4) *poll + cron over streaming*: the webhook drops events and the API allows 30 req/min.

## 5. Risks

| Risk | Mitigation / status |
|---|---|
| Duplicate booking on retry (courier penalised) | Deterministic `Idempotency-Key` per awb+action+payload, outbox row before send, same key on every retry. Tested with 30% lost responses: 0 duplicates in 97 bookings. |
| Wrong reschedule (misread day / Sunday / out of window) | Date rules validated before asking; Sunday auto-adjusted and *said so*; write only after explicit YES; full timeline. |
| PII leaves our infra | LLM sees only masked text (no digits, names, phones); address messages never go to the LLM; logs masked; console shows `XXXXXX1234`. |
| Hidden test phrasing differs from samples | Rules were tuned on the samples (100% there is **not** a held-out number); Claude fallback + probes of unseen phrasings. Needs live measurement. |
| TMS response shapes unspecified in docs | Client parses defensively; `scripts/smoke_sandbox.py` prints real shapes. Must be run against the live sandbox before submit. |
| Serverless limits (Vercel) | Postgres via `DATABASE_URL`; 60 s function budget; poll is incremental with a stored cursor; rate limiter is per instance, so 429 + Retry-After is also honoured. |
| WhatsApp policy (24 h window, templates) | Out of scope; the channel is an isolated adapter. |
| Abuse / "never ordered" | Abuse: close politely, ops contact, no write. "Never ordered": confirm RTO, don't argue (per Ritu). |
