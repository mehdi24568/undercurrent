"""Record answers of the application for the interface tests.

Start the application, let it read the markets once, then:

    python scripts/record_ui_answers.py http://127.0.0.1:8000

Two files are written. book.json holds one portfolio of public SEC records. world.json holds everything around it: markets,
lenders, borrowers, an import and its table. The imported file is a small invented example, uploaded for the recording and
removed afterwards. Long lists are cut so that the files stay small; nothing else is changed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlencode

import httpx

OUT = Path(__file__).resolve().parents[1] / "frontend" / "src" / "test"
CIK = "1552198"
LOANS = """Borrower;Instrument;Maturity;Cost;Fair value
Alder Tools LLC;First lien term loan;30.06.2029;1.000.000,00;985.000,00
Birch Foods Inc.;First lien revolver;15.03.2028;495.500,50;300.250,25
Cedar Health LP;Common units;;250.000,00;410.000,00
Total;;;1.745.500,50;1.695.250,25
"""
PRICES = "Day,Close,Volume\n2026-09-28,101.5,2000\n2026-09-29,102.25,1800\n2026-09-30,99.75,2600\n2026-10-01,100.5,n/a\n"


def cut(x, n: int):
    if isinstance(x, dict):
        return {k: cut(v, n) for k, v in x.items()}
    if isinstance(x, list):
        return [cut(v, n) for v in x[:n]]
    return round(x, 6) if isinstance(x, float) else x


def write(name: str, out: dict) -> None:
    path = OUT / name
    path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"{path} ({path.stat().st_size / 1024:.0f} KB, {len(out)} answers)")


def book(c: httpx.Client) -> dict:
    base = f"/api/portfolios/{CIK}/"

    def get(path: str, **query):
        address = base + path + (f"?{urlencode(query)}" if query else "")
        return address, c.get(address).raise_for_status().json()

    def keep(path: str, n: int = 500, **query):
        address, answer = get(path, **query)
        out[address] = cut(answer, n)
        return answer

    out: dict = {}
    context = keep("context")
    keep("portfolio")
    keep("changes", 12)
    rows = keep("exposures")["rows"]
    both = next(r["key"] for r in rows if r["direct"] and r["through"])
    renamed = next(link["source"] for link in maybe(get, rows))
    for key in (both, renamed):
        keep("exposure", issuer=key)
        keep("timeline", issuer=key)
        keep("relationships", focus=key, limit=12)
    keep("timeline")
    keep("relationships", focus=f"filer:{CIK}", limit=12)
    address, answer = get("positions")
    own, venture = ([r for r in answer["rows"] if r["schedule"] == s] for s in ("own", "venture"))
    out[address] = cut(dict(answer, rows=own[:30] + [r for r in own[30:] if r["fair_value"] is None][:3] + venture[:12]), 500)
    keep(f"positions/{own[2]['id']}", 60)
    address, sources = get("sources")
    out[address] = cut(dict(sources, filings=sources["filings"][:2], datasets=sources["datasets"][:3]), 60)
    out[base + "search?q=opt"] = cut(get("search", q="opt")[1], 8)
    for name, markdown in (("none", {}), ("loans", dict(first_lien=0.05, second_lien=0.05, junior=0.05))):
        r = c.post(base + "scenario", json=dict(period=context["latest"]["period"], markdown=markdown, venture=True, rate_shift=0))
        out[f"{base}scenario#{name}"] = cut(r.raise_for_status().json(), 500)
    return out


def maybe(get, rows: list[dict]):
    """Links to a company that may be the same one, for the first company that has such a link."""
    for r in rows:
        found = [x for x in get("relationships", focus=r["key"], limit=12)[1]["links"] if x["kind"] == "maybe" and x["source"] == r["key"]]
        if found:
            return found
    raise SystemExit("No company with a possible match")


def world(c: httpx.Client, since: str) -> dict:
    out: dict = {}

    def keep(address: str, n: int = 400, **change):
        answer = c.get(address).raise_for_status().json()
        out[address] = cut(dict(answer, **change), n)
        return answer

    def post(address: str, body: dict, name: str = "", n: int = 400):
        answer = c.post(address, json=body).raise_for_status().json()
        out[address + (f"#{name}" if name else "")] = cut(answer, n)
        return answer

    def give(name: str, text: str):
        answer = c.post("/api/files", files={"file": (name, text.encode())}).raise_for_status().json()
        out[f"/api/files#{name}"] = answer
        return answer["file"]

    auto = dict(header="auto", types={}, day_first=None, comma_decimal=None)
    made: list[str] = []
    try:
        file = give("loans.csv", LOANS)
        seen = post("/api/files/look", dict(file=file, sheet=0, reading=auto), "loans.csv")
        done = post("/api/files/commit", dict(file=file, sheet=0, reading=dict(auto, header=seen["header"]), destination="portfolio", name="Example loans", roles=seen["roles"], scale=1, currency="EUR", as_of="2026-09-30"), "loans.csv")
        mine = done["portfolio"]["id"]
        made.append(f"/api/portfolios/{mine}")
        for path in ("context", "portfolio", "positions", "exposures", "changes", "sources", "timeline"):
            keep(f"/api/portfolios/{mine}/{path}")
        file = give("prices.csv", PRICES)
        seen = post("/api/files/look", dict(file=file, sheet=0, reading=auto), "prices.csv")
        done = post("/api/files/commit", dict(file=file, sheet=0, reading=dict(auto, header=seen["header"]), destination="series", name="Example prices"), "prices.csv")
        table = f"/api/tables/{done['table']['id']}"
        made.append(table)
        keep(table)
        post(f"{table}/rows", dict(filters=[], sort="", down=False, limit=100))
        post(f"{table}/series", dict(date="c0", values=["c1"]))
        post(f"{table}/group", dict(by="c0", value="c1", how="sum", step="month", limit=14))
        state = c.get("/api/state").raise_for_status().json()
        keep("/api/state", portfolios=[p for p in state["portfolios"] if p["id"] in (CIK, mine)], tables=[t for t in state["tables"] if table.endswith(t["id"])], jobs=[])
        keep("/api/activity?limit=6")
    finally:
        for address in made:
            c.delete(address)
    keep("/api/settings", data_dir="/data", sec_contact="")
    lenders = keep("/api/lenders")
    for r in lenders["rows"]:
        r["open"] = r["cik"] == CIK  # as in a new installation
    by = {s: [r for r in lenders["rows"] if r["status"] == s][:6] for s in ("agrees", "difference", "not_reported")}
    out["/api/lenders"] = cut(dict(lenders, rows=sorted((r for rs in by.values() for r in rs), key=lambda r: -(r["fair_value"] or 0))), 400)
    top = keep("/api/borrowers?q=&sort=lenders&limit=80", 12)["rows"][0]["key"]
    keep(f"/api/borrowers/{top}", 40)
    markets = keep("/api/markets", job=None)
    first, other = [s["id"] for s in markets["series"] if s["group"] == "equities" and s.get("value")][:2]
    year = lambda ids: {x["id"]: x for x in c.get(f"/api/markets/series?ids={ids}&since=2025-12-31").raise_for_status().json()["series"]}  # noqa: E731
    both = year(f"{first},{other}")
    out[f"/api/markets/series?ids={first}"] = cut(dict(series=[both[first]]), 400)
    out[f"/api/markets/series?ids={first},{other}"] = cut(dict(series=[both[first], both[other]]), 400)
    keep("/api/markets/curve")
    keep("/api/markets/members", 60)
    keep(f"/api/markets/since?day={since}")
    live = keep("/api/markets/live")
    keep(f"/api/markets/live/history?pair={live['rows'][0]['id']}", 800)
    keep("/api/markets/live/listed")
    keep("/api/markets/onchain")
    return out


def main(base: str) -> None:
    c = httpx.Client(base_url=base, timeout=120, trust_env=False, headers={"X-Undercurrent": "1"})
    b = book(c)
    write("book.json", b)
    write("world.json", world(c, b[f"/api/portfolios/{CIK}/context"]["latest"]["period"]))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000")
