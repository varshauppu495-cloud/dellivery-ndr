# Walkthrough notes (for the 20-minute review)

## 1. Role-play: explaining a wrong reschedule to Ritu (Dellivery ops head)

Say it plainly, in this order: **what happened, what it cost, what is fixed now, what changes.**

*Open:* "A customer was booked for the wrong slot. I want to show exactly what the agent saw and did, and what we've done about it."
1. **Open the shipment timeline** (console -> Timeline). It shows every event: the customer's exact words, the agent's read-back ("I'll ask the courier to re-attempt on Thu 24 Dec, evening, reply YES"), the customer's YES, the write with its idempotency key, the TMS acknowledgement. Nothing is hidden from her team.
2. **Say which kind of failure it was**, and don't blur them:
   * *Misread*: the customer said something the rules or Claude parsed wrongly. The customer saw the read-back and confirmed, so the error passed through one human check; we add the phrase to the regression tests and tighten the read-back (e.g. show the weekday).
   * *Customer changed their mind / misunderstood the read-back*: process issue, not a parsing bug.
   * *TMS/side effect*: a duplicate or lost response. Impossible to double-book by design (same Idempotency-Key on every retry, outbox row); show `write_attempt` / `write_ok` events.
3. **Fix for this customer now**: ops takes over the conversation, confirms the right slot with the customer and corrects it. *Be upfront that the TMS docs expose no "cancel re-attempt" call; a correction is a new re-attempt and the courier app should show the latest. Confirm with Karan how the courier app resolves two bookings.*
4. **What changes**: weekday in every read-back (done); next: a "wrong write reported by ops" counter in the console (not built yet), daily review of a sample of confirmed re-attempts in week 1, and any new phrasing added to `tests/`.
5. **Don't**: blame the customer, hide behind "the AI", or promise it can never happen again. Promise detection and a short feedback loop.

## 2. Scoping trade-offs (talk track)
* Built the *whole loop* thin rather than any one piece deep: ingest -> chat -> write-back -> console -> metrics.
* **Templates over generation**: lower flexibility, zero chance of a promise or off-brand claim; Claude only classifies.
* **Confirm before write**: one more turn per rescue (costs some conversion) buys near-zero wrong writes. Measure both in week 1; relax it for high-confidence, low-risk cases only with data.
* **Web chat instead of WhatsApp BSP**: Meta template approval is a multi-week dependency; the channel is an adapter, so go-live changes one file.
* **Skipped**: voice, SSO, analytics warehouse, proactive pre-attempt nudges.
* **Postgres + cron** instead of queues/streams: right for 2,000 events/day at 30 req/min; revisit past ~10k.

## 3. What to measure in week 1 of a real rollout
1. **Safety first (must be 0)**: duplicate bookings, messages after STOP, promise wording, wrong-write reports from ops. Review 100% of conversations on day 1, then a sample.
2. **Speed**: time from failed attempt to first message (target < 30 min), time to resolve (median < 2 h), % hitting the 30 min SLA.
3. **Funnel**: contacted -> replied -> confirmed -> TMS write OK -> **delivered on the booked attempt** (needs TMS status join). Split by reason, language, brand, hour of day.
4. **Baselines**: RTO rate per pilot brand vs a holdout group the desk keeps calling the old way; the desk's 35% reach rate for comparison.
5. **Quality signals**: share routed to human (unclear x3, write_failed), abuse closures, opt-out rate (a spike means tone/timing problems), language-switch mid-chat, how often ops edits a booked slot.
6. **Unit economics**: Rs per rescued shipment (tokens + channel), against the Rs 150-200 RTO cost and the Rs 10 finance line.
7. **Data to harvest for the rules/LLM**: every `unclear` message, labelled by ops, becomes next week's test cases.
