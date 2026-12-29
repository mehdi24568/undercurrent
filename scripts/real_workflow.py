"""Walk the real-data workspace of a running server from end to end and recheck its arithmetic from the positions it lists.

    python -m undercurrent serve                       # in one terminal
    python scripts/real_workflow.py                    # in another

It uses the same addresses as the screens, reads only, and stops with an error at the first step that does not hold. No
figure is stored in this file. The last step compares the names in the real workspace with those of the synthetic bank.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from http.client import HTTPConnection
from urllib.parse import quote, urlencode, urlsplit


def ask(base: str, method: str, path: str, body: dict | None = None, token: str | None = None, **params) -> tuple[int, object]:
    conn = HTTPConnection(urlsplit(base).netloc, timeout=120)
    try:
        headers = {"Content-Type": "application/json"} | ({"Authorization": f"Bearer {token}"} if token else {})
        conn.request(method, path + ("?" + urlencode(params) if params else ""), None if body is None else json.dumps(body), headers)
        r = conn.getresponse()
        return r.status, json.loads(r.read().decode("utf-8"))
    finally:
        conn.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    base = ap.parse_args().url
    step = 0

    def get(path: str, **params):
        status, answer = ask(base, "GET", path, **params)
        if status != 200:
            raise SystemExit(f"{path} answered {status}: {answer}")
        return answer

    def say(title: str, text: str, holds: bool = True) -> None:
        nonlocal step
        step += 1
        print(f"{step:>2}. {title:<22} {text}{'' if holds else '   <-- DOES NOT HOLD'}")
        if not holds:
            raise SystemExit(1)

    def usd(v: float) -> str:
        return f"${v / 1e6:,.1f}m"

    c = get("/api/real/context")
    filer, latest = c["filer"], c["latest"]
    say("Open the workspace", f"{filer['name']} (CIK {filer['cik']}), {len(c['periods'])} reporting periods, SEC records retrieved {c['retrieved_at']}, origin: {c['origin']}")

    p = get("/api/real/portfolio")
    invested, net = p["figures"]["investments"]["value"], p["figures"]["net_assets"]["value"]
    say("Overview", f"{usd(invested)} of investments at {latest['period']}, public since {latest['available']}; {p['reconciled']['agree']} of {p['reconciled']['of']} totals agree with the filing", p["reconciled"]["ok"])

    rows = get("/api/real/positions")["rows"]
    own = [r for r in rows if r["schedule"] == "own"]
    jv = [r for r in rows if r["schedule"] != "own"]
    listed = sum(r["fair_value"] or 0 for r in own)
    say("Positions", f"{len(own)} own positions add up to {usd(listed)}; {len(jv)} loans of the joint venture are listed apart", listed == invested)

    e = get("/api/real/exposures")
    spread = sum(r["total"] for r in e["rows"]) + sum(r["fair_value"] or 0 for r in own if r["kind"] == "venture") - e["through"]
    say("Exposure", f"{len(e['rows'])} companies, {usd(e['direct'])} direct and {usd(e['through'])} through the venture, each counted once", abs(spread - invested) < 2)

    both = max((r for r in e["rows"] if r["direct"] and r["through"]), key=lambda r: r["total"])
    one = get("/api/real/exposure", issuer=both["key"])
    say("One company", f"{one['name']}: {' + '.join(usd(s['value']['value']) for s in one['steps'])} = {usd(one['total']['value'])}", abs(sum(s["value"]["value"] for s in one["steps"]) - one["total"]["value"]) < 1)

    pos = get(f"/api/real/positions/{one['positions'][0]['id']}")
    src = pos["sources"][0]
    say("Evidence", f"lines {', '.join(str(x['line']) for x in src['lines'])} of {src['file']} in data set {src['dataset']}, checksum {src['checksum']}, {len(pos['fields'])} fields read; filing {pos['filing']['url']}",
        bool(src["checksum"]) and pos["filing"]["url"].startswith("https://www.sec.gov/"))

    ch = get("/api/real/changes")
    say("Changes", f"since {ch['summary']['since']}: {len(ch['summary']['new'])} companies new, {len(ch['summary']['gone'])} no longer listed, {len(ch['summary']['down'])} marked down")

    g = get("/api/real/relationships", focus=both["key"])
    say("Relationships", f"{len(g['links'])} connections of {both['name']}, each with its record", all(x["basis"] and x["evidence"] for x in g["links"]))

    t = get("/api/real/timeline", issuer=both["key"])
    early = [x for x in t["events"] if x["occurred"] and x["available"][:10] < x["occurred"][:10]]
    say("Timeline", f"{len(t['events'])} events, public {t['lag']['shortest']} to {t['lag']['longest']} days after the balance date; {len(early)} known before they happened", not early)

    eve = (date.fromisoformat(latest["available"][:10]) - timedelta(days=1)).isoformat()
    then = get("/api/real/context", known=eve)["periods"][0]["period"]   # `latest` there is what is stored, `periods` what was public
    status, _ = ask(base, "GET", "/api/real/portfolio", known=eve, period=latest["period"])
    say("As known earlier", f"on {eve} the newest public filing was the one for {then}; asking for {latest['period']} answers {status}", then < latest["period"] and status == 404)

    status, s0 = ask(base, "POST", "/api/real/scenario", {})
    say("Scenario, no change", f"net assets stay at {usd(s0['result']['net_assets']['value'])}", status == 200 and s0["result"]["change"]["value"] == 0)
    loans = {k["kind"]: 0.05 for k in s0["kinds"] if k["kind"] in ("first_lien", "second_lien", "junior")}
    _, s1 = ask(base, "POST", "/api/real/scenario", {"markdown": loans})
    owned = s1["venture"]["share"]   # the ownership share the filing states, not the share of the money
    by_hand = -0.05 * (sum(r["fair_value"] or 0 for r in own if r["kind"] in loans) + owned * sum(r["fair_value"] or 0 for r in jv if r["kind"] in loans))
    change = s1["result"]["change"]["value"]
    say("Scenario, loans -5%", f"{usd(change)}, recomputed from the positions: {usd(by_hand)}; net assets {usd(s1['result']['net_assets']['value'])}", abs(change - by_hand) < 5 and abs(net + change - s1["result"]["net_assets"]["value"]) < 1)

    status, _ = ask(base, "POST", "/api/real/refresh")
    say("Refresh from outside", f"a request without the application's header answers {status}", status == 403)

    status, who = ask(base, "POST", "/api/auth/login", {"username": "analyst"})
    if status == 200:
        token = who["token"]
        _, queue = ask(base, "GET", "/api/signals/queue?limit=1000", token=token)
        invented = {x["name"].lower() for x in queue["rows"]}
        real = {r["name"].lower() for r in rows} | {r["name"].lower() for r in e["rows"]}
        say("Separate workspaces", f"{len(real)} real names, {len(invented)} invented ones, {len(real & invented)} in common", bool(invented) and not real & invented)
        status, _ = ask(base, "GET", f"/api/real/exposure?issuer={quote(min(invented))}")
        say("No fallback", f"asking the real workspace for an invented company answers {status}", status == 404)
    print("The walk-through finished; every step held.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
