"""AI verification and API/workflow tests (deterministic mode; no external calls)."""

from __future__ import annotations

import copy
import io

import pytest

from undercurrent.ai.evidence import build_evidence
from undercurrent.ai.memo import compose_deterministic
from undercurrent.ai.verify import extract_numbers, verify_answer_numbers, verify_claim, verify_memo


def test_number_extraction_ignores_structural_tokens():
    nums = [n["raw"] for n in extract_numbers("In 2025Q3 (filed 2024-12-31, FAC-700026) leverage was 5.2x over 4 quarters, a 24-month PD of 12.5%")]
    assert nums == ["5.2x", "12.5%"]


def test_verifier_accepts_supported_and_rejects_fabricated_numbers():
    ev = {"E1": dict(id="E1", value=0.288, unit="%", display="28.8%"), "E2": dict(id="E2", value=169.2155, unit="USD m", display="169.2m")}
    assert verify_claim(dict(text="PD is 28.8% on 169.2m.", type="model", evidence=["E1", "E2"]), ev)["status"] == "verified"
    assert verify_claim(dict(text="PD is 31.0%.", type="model", evidence=["E1"]), ev)["status"] == "unsupported"
    # v0.2: a factual claim whose figure belongs to an uncited item is mis-cited and blocks (v0.1 only warned)
    assert verify_claim(dict(text="Exposure 169.2m.", type="calculated", evidence=["E1"]), ev)["status"] == "miscited"
    assert verify_claim(dict(text="Exposure may be nearer 169.2m.", type="inference", evidence=["E1"]), ev)["status"] == "warning"
    assert verify_claim(dict(text="Exposure 169.2m.", type="observed", evidence=[]), ev)["status"] == "uncited"
    assert verify_claim(dict(text="Exposure 169.2m.", type="observed", evidence=["E99"]), ev)["status"] == "invalid_citation"
    assert verify_claim(dict(text="The sponsor may inject equity.", type="hypothesis", evidence=[]), ev)["status"] == "verified"
    assert verify_answer_numbers("Total 169.2m and 0.2bn", list(ev.values()))["unsupported"] == []


def test_deterministic_memo_is_fully_verifiable(state, showcase_gid):
    pack = build_evidence(state, showcase_gid)
    memo = compose_deterministic(pack)
    v = verify_memo(memo, pack)
    assert v["claims"] >= 15
    assert not v["blocking"]
    assert v["counts"]["unsupported"] == 0
    types = {c["type"] for s in memo["sections"] for c in s["claims"]}
    assert {"observed", "calculated", "model", "hypothesis", "recommendation"} <= types
    # tampering with one figure is caught
    bad = copy.deepcopy(memo)
    bad["sections"][0]["claims"][-1]["text"] += " Exposure is 9,999.9m."
    assert verify_memo(bad, pack)["blocking"]


def test_evidence_items_carry_provenance(state, showcase_gid):
    pack = build_evidence(state, showcase_gid)
    kinds = {e["kind"] for e in pack["items"]}
    assert {"observed", "calculated", "model"} <= kinds
    for e in pack["items"]:
        assert e["source"], f"{e['id']} has no source"
    assert pack["missing"], "known gaps must be listed"


