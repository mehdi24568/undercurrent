"""Walk one investigation through a running Undercurrent server, from the first search to the exported report.

    python -m undercurrent serve                       # in one terminal
    python scripts/demo_workflow.py                    # in another
    python scripts/demo_workflow.py --out reports      # also save the two exported reports

It uses the public API and the demo personas, exactly as the screens do, and prints what each step returned. No figure is
stored in this file. It writes to the workflow tables of that server, so run it on a demonstration data set; *Settings →
Reset demo workflow* clears the result. ``--leave-open`` stops before the investigation itself is reviewed.
"""

from __future__ import annotations

import argparse
import json
import sys
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode, urlsplit


class Refused(Exception):
    """The server answered with an error status."""


class Api:
    def __init__(self, base: str, user: str):
        self.base, self.token = base, None
        self.token = self("POST", "/api/auth/login", {"username": user})["token"]

    def __call__(self, method: str, path: str, body: dict | None = None, **params):
        headers = {"Content-Type": "application/json"} | ({"Authorization": f"Bearer {self.token}"} if self.token else {})
        # The client closes the connection, after reading. Asking the server to close it can cut long replies short on some Windows machines.
        conn = HTTPConnection(urlsplit(self.base).netloc, timeout=300)
        try:
            conn.request(method, path + ("?" + urlencode(params) if params else ""), None if body is None else json.dumps(body), headers)
            r = conn.getresponse()
            raw = r.read().decode("utf-8")
        finally:
            conn.close()
        if r.status >= 400:
            raise Refused(r.status, f"{method} {path}: HTTP {r.status}, {raw[:300]}")
        return json.loads(raw) if "json" in (r.getheader("Content-Type") or "") else raw

    def refused(self, method: str, path: str, body: dict) -> int:
        try:
            self(method, path, body)
        except Refused as e:
            return e.args[0]
        raise SystemExit(f"{method} {path} should have been refused")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--company", default="Varrow Motion Systems")
    ap.add_argument("--scenario", default="severe_global")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--leave-open", action="store_true")
    args = ap.parse_args()
    if urlsplit(args.url).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("This script writes demonstration records and only talks to a server on this computer.")
    sys.stdout.reconfigure(encoding="utf-8")
    analyst, officer = Api(args.url, "analyst"), Api(args.url, "officer")

    def step(n: int, text: str) -> None:
        print(f"{n:>2}. {text}")

    book = analyst("GET", "/api/exposure/reconciliation")
    step(1, f"Open the application: book total {book['book_total_ead']:,.1f}m, of which {book['unallocated_ead']:,.1f}m on names not linked yet")
    hit = next((r for r in analyst("GET", "/api/entities", q=args.company, limit=20)["results"] if r.get("group_id")), None)
    if not hit:
        raise SystemExit(f"No company called {args.company!r} in this data set.")
    gid = hit["group_id"]
    step(2, f"Search: {hit['name']} belongs to company group {gid}")
    ident = analyst("GET", f"/api/groups/{gid}/identity")
    step(3, f"Identity and hierarchy: {len(ident['entities'])} legal entities")

    row = max((r for r in analyst("GET", "/api/data/resolution", status="pending", limit=500)["rows"] if r["candidates"]), key=lambda r: r["ead"])
    best = row["candidates"][0]
    analyst("POST", f"/api/data/resolution/{row['id']}", {"action": "confirm", "entity_ref": best["ref"], "note": "Demo walk-through: candidate accepted after comparing name, country and address."})
    now = analyst("GET", "/api/exposure/reconciliation")
    step(4, f"Ambiguous name: “{row['raw_name']}” (confidence {row['confidence']:.0%}) confirmed as {best['name']}; {book['unallocated_ead'] - now['unallocated_ead']:,.1f}m is now allocated, total unchanged at {now['book_total_ead']:,.1f}m")

    trace = analyst("GET", f"/api/groups/{gid}/exposure-trace")
    step(5, f"Direct exposure: {trace['direct_ead']:,.1f}m")
    step(6, f"Look-through exposure: {trace['lt_ead']:,.1f}m, so {trace['total_ead']:,.1f}m in total")
    counted = [x for x in trace["lines"] if x["counted"]]
    step(7, f"Reconciliation: {len(counted)} source records add up to the total, difference {abs(trace['bridge']['difference']):.6f}m")
    rel = analyst("GET", "/api/relationships", group_id=gid, limit=200)["relationships"]
    step(8, f"Connections: {len(rel)}, each with a source record")
    item = next(i for i in analyst("GET", "/api/feed")["items"] if i["group_id"] == gid)
    step(9, f"Alerts: {len(item['signals'])}; most severe: {item['signals'][0]['title']}")
    step(10, f"Evidence: {sum(len(s['evidence']) for s in item['signals'])} source records behind them")

    run = analyst("POST", f"/api/scenarios/{args.scenario}/run")
    s = run["stress"]["summary"]
    step(11, f"Scenario “{args.scenario}”: PD × EAD × LGD {s['el_base']:,.1f}m → {s['el_stressed']:,.1f}m, before fund equity absorbs losses")
    again = analyst("POST", f"/api/scenario-runs/{run['run_id']}/reproduce")
    step(12, f"Assumptions listed: {len(run['stress']['assumptions'])}; a second run gives the same result: {again['identical']}")

    inv = analyst("POST", "/api/investigations", {"subject_type": "group", "subject_id": str(gid), "purpose": "monitoring"})
    iid = inv["id"]
    for t in ("Ask the borrower for the agreements behind the financing that its debt schedule does not list", "Ask for the current collateral valuation"):
        analyst("POST", f"/api/investigations/{iid}/tasks", {"title": t})
    analyst("PATCH", f"/api/investigations/{iid}", {
        "risk_rating": "elevated", "risk_rationale": "Records from funds and registries do not match the borrower's own debt schedule.",
        "summary": f"Review of {args.company} after the latest alerts. Exposure, alerts and connections were checked against their source records.",
        "conclusion": "The difference between the outside records and the borrower's debt schedule is unresolved. It may be a permitted structure or a gap in reporting; the borrower has to answer.",
        "recommendations": "Obtain the missing agreements and valuation, then review again."})
    step(13, f"Investigation {iid} opened with {sum(f['kind'] == 'finding' for f in inv['findings'])} findings from the alerts")
    cid = analyst("POST", f"/api/investigations/{iid}/escalate")["case_id"]
    analyst("POST", f"/api/cases/{cid}/draft", {"mode": "deterministic"})
    v = analyst("GET", f"/api/cases/{cid}")["memo"]["verification"]
    step(14, f"Case {cid}: memo drafted from the evidence")
    step(15, f"Verification: {v['numbers_supported']} of {v['numbers']} figures match the evidence they cite; blocking problems: {v['blocking']}")
    analyst("POST", f"/api/cases/{cid}/submit", {})
    code = analyst.refused("POST", f"/api/cases/{cid}/decision", {"decision": "approve"})
    step(16, f"Submitted for review; the author's own approval was refused (HTTP {code})")
    officer("POST", f"/api/cases/{cid}/decision", {"decision": "approve", "comment": "Agreed. Follow up on the missing agreements."})
    analyst("POST", f"/api/investigations/{iid}/submit")
    if not args.leave_open:
        officer("POST", f"/api/investigations/{iid}/review", {"decision": "approve", "comment": "Complete."})
    step(17, "Approved by a second person" + ("; the investigation is waiting for its own review" if args.leave_open else ", as is the investigation"))
    audit = officer("GET", "/api/audit", limit=200)
    if not audit['chain']['ok']:
        raise SystemExit(f"The audit chain is broken at entry {audit['chain']['broken_at']}")
    step(18, f"Audit log: {len(audit['entries'])} entries, chain intact")
    reports = {f"case-{cid}.html": analyst("GET", f"/api/cases/{cid}/export", fmt="html"), f"investigation-{iid}.html": analyst("GET", f"/api/investigations/{iid}/report", fmt="html")}
    step(19, "Reports exported: " + ", ".join(f"{k} ({len(t):,} characters)" for k, t in reports.items()))
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        for k, t in reports.items():
            (args.out / k).write_text(t, encoding="utf-8")
        print(f"    saved in {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
