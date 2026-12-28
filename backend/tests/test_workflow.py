"""One complete investigation through the public API, from the first search to the exported report.

Every step reads what the previous one produced. The figures in the memo are compared with the exposure ledger, not
with stored expectations, so the test also fails when two parts of the product disagree.
"""

from __future__ import annotations

import pytest


def _subject(state, feed: list[dict], taken: set[int]) -> int:
    """The most severe, then largest, performing company with direct and look-through exposure that nobody works on yet, other than the showcase."""
    critical = {i["group_id"] for i in feed if any(x["severity"] == "critical" for x in i["signals"])}
    serious = {i["group_id"] for i in feed if any(x["severity"] in ("critical", "high") for x in i["signals"])}
    e = state.exposures
    e = e[(e["status"] == "performing") & (e["direct_ead"] > 0) & (e["lt_ead"] > 0) & e.index.isin(serious - taken)]
    order = sorted(e.index, key=lambda g: (g not in critical, -e.loc[g, "total_ead"]))
    return next(int(g) for g in order if state.book.group_name(int(g)) != "Varrow Motion Systems")


def test_a_complete_investigation(client_as, state):
    analyst, officer, viewer = client_as("analyst"), client_as("officer"), client_as("viewer")
    taken = {int(i["subject_id"]) for i in analyst.get("/api/investigations").json()["investigations"] if i["subject_type"] == "group"}
    gid = _subject(state, analyst.get("/api/feed").json()["items"], taken)
    name = state.book.group_name(gid)

    # 1-3: open, search, identity and hierarchy
    assert analyst.get("/api/portfolio/summary").status_code == 200
    hit = next(r for r in analyst.get("/api/entities", params={"q": name, "limit": 20}).json()["results"] if r.get("group_id") == gid)
    assert hit["name"]
    ident = analyst.get(f"/api/groups/{gid}/identity").json()
    ids = {e["entity_id"] for e in ident["entities"]}
    assert ids and sum(e["parent_id"] not in ids for e in ident["entities"]) == 1

    # 4: an ambiguous name is decided by a person, moves exactly its own amount, and can be taken back
    queue = analyst.get("/api/data/resolution", params={"status": "pending", "limit": 500}).json()
    row = max((r for r in queue["rows"] if r["candidates"]), key=lambda r: r["ead"])
    assert row["ead"] > 0 and row["confidence"] < 0.9
    top = analyst.get("/api/data/resolution", params={"status": "pending", "limit": 1}).json()
    assert top["rows"][0]["ead"] == max(r["ead"] for r in queue["rows"]) and top["ead_at_stake"] == pytest.approx(queue["ead_at_stake"])  # a short page hides nothing large
    before = analyst.get("/api/exposure/reconciliation").json()
    assert viewer.post(f"/api/data/resolution/{row['id']}", json={"action": "confirm", "entity_ref": row["candidates"][0]["ref"]}).status_code == 403
    r = analyst.post(f"/api/data/resolution/{row['id']}", json={"action": "confirm", "entity_ref": row["candidates"][0]["ref"], "note": "Same registered address and lender group"})
    assert r.status_code == 200, r.text
    after = analyst.get("/api/exposure/reconciliation").json()
    assert after["unallocated_ead"] == pytest.approx(before["unallocated_ead"] - row["ead"], abs=1e-6)
    assert after["book_total_ead"] == pytest.approx(before["book_total_ead"], abs=1e-6)  # linking a record never changes the total
    assert analyst.post(f"/api/data/resolution/{row['id']}/undo", json={"note": "End of the acceptance test"}).status_code == 200
    assert analyst.get("/api/exposure/reconciliation").json()["unallocated_ead"] == pytest.approx(before["unallocated_ead"], abs=1e-6)

    # 5-7: direct and indirect exposure, traced to records and reconciled to source
    trace = analyst.get(f"/api/groups/{gid}/exposure-trace").json()
    counted = [x for x in trace["lines"] if x["counted"]]
    assert trace["direct_ead"] > 0 and trace["lt_ead"] > 0
    assert sum(x["ead"] for x in counted) == pytest.approx(trace["total_ead"], abs=1e-6)
    assert abs(trace["bridge"]["difference"]) < 1e-6 and all(x["source_document_id"] for x in counted)
    line = analyst.get(f"/api/ledger/{counted[0]['line_id']}").json()
    assert line

    # 8: connections, each with a source and a stated standing
    rel = analyst.get("/api/relationships", params={"group_id": gid, "limit": 200}).json()["relationships"]
    assert rel and all(x["claim_class"] and x["record"]["id"] for x in rel)
    assert all(0 <= x["confidence"] <= 1 for x in rel if x["type"] != "sponsor")  # the loan system names sponsors without a confidence

    # 9-10: a signal and its evidence
    item = next(i for i in analyst.get("/api/feed").json()["items"] if i["group_id"] == gid)
    assert all(s["evidence"] and s["why"] and s["next"] for s in item["signals"])

    # 11-12: a stored scenario, its assumptions, and the same numbers when it is run again
    run = analyst.post("/api/scenarios/severe_global/run").json()
    s = run["stress"]["summary"]
    assert s["el_stressed"] > s["el_base"] and run["params"]["seed"] and len(run["stress"]["assumptions"]) >= 5
    if s["pd_floor_applied"]:
        assert any(f"{s['pd_floor_applied']} of" in a for a in run["stress"]["assumptions"])  # a floor that acts is disclosed
    again = analyst.post(f"/api/scenario-runs/{run['run_id']}/reproduce").json()
    assert again["identical"] and again["same_data"]

    # 13: the investigation starts from the signals and keeps their records
    inv = analyst.post("/api/investigations", json={"subject_type": "group", "subject_id": str(gid), "purpose": "monitoring"}).json()
    iid = inv["id"]
    findings = [f for f in inv["findings"] if f["kind"] == "finding"]
    assert findings and all(f["evidence"] for f in findings)
    assert not any(s["code"] in (f["body"] or "") for f in inv["findings"] for s in item["signals"])  # words, not rule codes
    assert analyst.post(f"/api/investigations/{iid}/submit").status_code == 409  # nothing concluded yet
    analyst.patch(f"/api/investigations/{iid}", json={
        "risk_rating": "elevated", "risk_rationale": "The first finding is supported by its source record.",
        "summary": f"Review of {name} after the latest signals.", "conclusion": "Open questions remain unresolved until the borrower answers them.",
        "recommendations": "Ask the borrower for the missing documents."}).raise_for_status()

    # 14-15: a memo whose figures and citations are checked, and whose totals equal the ledger
    cid = analyst.post(f"/api/investigations/{iid}/escalate").json()["case_id"]
    analyst.post(f"/api/cases/{cid}/draft", json={"mode": "deterministic"}).raise_for_status()
    case = analyst.get(f"/api/cases/{cid}").json()
    v = case["memo"]["verification"]
    assert not v["blocking"] and v["numbers"] == v["numbers_supported"] > 0
    known = {e["id"] for e in case["evidence"]}
    claims = [c for sec in case["memo"]["content"]["sections"] for c in sec["claims"]]
    assert claims and all(set(c["evidence"]) <= known for c in claims) and any(c["evidence"] for c in claims)
    total = f"{trace['total_ead']:,.1f}m"
    assert any(total in c["text"] for c in claims), total

    # 16-17: the author cannot approve; a second person can
    analyst.post(f"/api/cases/{cid}/submit", json={}).raise_for_status()
    assert analyst.post(f"/api/cases/{cid}/decision", json={"decision": "approve"}).status_code == 403
    done = officer.post(f"/api/cases/{cid}/decision", json={"decision": "approve", "comment": "Agreed."})
    assert done.status_code == 200 and analyst.get(f"/api/cases/{cid}").json()["status"] == "approved"
    analyst.post(f"/api/investigations/{iid}/submit").raise_for_status()
    assert analyst.post(f"/api/investigations/{iid}/review", json={"decision": "approve"}).status_code == 403
    closed = officer.post(f"/api/investigations/{iid}/review", json={"decision": "approve", "comment": "Complete."})
    assert closed.status_code == 200 and closed.json()["status"] == "closed"

    # 18: the trail holds every step, in order, with an intact chain
    audit = officer.get("/api/audit", params={"limit": 200}).json()
    assert audit["chain"]["ok"]
    actions = [e["action"] for e in sorted(audit["entries"], key=lambda e: e["id"])]
    steps = ["scenario.reproduce", "investigation.open", "investigation.escalate", "memo.draft", "case.submit", "case.approve"]
    last = [len(actions) - 1 - actions[::-1].index(a) for a in steps]
    assert last == sorted(last)

    # 19: both reports export, carry the same figures and name the reviewer
    for url in (f"/api/cases/{cid}/export", f"/api/investigations/{iid}/report"):
        for fmt in ("md", "html"):
            r = analyst.get(url, params={"fmt": fmt})
            assert r.status_code == 200 and name in r.text and "officer" in r.text and "synthetic" in r.text.lower()
    assert total in analyst.get(f"/api/cases/{cid}/export", params={"fmt": "md"}).text


