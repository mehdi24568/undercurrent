"""Record API responses for the interface tests.

Start the application on the demo data, run the "Severe global downturn" scenario once, then:

    python scripts/record_ui_fixtures.py http://127.0.0.1:8000

Long lists are cut so that the file stays small. Everything recorded is synthetic demo data.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

OUT = Path(__file__).resolve().parents[1] / "frontend" / "src" / "test" / "fixtures.json"
KEEP = 8


def cut(x, n: int = KEEP):
    if isinstance(x, dict):
        return {k: cut(v, n) for k, v in x.items()}
    if isinstance(x, list):
        return [cut(v, n) for v in x[:n]]
    return round(x, 6) if isinstance(x, float) else x


def main(base: str) -> None:
    c = httpx.Client(base_url=base, timeout=120, trust_env=False)
    users = c.get("/api/auth/demo-users").json()
    c.headers["Authorization"] = "Bearer " + c.post("/api/auth/login", json={"username": "analyst"}).raise_for_status().json()["token"]

    def get(path: str):
        return c.get(path).raise_for_status().json()

    gid = get("/api/meta")["showcase_group_id"]
    out = {"/api/auth/demo-users": users, "/api/meta": get("/api/meta")}
    for path in ("/api/feed", "/api/portfolio/summary", "/api/investigations", "/api/exposure/reconciliation", "/api/models", "/api/definitions", "/api/scenarios",
                 "/api/scenarios/severe_global/latest", "/api/network/structure", "/api/cross-market", f"/api/groups/{gid}/identity"):
        out[path] = cut(get(path))
    out["/api/scenarios/severe_global/latest"]["stress"]["assumptions"] = get("/api/scenarios/severe_global/latest")["stress"]["assumptions"]
    ledger = get("/api/ledger?sort=ead&descending=true&limit=8")
    out["/api/ledger"] = ledger
    out["/api/ledger/line"] = get(f"/api/ledger/{ledger['rows'][0]['line_id']}")
    out["/api/search"] = cut(get("/api/search?q=varrow"))
    book = get("/api/network/book")  # the showcase company and everything directly linked to it
    me = f"G{gid}"
    ids = {me} | {e["source"] for e in book["edges"] if e["target"] == me} | {e["target"] for e in book["edges"] if e["source"] == me}
    out["/api/network/book"] = dict(cut(book, 3), nodes=[n for n in book["nodes"] if n["id"] in ids], edges=[e for e in book["edges"] if e["source"] in ids and e["target"] in ids])
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"{OUT} ({OUT.stat().st_size / 1024:.0f} KB, {len(out)} responses)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000")
