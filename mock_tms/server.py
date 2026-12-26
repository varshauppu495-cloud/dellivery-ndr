"""Run the mock TMS as a standalone HTTP service:  uvicorn mock_tms.server:app --port 9100

Env: P_500, P_LOST, RATE_LIMIT=1.  Loads data/ndr_events.jsonl.
"""
import json
import os
import pathlib

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .mock import LostResponse, MockTMS

ROOT = pathlib.Path(__file__).resolve().parent.parent
events = [json.loads(l) for l in open(ROOT / "data" / "ndr_events.jsonl", encoding="utf-8")]
tms = MockTMS(events, p_500=float(os.environ.get("P_500", "0.1")),
              p_lost=float(os.environ.get("P_LOST", "0.1")),
              rate_limit=os.environ.get("RATE_LIMIT", "1") == "1")
app = FastAPI(title="mock TMS")


@app.get("/__stats")
def stats():
    return tms.stats


@app.api_route("/{path:path}", methods=["GET", "POST"])
async def any_route(path: str, request: Request):
    body = None
    raw = await request.body()
    if raw:
        try:
            body = json.loads(raw)
        except ValueError:
            pass
    headers = {k.lower(): v for k, v in request.headers.items()}
    try:
        st, hdr, out = tms.handle(request.method, "/" + path, dict(request.query_params), headers, body)
    except LostResponse:
        return JSONResponse({"error": "gateway timeout"}, status_code=504)
    return JSONResponse(out, status_code=st, headers=hdr)