def test_loss_figures_describe_the_current_book(client_as):
    """The overview must not show losses of an earlier book, and running a scenario must not change or remove them."""
    analyst = client_as("analyst")

    def losses() -> dict:
        return analyst.get("/api/portfolio/summary").json()["portfolio_mc"]

    first = losses()
    analyst.post("/api/scenarios/baseline/run").raise_for_status()
    assert losses() == first
    # a loan of our own: a loan inside a fund can leave the loss unchanged, because the fund's equity takes it first
    row = max((r for r in analyst.get("/api/data/resolution", params={"status": "pending", "limit": 500}).json()["rows"] if r["candidates"] and r["source"] == "loan_system"), key=lambda r: r["ead"])
    analyst.post(f"/api/data/resolution/{row['id']}", json={"action": "confirm", "entity_ref": row["candidates"][0]["ref"], "note": "Loss baseline test"}).raise_for_status()
    try:
        now = losses()
        assert now["checks"]["analytic_el_uncushioned"] > first["checks"]["analytic_el_uncushioned"]  # exact sum of PD x EAD x LGD, free of sampling noise
        run = analyst.post("/api/scenarios/baseline/run").json()  # the scenario page's baseline is the overview's figure
        assert run["portfolio_base"]["with_contagion"]["el"] == pytest.approx(now["with_contagion"]["el"], abs=1e-9)
        assert run["portfolio_base"]["with_contagion"]["es_99"] == pytest.approx(now["with_contagion"]["es_99"], abs=1e-9)
    finally:
        analyst.post(f"/api/data/resolution/{row['id']}/undo", json={"note": "End of the loss baseline test"}).raise_for_status()
    back = losses()  # taking the decision back restores the figures of the analytics run
    assert back["with_contagion"]["el"] == pytest.approx(first["with_contagion"]["el"], abs=1e-9)
    assert back["with_contagion"]["es_99"] == pytest.approx(first["with_contagion"]["es_99"], abs=1e-9)