def test_auth_is_required_and_roles_enforced(client, viewer, showcase_gid):
    assert client.get("/api/meta").status_code == 401
    assert client.get("/api/meta", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    r = client.post("/api/cases", headers=viewer, json={"group_id": showcase_gid})
    assert r.status_code == 403


def test_security_headers(client, analyst):
    r = client.get("/api/meta", headers=analyst)
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.json()["synthetic"] is True


def test_portfolio_queue_and_dossier(client, analyst, showcase_gid):
    p = client.get("/api/portfolio/summary", headers=analyst).json()
    assert p["summary"]["total_ead"] == pytest.approx(p["summary"]["direct_ead"] + p["summary"]["lt_ead"])
    q = client.get("/api/signals/queue?limit=500", headers=analyst).json()
    prio = [r["priority"] for r in q["rows"]]
    assert prio == sorted(prio, reverse=True)
    d = client.get(f"/api/groups/{showcase_gid}", headers=analyst).json()
    assert d["card"]["name"] == "Varrow Motion Systems"
    assert d["exposure"]["lt_ead"] > 0 and d["exposure"]["direct_ead"] > 0
    assert client.get("/api/groups/999999", headers=analyst).status_code == 404
    f = client.get(f"/api/groups/{showcase_gid}/financials", headers=analyst).json()
    assert len(f["periods"]) > 8 and "lev_adj" in f["ratios"]
    n = client.get(f"/api/groups/{showcase_gid}/network", headers=analyst).json()
    assert n["center"] == f"G{showcase_gid}" and len(n["nodes"]) > 3


def test_case_workflow_with_four_eyes_and_verification_gate(client, analyst, officer, showcase_gid):
    c = client.post("/api/cases", headers=analyst, json={"group_id": showcase_gid}).json()
    cid = c["id"]
    assert client.post("/api/cases", headers=analyst, json={"group_id": showcase_gid}).status_code == 409
    assert client.post(f"/api/cases/{cid}/submit", headers=analyst, json={}).status_code == 409  # nothing drafted
    d = client.post(f"/api/cases/{cid}/draft", headers=analyst, json={"mode": "deterministic"}).json()
    assert d["memo"]["generator"] == "deterministic" and not d["memo"]["verification"]["blocking"]
    # an analyst edit that introduces an unsupported number blocks submission
    content = d["memo"]["content"]
    content.pop("warnings", None)
    content["sections"][0]["claims"].append(dict(text="Recovery would be 98.7%.", type="inference", evidence=[]))
    e = client.put(f"/api/cases/{cid}/memo", headers=analyst, json=content).json()
    assert e["memo"]["verification"]["blocking"]
    assert client.post(f"/api/cases/{cid}/submit", headers=analyst, json={}).status_code == 409
    ok = client.post(f"/api/cases/{cid}/submit", headers=analyst, json={"override_comment": "Recovery estimate from workout team, see note."})
    assert ok.status_code == 200 and ok.json()["status"] == "in_review"
    # four eyes: the analyst cannot approve (role) and an officer who authored cannot either
    assert client.post(f"/api/cases/{cid}/decision", headers=analyst, json={"decision": "approve"}).status_code == 403
    r = client.post(f"/api/cases/{cid}/decision", headers=officer, json={"decision": "approve", "comment": "Agreed."})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    md = client.get(f"/api/cases/{cid}/export?fmt=md", headers=analyst)
    assert md.status_code == 200 and "SYNTHETIC DEMONSTRATION DATA" in md.text and "Evidence appendix" in md.text
    html = client.get(f"/api/cases/{cid}/export?fmt=html", headers=analyst)
    assert html.status_code == 200 and html.text.startswith("<!doctype html>") and "<script" not in html.text


def test_author_cannot_self_approve(client, officer, state):
    gid = next(q["group_id"] for q in state.queue[3:] if True)
    c = client.post("/api/cases", headers=officer, json={"group_id": gid}).json()
    client.post(f"/api/cases/{c['id']}/draft", headers=officer, json={"mode": "deterministic"})
    client.post(f"/api/cases/{c['id']}/submit", headers=officer, json={"override_comment": "x" * 25})
    r = client.post(f"/api/cases/{c['id']}/decision", headers=officer, json={"decision": "approve"})
    assert r.status_code == 409 and "Four-eyes" in r.json()["detail"]


def test_copilot_deterministic_answers_are_grounded(client, analyst, showcase_gid):
    for q in ("Why is this flagged?", "How much is our exposure including look-through?", "Is there hidden leverage?",
              "What if it defaults?", "Compare with a year ago", "What information is missing?"):
        a = client.post("/api/copilot/ask", headers=analyst, json={"question": q, "group_id": showcase_gid}).json()
        assert a["mode"] == "deterministic"
        assert a["verification"]["verified"], (q, a["verification"])
        assert a["citations"] or a["intent"] == "missing", q  # gaps have nothing to cite, by design
    p = client.post("/api/copilot/ask", headers=analyst, json={"question": "Where are we concentrated?"}).json()
    assert "Portfolio" in p["answer"]


def test_scenario_create_and_run(client, analyst):
    r = client.post("/api/scenarios", headers=analyst, json=dict(name="Test shock", description="unit test",
                                                                 params=dict(ebitda_shock_all=-0.1, ebitda_shock={"AUT": -0.3}, rate_shock_bp=100)))
    assert r.status_code == 200
    key = r.json()["key"]
    bad = client.post("/api/scenarios", headers=analyst, json=dict(name="Bad", params=dict(ebitda_shock={"XXX": -0.3})))
    assert bad.status_code == 422
    res = client.post(f"/api/scenarios/{key}/run", headers=analyst).json()
    assert res["stress"]["summary"]["el_stressed"] >= res["stress"]["summary"]["el_base"]
    assert res["portfolio_stressed"]["with_contagion"]["es_99"] >= res["portfolio_base"]["with_contagion"]["es_99"] * 0.95
    latest = client.get(f"/api/scenarios/{key}/latest", headers=analyst).json()
    assert latest["stress"]["summary"]["obligors"] > 0


def test_upload_preview_scales_units_and_commit_stores_provenance(client, analyst, state):
    gid = int(state.book.statements["group_id"].iloc[0])
    csv = "line_item,value\nNet sales,250000\nEBITDA,30000\nAdjusted EBITDA,33000\nCash interest,6000\nCash,15000\nTotal Debt,120000\nCFO,20000\n"
    r = client.post("/api/data/uploads", headers=analyst, data=dict(group_id=str(gid), period="2026Q4", unit="USD k"),
                    files=dict(file=("package.csv", io.BytesIO(csv.encode()), "text/csv")))
    assert r.status_code == 200, r.text
    up = r.json()
    assert up["values"]["values"]["revenue"] == pytest.approx(250.0)
    c = client.post(f"/api/data/uploads/{up['id']}/commit", headers=analyst, json={})
    assert c.status_code == 200 and c.json()["status"] == "committed"
    bad = client.post("/api/data/uploads", headers=analyst, data=dict(group_id=str(gid), period="2026Q4"),
                      files=dict(file=("x.exe", io.BytesIO(b"MZ"), "application/octet-stream")))
    assert bad.status_code == 422
    junk = client.post("/api/data/uploads", headers=analyst, data=dict(group_id=str(gid), period="26Q4"),
                       files=dict(file=("p.csv", io.BytesIO(csv.encode()), "text/csv")))
    assert junk.status_code == 422


def test_entity_resolution_review_updates_links(client, analyst):
    q = client.get("/api/data/resolution", headers=analyst).json()["rows"]
    if not q:
        pytest.skip("no pending matches in this synthetic universe")
    a = q[0]
    ref = a["candidates"][0]["ref"]
    r = client.post(f"/api/data/resolution/{a['id']}", headers=analyst, json=dict(action="confirm", entity_ref=ref))
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    again = client.get("/api/data/resolution?status=confirmed", headers=analyst).json()["rows"]
    assert any(x["id"] == a["id"] for x in again)


def test_audit_entries_written_at_the_same_moment_stay_one_chain(client, analyst):
    """Two sign-ins in the same instant used to link to the same predecessor, which the check reported as tampering."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from undercurrent import db
    from undercurrent.services import audit

    gate = Barrier(6)

    def write(n):
        gate.wait()
        for i in range(5):
            with db.session_scope() as s:
                audit.record(s, "analyst", "auth.login", "user", f"{n}-{i}")
        return n

    with db.session_scope() as s:
        before = audit.verify_chain(s)
    assert before["ok"]
    with ThreadPoolExecutor(6) as pool:
        assert len(list(pool.map(write, range(6)))) == 6
    with db.session_scope() as s:
        after = audit.verify_chain(s)
    assert after["ok"], after
    assert after["entries"] == before["entries"] + 30


def test_audit_chain_is_valid_and_detects_tampering(client, analyst):
    from undercurrent import db
    from undercurrent.services.audit import _digest, verify_chain
    au = client.get("/api/audit", headers=analyst).json()
    assert au["chain"]["ok"] and au["chain"]["entries"] >= 5
    with db.session_scope() as s:
        row = s.get(db.AuditLog, 2)
        original = dict(row.details)
        row.details = dict(original, tampered=True)
        s.flush()
        assert verify_chain(s) == dict(ok=False, entries=1, broken_at=2, reason="altered")
        row.details = original
        s.flush()
        twin = s.get(db.AuditLog, 1)  # what two requests in the same instant used to leave behind
        ts = db.utcnow()
        fork = db.AuditLog(ts=ts, actor="analyst", action="auth.login", object_type="user", object_id="analyst", details={}, prev_hash=twin.hash,
                           hash=_digest(twin.hash, ts.isoformat(), "analyst", "auth.login", "user", "analyst", {}))
        s.add(fork)
        s.flush()
        assert verify_chain(s)["reason"] == "parallel"
        s.delete(fork)
    with db.session_scope() as s:
        assert verify_chain(s)["ok"]


def test_a_two_part_question_gets_two_answers(client, analyst, showcase_gid):
    a = client.post("/api/copilot/ask", headers=analyst, json={"question": "What happens in the severe downturn, and is there hidden leverage?", "group_id": showcase_gid}).json()
    assert a["intents"] == ["scenario", "hidden"] and a["verification"]["verified"]
    assert "Severe downturn" in a["answer"] and "Debt outside the schedule" in a["answer"]
    one = client.post("/api/copilot/ask", headers=analyst, json={"question": "What is our total exposure, including look-through?", "group_id": showcase_gid}).json()
    assert one["intents"] == ["exposure"]
    book = client.post("/api/copilot/ask", headers=analyst, json={"question": "What do we hold in tokenised assets and which records do not reconcile?"}).json()
    assert book["intents"] == ["cross_market", "records"] and book["verification"]["verified"], book


def test_no_hidden_debt_hypothesis_without_hidden_debt(client, analyst, state):
    from undercurrent.ai.evidence import build_evidence
    found = {True: 0, False: 0}
    for g in state.exposures.sort_values("total_ead", ascending=False).index[:40]:
        labels = [e["label"] for e in build_evidence(state, int(g))["items"]]
        claims = any(x.startswith(("Position not in debt schedule", "Registry filing by")) for x in labels)
        answer = client.post("/api/copilot/ask", headers=analyst, json={"question": "Is there hidden leverage?", "group_id": int(g)}).json()["answer"]
        assert ("undisclosed receivables financing" in answer) == claims
        found[claims] += 1
        if all(found.values()):
            break
    assert all(found.values())

