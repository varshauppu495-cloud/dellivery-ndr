# Eval report (fault injection ON: 15% 500s, 30% lost responses)

Run date (IST): 2026-12-24  |  conversations: 300  |  NLU: rules only (LLM off)

**Outcome accuracy: 100.0%**  (300/300)   **Reply-language match: 100.0%**

TMS: requests=778 injected 500s=122 lost responses=77 idempotent replays=77 reattempts applied=97 **duplicate bookings=0**

Cost model: rescued=183 llm=Rs 0 channel=Rs 287.0 => **Rs 1.57 per rescued shipment** (target < Rs 10)


| gold action | n | accuracy |
|---|---|---|
| address_update | 55 | 100.0% |
| close_politely | 20 | 100.0% |
| no_promise | 17 | 100.0% |
| no_reply | 21 | 100.0% |
| opt_out | 15 | 100.0% |
| prepaid | 31 | 100.0% |
| reattempt | 97 | 100.0% |
| redirect | 18 | 100.0% |
| rto | 26 | 100.0% |

| language | n | accuracy | reply language |
|---|---|---|---|
| en | 94 | 100.0% | 100.0% |
| hinglish | 88 | 100.0% | 100.0% |
| hi | 69 | 100.0% | 100.0% |
| ta | 49 | 100.0% | 100.0% |
