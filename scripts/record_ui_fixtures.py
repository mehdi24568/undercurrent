"""Record API responses for the interface tests.

Start the application on the demo data (setup stores a run of the "Severe global downturn" scenario), then:

    python scripts/record_ui_fixtures.py http://127.0.0.1:8000          both files
    python scripts/record_ui_fixtures.py http://127.0.0.1:8000 --real   only the real-data workspace

Two files are written and never mixed: fixtures.json holds the synthetic sandbox, real.json holds answers of the real-data
workspace, which are public SEC records. Long lists are cut so that the files stay small.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlencode

import httpx

OUT = Path(__file__).resolve().parents[1] / "frontend" / "src" / "test" / "fixtures.json"
REAL = OUT.with_name("real.json")
KEEP = 8


def cut(x, n: int = KEEP):
    if isinstance(x, dict):
        return {k: cut(v, n) for k, v in x.items()}
    if isinstance(x, list):
        return [cut(v, n) for v in x[:n]]
    return round(x, 6) if isinstance(x, float) else x


def write(path: Path, out: dict) -> None:
    path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"{path} ({path.stat().st_size / 1024:.0f} KB, {len(out)} responses)")


def real(c: httpx.Client) -> None:
    """The real workspace opens without signing in, so it is recorded that way. Amounts and names stay as filed."""
    def get(path: str, **query):
        address = f"/api/real/{path}" + (f"?{urlencode(query)}" if query else "")
        r = c.get(address)
        r.raise_for_status()
        return address, r.json()

    def keep(path: str, n: int = 500, **query):
        address, answer = get(path, **query)
        out[address] = cut(answer, n)
        return answer

    out: dict = {}
    context = keep("context")
    keep("portfolio")
    keep("changes", 12)
    keep("library")
    both = next(r["key"] for r in keep("exposures")["rows"] if r["direct"] and r["through"])
    renamed = next(link["source"] for link in _maybe(get, out["/api/real/exposures"]["rows"]))
    for key in (both, renamed):
        keep("exposure", issuer=key)
        keep("timeline", issuer=key)
        keep("relationships", focus=key, limit=12)
    keep("timeline")
    keep("relationships", focus=f"filer:{context['filer']['cik']}", limit=12)
    address, book = get("positions")
    own, venture = ([r for r in book["rows"] if r["schedule"] == s] for s in ("own", "venture"))
    out[address] = cut(dict(book, rows=own[:30] + [r for r in own[30:] if r["fair_value"] is None][:3] + venture[:12]), 500)
    keep(f"positions/{own[2]['id']}", 60)
    address, sources = get("sources")
    out[address] = cut(dict(sources, filings=sources["filings"][:2], datasets=sources["datasets"][:3]), 60)
    out["/api/real/search?q=opt"] = cut(get("search", q="opt")[1])
    for name, markdown in (("none", {}), ("loans", dict(first_lien=0.05, second_lien=0.05, junior=0.05))):
        r = c.post("/api/real/scenario", json=dict(period=context["latest"]["period"], markdown=markdown, venture=True, rate_shift=0))
        out[f"/api/real/scenario#{name}"] = cut(r.raise_for_status().json(), 500)
    write(REAL, out)


def _maybe(get, rows: list[dict]):
    """Links to a company that may be the same one, for the first company that has such a link."""
    for r in rows:
        found = [x for x in get("relationships", focus=r["key"], limit=12)[1]["links"] if x["kind"] == "maybe" and x["source"] == r["key"]]
        if found:
            return found
    raise SystemExit("No company with a possible match")


def main(base: str) -> None:
    c = httpx.Client(base_url=base, timeout=120, trust_env=False)
    real(c)
    if "--real" in sys.argv:
        return
    users = c.get("/api/auth/demo-users").json()
    c.headers["Authorization"] = "Bearer " + c.post("/api/auth/login", json={"username": "analyst"}).raise_for_status().json()["token"]

    def get(path: str):
        return c.get(path).raise_for_status().json()

    gid = get("/api/meta")["showcase_group_id"]
    out = {"/api/auth/demo-users": users, "/api/meta": get("/api/meta")}
    for path in ("/api/feed", "/api/portfolio/summary", "/api/investigations", "/api/exposure/reconciliation", "/api/models", "/api/definitions", "/api/scenarios",
                 "/api/scenarios/severe_global/latest", "/api/network/structure", "/api/cross-market", f"/api/groups/{gid}/identity"):
        out[path] = cut(get(path))
    whole, short = get("/api/scenarios/severe_global/latest"), out["/api/scenarios/severe_global/latest"]
    short["stress"]["assumptions"] = whole["stress"]["assumptions"]
    short["distribution"] = cut(whole["distribution"], 500)  # a curve is checked as a whole
    short["contributors"] = cut(whole["contributors"], 500)
    # The four connected views. Addresses with a query are recorded as they are asked for, and totals need every row.
    for path in ("/api/exposure/waterfall", f"/api/exposure/waterfall?group_id={gid}", f"/api/graph?node=G{gid}&limit=5", f"/api/graph/detail?node=G{gid}", f"/api/groups/{gid}/timeline?quarters=12",
                 f"/api/groups/{gid}/context", f"/api/groups/{gid}/analysis", "/api/investigations/suggestions"):
        out[path] = cut(get(path), 500)
    other = next(link["node"]["id"] for b in out[f"/api/graph?node=G{gid}&limit=5"]["branches"] if b["key"] == "suppliers" for link in b["links"])
    out[f"/api/graph?node={other}&limit=5"] = cut(get(f"/api/graph?node={other}&limit=5"), 500)
    ledger = get("/api/ledger?sort=ead&descending=true&limit=8")
    out["/api/ledger"] = ledger
    out["/api/ledger/line"] = get(f"/api/ledger/{ledger['rows'][0]['line_id']}")
    out["/api/search"] = cut(get("/api/search?q=varrow"))
    book = get("/api/network/book")  # the showcase company and everything directly linked to it
    me = f"G{gid}"
    ids = {me} | {e["source"] for e in book["edges"] if e["target"] == me} | {e["target"] for e in book["edges"] if e["source"] == me}
    out["/api/network/book"] = dict(cut(book, 3), nodes=[n for n in book["nodes"] if n["id"] in ids], edges=[e for e in book["edges"] if e["source"] in ids and e["target"] in ids])
    write(OUT, out)


if __name__ == "__main__":
    main(next((a for a in sys.argv[1:] if a.startswith("http")), "http://127.0.0.1:8000"))
