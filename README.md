Dellivery NDR Rescue

An AI agent that reaches customers on a WhatsApp-style chat within minutes of a failed COD delivery, in their own language, fixes the problem (new slot, corrected address, switch to prepaid, or a confirmed return) and writes the outcome back to the TMS, with an ops console on top.

TMS NDR feed ──poll/webhook──▶ orchestrator ──▶ conversation agent ──▶ web chat (channel adapter)
 (30 rpm, flaky)                 (app/orchestrator)   (app/agent: state machine)        /chat/{id}
        ▲                                                │   rules NLU ─▶ Claude fallback (masked PII)
        │  idempotent writes + outbox (app/writeback)    │   vetted templates in en / hinglish / hi / ta
        └────────────────────────────────────────────────┘
                                   ops console  /console  (list, filters, chat, timeline, takeover, metrics)
Live demo
Live app: https://dellivery-ndr-beta.vercel.app (health: /health, API docs: /docs)
Ops console: https://dellivery-ndr-beta.vercel.app/console (login: add ?token=<CONSOLE_TOKEN>; the token is given in the submission notes)
Customer chat for any conversation: open it in the console, then "Open customer chat".
Design and data model: ARCHITECTURE.md. Discovery note: docs/discovery.md.
Run locally

Windows (PowerShell): create a venv with python -m venv .venv; .venv\Scripts\Activate.ps1, and set env vars with $env:EVAL_HOOKS="1" instead of the VAR=value cmd form below. See docs/beginner_guide.md.

bash
pip install -r requirements-dev.txt
python -m pytest -q                      # 403 tests
python -m eval.run_eval                  # 300 sample conversations vs the mock TMS  -> docs/eval_report.md
python -m eval.run_eval --faults         # + 15% 500s and 30% lost responses         -> docs/eval_report_faults.md
cp .env.example .env                     # set TMS_API_KEY, optional ANTHROPIC_API_KEY
EVAL_HOOKS=1 TMS_API_KEY=... uvicorn app.main:app --port 8000
# open http://localhost:8000/console , press "Poll TMS", open a conversation -> "Open customer chat"
python scripts/smoke_sandbox.py          # prints the REAL sandbox response shapes (run once, see Limitations)

Offline demo without the real TMS: uvicorn mock_tms.server:app --port 9100 and TMS_BASE_URL=http://localhost:9100 TMS_API_KEY=x.

Deploy (Vercel)
Create a hosted Postgres (Vercel Postgres / Neon) and copy its URL.
vercel from the repo root. Project env vars: DATABASE_URL, TMS_API_KEY, EVAL_HOOKS=1, CONSOLE_TOKEN, optionally ANTHROPIC_API_KEY, PUBLIC_BASE_URL, OPS_CONTACT (see .env.example).
vercel.json sets a 60 s function budget and a daily cron on /api/cron/tick. Hobby crons are daily only, so the console also has Poll TMS and Run follow-ups buttons (reminders, hand-offs, retry of failed writes). SQLite is used when DATABASE_URL is unset. On Vercel that is ephemeral, so always set Postgres there.
Test hooks (enabled by EVAL_HOOKS=1)
POST /api/eval/conversations {"awb","tms_api_key"} reads the NDR from the TMS with that key, starts the conversation, returns {"conversation_id","messages":[{"text"}]}.
POST /api/eval/conversations/{id}/messages {"text"} returns the agent's replies after any TMS write-back has finished.
Extra: POST /api/eval/conversations/{id}/tick simulates "customer never replied" (1st call: reminder, 2nd: hand-off). An empty text message does the same.
Requirements map
	Where
M1 discovery	docs/discovery.md
M2 TMS client: retries/backoff, 28 rpm limiter + 429 Retry-After, pagination, idempotent writes	app/tms.py, app/writeback.py, tests/test_tms_client.py
M3 agent: per-reason openers, 4 languages, structured outcomes, pincode check, confirm-back, one reminder, polite close	app/agent.py, app/nlu.py, app/i18n.py
M4 write-back + per-shipment timeline	app/writeback.py, timeline table, console "Timeline" tab, GET /api/console/shipments/{awb}/timeline?remote=true
M5 console: live list, filters, conversation view, takeover, metrics	static/console.html, app/orchestrator.py
M6 safety: PII masking, no promises, STOP	app/pii.py, app/llm.py, templates only, tests/
G1 eval harness + Rs per rescued	eval/run_eval.py, docs/eval_report*.md
G2 per-brand config (tone, allowed actions, languages)	config/brands.json, app/brands.py
Bonus: pincode serviceability, Hindi and Tamil script replies	_start_address, app/i18n.py
Design decisions
The LLM understands, templates speak. Claude is only a fallback classifier (rules run first); every sentence to the customer is a pre-written, tested template. A refund, discount or free-delivery promise is therefore impossible, and tests fail if any template contains such wording.
Confirm, then write. No TMS write happens until the customer says yes to a read-back of the exact slot / address / action.
Idempotency end to end. Key = hash(awb, action, payload), sent as Idempotency-Key on every attempt of a write; an outbox row is committed before sending; a lost response is retried with the same key. A write the TMS rejects with 4xx is never retried; one that fails after retries parks the conversation as write_failed, tells the customer ops will confirm, and is retried by the follow-up job.
Re-attempt rules enforced before asking: today to +3 days (IST), no Sundays (auto-moved to the nearest valid day and said so), slot already passed today is refused.
STOP is durable: the opt-out is stored (hashed phone) before the TMS call, applies across brands for real traffic, blocks ops messages too, and the poller skips opted-out numbers.
PII: phones never enter prompts, logs or the console in clear; the LLM gets text with names/phones/every digit token removed and never sees messages that contain an address.
Limitations (honest)
The real sandbox was not reachable while building. Everything was tested against mock_tms/ (built from the docs page: auth, 30 rpm, 429, random 500s, lost responses, idempotency replay, date and pincode rules). The docs give no response bodies, so the client parses defensively; run scripts/smoke_sandbox.py and adjust app/tms.py if a shape differs.
The Claude fallback is covered by unit tests with a fake client, but was never run against the live API here.
100% on the 300 samples is not a held-out score: the rules were tuned on them (the samples are very templated). Unseen wording is covered by the LLM fallback and by probes in tests/, not by a measured number.
Opt-out for the eval hooks is scoped to the conversation (so repeated test runs on the same awb still work).
Tamil/Hindi templates were written without a native-speaker review: have ops review them before real customers.
The rate limiter is in-memory per serverless instance; the 429 handler covers the multi-instance case.