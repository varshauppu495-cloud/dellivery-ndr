Architecture
What it is

A small FastAPI service that turns a failed-delivery (NDR) event from Dellivery's TMS into a short, safe, multilingual chat with the customer, and writes the agreed outcome back to the TMS exactly once. An ops console sits on top.

TMS ──poll / webhook──▶ orchestrator ──▶ agent (state machine) ──▶ customer chat
 ▲                        (ingest, tick)    rules NLU → (Claude fallback, masked)
 │  idempotent write-backs + outbox             vetted templates: en / hinglish / hi / ta
 └──────────────────────────────────────────────┘
                 Postgres (SQLite locally)  ◀──  ops console (/console)
Modules
File	Job
app/tms.py	TMS client: Bearer auth, 28 req/min sliding-window limiter (hard limit 30), 429 + Retry-After, exponential backoff with jitter, pagination, same Idempotency-Key on every retry, never retries 4xx. Response parsing is defensive and was checked against the real sandbox.
app/writeback.py	Writes outcomes. An outbox row is committed before the call, so a crash or lost response can be replayed safely.
app/nlu.py	Rules-based understanding of day, slot, address, pincode, yes/no, STOP, abuse, refusal in English, Hinglish, Hindi and Tamil script.
app/llm.py	Optional Claude fallback, used only when the rules return "unclear". Input is masked, output is validated JSON and is never shown to the customer.
app/i18n.py	Every customer-facing sentence, as vetted templates in 4 languages.
app/agent.py	The conversation state machine: opener per failure reason, collect, read back, confirm, write, close. One reminder, then hand-off to ops.
app/orchestrator.py	Ingests NDR events, runs the follow-up tick, builds console metrics.
app/main.py	HTTP API: eval hooks, customer chat, webhook, console API, health, cron.
static/console.html, static/chat.html	Ops console and customer chat page (plain HTML + JS).
config/brands.json	Per-brand tone, allowed actions, allowed languages.
mock_tms/	Local multi-tenant TMS with fault injection, used by the eval harness.
Data model (app/db.py)
conversations: one per NDR. Holds awb, brand, reason, language, status, outcome, collected slots, masked phone + phone hash, takeover flag, source (poll / webhook / eval), cost counters.
messages: every agent / customer / ops message, in order.
timeline: per-shipment event log (opened, message, slot captured, write ok/failed, opt-out, takeover). This is the audit trail shown in the console.
write_ops: the outbox. Primary key is <conversation id>:<idempotency key>. Status is pending, ok or failed.
optouts: hashed phone numbers that said STOP.
kv: poller cursor.
Key flows

Test hook, step 1 (POST /api/eval/conversations): read the NDR for the AWB from the TMS with the caller's key → create the conversation → choose the opener from the failure reason and the customer's language → return it.

Test hook, step 2 (.../messages): rules NLU on the reply → update slots → when slot, address + pincode, or payment choice is complete, read it back → only on an explicit YES, write to the TMS → return the confirmation after the write finishes.

Write-back and lost responses. Key = dlv- + hash(awb, action, canonical payload). The outbox row is saved first, then the call is made with that key. If the TMS applied the write but the response was lost, the retry carries the same key, so the TMS replies with the original result and nothing is booked twice. Ambiguous or retryable failures park the conversation as write_failed; the follow-up tick resends with the same key. Under a 15% error / 30% lost-response fault run, 300 conversations produced 0 duplicate bookings (docs/eval_report_faults.md).

Dates. Re-attempt dates must be today to +3 days (IST) and not Sunday. A Sunday request is moved to the nearest valid day and the customer is told.

Safety
PII: the LLM never sees names, phones, e-mails or any digit-bearing token. Logs pass through a masking filter. The console shows phones as XXXXXX1234. The console never returns the TMS key.
No promises: customer-facing text comes only from templates, so refunds, discounts and free delivery cannot be promised. A banned-phrase check and tests guard this.
STOP (and its Hindi / Tamil forms) opts the customer out, closes politely, and stops all later messages. Abuse / refusal gets a polite close.
Console is protected by a token. Ops can take over a conversation, which pauses the bot.
Trade-offs
Rules first, LLM second. Rules are fast, free, testable and cannot hallucinate. The LLM only classifies, so an LLM mistake cannot produce a wrong promise. The cost is that unusual phrasing falls to "unclear" and then to ops.
Confirm before write. One extra turn per rescue, in exchange for far fewer wrong write-backs.
No background workers. Vercel has none, so follow-ups run from a daily cron plus a manual "Run follow-ups" button. A real deployment needs a minute-level scheduler.
Known limits
NLU rules were tuned on the sample conversations, so the 300/300 score is not a held-out result.
The Claude fallback is switched off in the deployment and has only been tested with a fake client.
Hindi and Tamil wording has not been reviewed by a native speaker.
The "ops says this write was wrong" counter is not built; today only failed writes and takeovers are counted.