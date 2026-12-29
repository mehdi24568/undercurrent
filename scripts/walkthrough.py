"""Walk through a running copy from end to end and recheck its arithmetic from the positions it lists.

    python -m undercurrent serve                       # in one terminal
    python scripts/walkthrough.py                      # in another

It uses the same addresses as the screens and stops with an error at the first step that does not hold. No figure is stored in
this file. One small table is imported on the way and removed again; nothing else is changed.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

import httpx

CIK = "1552198"
LOANS = "Kreditnehmer;Marktwert;Fälligkeit\nAhorn GmbH;1.250.000,50;30.06.2029\nBirke AG;300.250,25;15.03.2028\nSumme;1.550.250,75;\n"


def usd(v: float) -> str:
    return f"${v / 1e6:,.1f}m"


class Walk:
    def __init__(self, base: str) -> None:
        self.c, self.step = httpx.Client(base_url=base, timeout=120, trust_env=False), 0

    def get(self, path: str, **params):
        r = self.c.get(path, params=params)
        if r.status_code != 200:
            raise SystemExit(f"{path} answered {r.status_code}: {r.text[:300]}")
        return r.json()

    def post(self, path: str, body=None, **kw):
        r = self.c.post(path, json=body, headers={"X-Undercurrent": "1"}, **kw)
        if not r.is_success:
            raise SystemExit(f"{path} answered {r.status_code}: {r.text[:300]}")
        return r.json()

    def say(self, title: str, text: str, holds: bool = True) -> None:
        self.step += 1
        print(f"{self.step:>2}. {title:<22} {text}{'' if holds else '   <-- DOES NOT HOLD'}")
        if not holds:
            raise SystemExit(1)


def portfolio(w: Walk) -> None:
    base = f"/api/portfolios/{CIK}"
    c = w.get(f"{base}/context")
    latest = c["latest"]
    p = w.get(f"{base}/portfolio")
    invested, net = p["figures"]["investments"]["value"], p["figures"]["net_assets"]["value"]
    w.say("Overview", f"{usd(invested)} of investments at {latest['period']}, public since {latest['available']}; {p['reconciled']['agree']} of {p['reconciled']['of']} totals agree with the filing", p["reconciled"]["ok"])

    rows = w.get(f"{base}/positions")["rows"]
    own, inside = [r for r in rows if r["schedule"] == "own"], [r for r in rows if r["schedule"] != "own"]
    w.say("Positions", f"{len(own)} own positions add up to {usd(sum(r['fair_value'] or 0 for r in own))}; {len(inside)} loans of the joint venture are listed apart", sum(r["fair_value"] or 0 for r in own) == invested)

    e = w.get(f"{base}/exposures")
    spread = sum(r["total"] for r in e["rows"]) + sum(r["fair_value"] or 0 for r in own if r["kind"] == "venture") - e["through"]
    w.say("Exposure", f"{len(e['rows'])} companies, {usd(e['direct'])} direct and {usd(e['through'])} through the venture, each counted once", abs(spread - invested) < 2)

    both = max((r for r in e["rows"] if r["direct"] and r["through"]), key=lambda r: r["total"])
    one = w.get(f"{base}/exposure", issuer=both["key"])
    w.say("One company", f"{one['name']}: {' + '.join(usd(s['value']['value']) for s in one['steps'])} = {usd(one['total']['value'])}", abs(sum(s["value"]["value"] for s in one["steps"]) - one["total"]["value"]) < 1)

    pos = w.get(f"{base}/positions/{one['positions'][0]['id']}")
    src = pos["sources"][0]
    w.say("Evidence", f"lines {', '.join(str(x['line']) for x in src['lines'])} of {src['file']} in data set {src['dataset']}, {len(pos['fields'])} fields read; {pos['filing']['url']}", bool(src["checksum"]) and pos["filing"]["url"].startswith("https://www.sec.gov/"))

    g = w.get(f"{base}/relationships", focus=both["key"], limit=12)
    w.say("Relationships", f"{len(g['links'])} connections of {both['name']}, each with its record", all(x["basis"] and x["evidence"] for x in g["links"]))

    t = w.get(f"{base}/timeline", issuer=both["key"])
    early = [x for x in t["events"] if x["occurred"] and x["available"][:10] < x["occurred"][:10]]
    w.say("Timeline", f"{len(t['events'])} events, public {t['lag']['shortest']} to {t['lag']['longest']} days after the balance date; {len(early)} known before they happened", not early)

    eve = (date.fromisoformat(latest["available"][:10]) - timedelta(days=1)).isoformat()
    then = w.get(f"{base}/context", known=eve)["periods"][0]["period"]
    status = w.c.get(f"{base}/portfolio", params=dict(known=eve, period=latest["period"])).status_code
    w.say("As known earlier", f"on {eve} the newest public filing was the one for {then}; asking for {latest['period']} answers {status}", then < latest["period"] and status == 404)

    s0 = w.post(f"{base}/scenario", {})
    loans = {k["kind"]: 0.05 for k in s0["kinds"] if k["kind"] in ("first_lien", "second_lien", "junior")}
    s1 = w.post(f"{base}/scenario", {"markdown": loans})
    owned = s1["venture"]["share"]  # the ownership share the filing states, not the share of the money
    by_hand = -0.05 * (sum(r["fair_value"] or 0 for r in own if r["kind"] in loans) + owned * sum(r["fair_value"] or 0 for r in inside if r["kind"] in loans))
    change = s1["result"]["change"]["value"]
    w.say("Scenario, loans -5%", f"{usd(change)}, recomputed from the positions: {usd(by_hand)}; without a markdown {usd(s0['result']['change']['value'])}", s0["result"]["change"]["value"] == 0 and abs(change - by_hand) < 5 and abs(net + change - s1["result"]["net_assets"]["value"]) < 1)


def library(w: Walk) -> None:
    d = w.get("/api/lenders")
    agrees = sum(r["status"] == "agrees" for r in d["rows"])
    w.say("Lenders", f"{len(d['rows'])} lenders with {sum(r['positions'] for r in d['rows']):,} positions; the lines of {agrees} add up to the total they state")
    top = w.get("/api/borrowers", q="", sort="lenders", limit=80)["rows"][0]
    one = w.get(f"/api/borrowers/{top['key']}")
    w.say("One borrower", f"{one['name']} is held by {one['lenders']} lenders, valued at {one['low']:.1%} to {one['high']:.1%} of cost", len({h["cik"] for h in one["held"]}) == one["lenders"])


def imports(w: Walk) -> None:
    kept = w.post("/api/files", files={"file": ("kredite.csv", LOANS.encode())})
    seen = w.post("/api/files/look", dict(file=kept["file"], sheet=0, reading={}))
    done = w.post("/api/files/commit", dict(file=kept["file"], sheet=0, reading={"header": seen["header"]}, destination="portfolio", name="Walkthrough", roles=seen["roles"], scale=1, currency="EUR", as_of="2026-09-30"))
    pid = done["portfolio"]["id"]
    try:
        total = sum(r["fair_value"] for r in w.get(f"/api/portfolios/{pid}/positions")["rows"])
        w.say("Import", f"a German loan list: {done['taken']} loans of EUR {total:,.2f}, {', '.join(str(x['count']) + ' ' + x['what'] for x in done['left'])} left out", total == 1550250.75 and done["checks"][0]["status"] == "agrees")
    finally:
        gone = w.c.delete(f"/api/portfolios/{pid}", headers={"X-Undercurrent": "1"}).status_code
    w.say("Remove it again", f"the portfolio is gone ({gone})", w.c.get(f"/api/portfolios/{pid}/context").status_code == 404)


def markets(w: Walk) -> None:
    m = w.get("/api/markets")
    have = [s for s in m["series"] if s.get("value") is not None]
    if not have:
        return w.say("Markets", "nothing is stored yet; press Read now on the Markets page")
    spy = next(s for s in have if s["id"] == "spy")
    w.say("Markets", f"{len(have)} of {len(m['series'])} series, up to {max(s['at'] for s in have)}; the S&P 500 fund stood at ${spy['value']:,.2f} on {spy['at']}", spy["value"] > 0)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    w = Walk(ap.parse_args().url)
    for part in (portfolio, library, imports, markets):
        part(w)
    r = w.c.delete(f"/api/portfolios/{CIK}")
    w.say("From another website", f"a change without the application's own header answers {r.status_code}", r.status_code == 403)
    print("The walk-through finished; every step held.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
