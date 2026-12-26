"""Smoke-test the REAL TMS sandbox and print the response shapes the docs leave out.

    python scripts/smoke_sandbox.py                       # creates a tenant key and exercises read paths
    python scripts/smoke_sandbox.py --key <API_KEY> --write   # also does one reattempt + prepaid on a test NDR

Run this once before submitting: if a shape differs from what app/tms.py expects, fix the parser there.
"""
import argparse
import json
import pathlib
import sys
from datetime import timedelta

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from app import config  # noqa: E402
from app.tms import TMSClient, TMSError  # noqa: E402


def show(title, obj):
    print(f"\n=== {title}\n{json.dumps(obj, indent=1, ensure_ascii=False, default=str)[:1500]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default="")
    ap.add_argument("--base", default=config.settings.tms_base_url)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    key = a.key
    if not key:
        import time
        for attempt in range(1, 11):  # the sandbox returns random 500s: retry
            try:
                r = httpx.post(a.base + "/v1/sandbox/tenants", json={"name": "fde-smoke"}, timeout=20)
            except httpx.HTTPError as e:
                print(f"attempt {attempt}: network error {type(e).__name__}")
                time.sleep(1.5)
                continue
            if r.status_code >= 500:
                print(f"attempt {attempt}: sandbox returned {r.status_code}, retrying...")
                time.sleep(1.5)
                continue
            show(f"POST /v1/sandbox/tenants -> {r.status_code}", r.json())
            body = r.json()
            key = next((v for k, v in body.items() if "key" in k.lower() and isinstance(v, str)), "")
            if not key and isinstance(body.get("data"), dict):
                key = next((v for k, v in body["data"].items() if "key" in k.lower() and isinstance(v, str)), "")
            break
        if not key:
            sys.exit("Could not get an API key. Re-run, or pass one with --key <API_KEY>.")
        print("\n>>> YOUR API KEY (save it, you need it as TMS_API_KEY):", key)
    c = TMSClient(a.base, key)
    items, nxt = c.list_ndr(per_page=3)
    show(f"GET /v1/ndr page 1 (next_page={nxt!r})", items[:2])
    if not items:
        return
    awb = items[0]["awb"]
    show("GET /v1/ndr?awb=", c.get_ndr_by_awb(awb))
    show("GET /v1/shipments/{awb}", c.get_shipment(awb))
    for pin in ("560038", "41102", "999999"):
        try:
            show(f"GET /v1/pincodes/{pin}", c.check_pincode(pin))
        except TMSError as e:
            show(f"pincode {pin} error", {"status": e.status, "body": e.body})
    if a.write:
        d = (config.now_ist() + timedelta(days=1)).date()
        while d.weekday() == 6:
            d += timedelta(days=1)
        show("POST reattempt", c.reattempt(awb, d.isoformat(), "evening", "smoke test"))
        show("POST reattempt (same key again: must not double-book)", c.reattempt(awb, d.isoformat(), "evening", "smoke test"))
        show("shipment after", c.get_shipment(awb))


if __name__ == "__main__":
    main()
