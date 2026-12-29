"""Platform services: feed, triage, investigations, relationships, financial analysis, imports, value, storage, desktop auth."""

from __future__ import annotations

import pytest


def _other_group(state, exclude: int) -> int:
    for q in state.queue:
        if q["group_id"] != exclude and q["signals"] >= 2:
            return q["group_id"]
    raise AssertionError("no candidate group")


def test_feed_reports_changes_with_rationale(client, analyst):
    r = client.get("/api/feed", headers=analyst)
    assert r.status_code == 200
    d = r.json()
    assert set(d["summary"]) >= {"new_signals", "obligors_with_new", "unreviewed", "knowledge_date", "note"}
    assert "not a live feed" in d["summary"]["note"]
    assert d["items"], "the demo book has signals"
    sig = d["items"][0]["signals"][0]
    assert sig["change"] in ("new", "continuing") and sig["why"] and sig["next"] and sig["basis"]


def test_signal_review_is_recorded_and_counted(client, analyst, state, showcase_gid):
    sig = next(s for s in state.signals_asof if s["group_id"] == showcase_gid)
    r = client.post("/api/signals/review", headers=analyst, json=dict(group_id=showcase_gid, code=sig["code"], period=sig["period"],
                                                                     status="acknowledged", usefulness="useful", note="Confirmed against package"))
    assert r.status_code == 200, r.text
    v = client.get("/api/value", headers=analyst).json()
    m = {x["key"]: x for x in v["metrics"]}
    assert m["signals_reviewed"]["value"] >= 1 and m["signals_reviewed"]["kind"] == "observed"


def test_viewer_cannot_triage(client, viewer, showcase_gid):
    r = client.post("/api/signals/review", headers=viewer, json=dict(group_id=showcase_gid, code="PD_ELEVATED", period="2026Q3", status="dismissed"))
    assert r.status_code == 403


def test_investigation_lifecycle_and_report(client, analyst, officer, state, showcase_gid):
    gid = _other_group(state, showcase_gid)
    r = client.post("/api/investigations", headers=analyst, json=dict(subject_type="group", subject_id=str(gid), purpose="due_diligence"))
    assert r.status_code == 200, r.text
    inv = r.json()
    findings = [f for f in inv["findings"] if f["kind"] == "finding"]
    assert findings and all(f["claim_type"] in ("observed", "calculated", "model") for f in findings)
    assert any(f["evidence"] for f in findings), "findings seeded from signals carry their source records"
    iid = inv["id"]
    # an observed finding without a source record is refused
    bad = client.post(f"/api/investigations/{iid}/findings", headers=analyst, json=dict(kind="finding", title="Revenue fell", claim_type="observed"))
    assert bad.status_code == 422
    ok = client.post(f"/api/investigations/{iid}/findings", headers=analyst,
                     json=dict(kind="finding", title="Possible undisclosed factoring", claim_type="hypothesis", body="Needs the receivables ageing."))
    assert ok.status_code == 200
    t = client.post(f"/api/investigations/{iid}/tasks", headers=analyst, json=dict(title="Request receivables ageing", due="2026-12-15")).json()
    tid = t["tasks"][-1]["id"]
    assert client.post(f"/api/investigations/{iid}/tasks/{tid}/toggle", headers=analyst).json()["tasks"][-1]["status"] == "done"
    # an investigation cannot be closed by its author: it needs an assessment and a second person
    assert client.post(f"/api/investigations/{iid}/submit", headers=analyst).status_code == 409
    e = client.patch(f"/api/investigations/{iid}", headers=analyst,
                     json=dict(conclusion="Leverage drift confirmed; keep on watch. Questions unresolved pending package.", risk_rating="elevated", risk_rationale="Leverage is rising and headroom is thin.",
                               recommendations="Obtain the receivables ageing before the next review."))
    assert e.status_code == 200 and e.json()["to_do"] == []
    assert client.post(f"/api/investigations/{iid}/submit", headers=analyst).json()["review_status"] == "submitted"
    late = client.post(f"/api/investigations/{iid}/findings", headers=analyst, json=dict(kind="note", title="Added during review"))
    assert late.status_code == 422 and "reviewer" in late.json()["detail"]
    assert client.post(f"/api/investigations/{iid}/review", headers=analyst, json=dict(decision="approve")).status_code == 403
    r = client.post(f"/api/investigations/{iid}/review", headers=officer, json=dict(decision="return", comment="Add the covenant headroom."))
    assert r.json()["status"] == "open" and r.json()["review_status"] == "returned"
    client.post(f"/api/investigations/{iid}/submit", headers=analyst)
    done = client.post(f"/api/investigations/{iid}/review", headers=officer, json=dict(decision="approve", comment="Agreed.")).json()
    assert done["status"] == "closed" and done["review_status"] == "approved" and done["reviewer"] == "officer"
    hashes = [a["details"].get("content_sha256") for a in done["audit"] if a["action"] in ("investigation.submit", "investigation.approve")]
    assert hashes[-1] == hashes[-2], "what was approved is what was submitted"
    rep = client.get(f"/api/investigations/{iid}/report?fmt=md", headers=analyst)
    assert rep.status_code == 200
    assert "SYNTHETIC DEMONSTRATION DATA" in rep.text and "## Findings" in rep.text and "## Audit trail" in rep.text
    assert "approved by officer" in rep.text and "**Elevated** (analyst judgement)" in rep.text
    html = client.get(f"/api/investigations/{iid}/report?fmt=html", headers=analyst).text
    assert "<h1>" in html and "<script" not in html and '<p class="notice">SYNTHETIC' in html


def test_author_of_an_investigation_cannot_approve_it(client, officer, state, showcase_gid):
    gid = [q["group_id"] for q in state.queue if q["group_id"] != showcase_gid][7]
    iid = client.post("/api/investigations", headers=officer, json=dict(subject_type="group", subject_id=str(gid))).json()["id"]
    client.post(f"/api/investigations/{iid}/findings", headers=officer, json=dict(kind="finding", title="Checked the ledger", claim_type="inference"))
    client.patch(f"/api/investigations/{iid}", headers=officer, json=dict(conclusion="Nothing further to do; questions unresolved.", risk_rating="low", risk_rationale="No material change was found."))
    assert client.post(f"/api/investigations/{iid}/submit", headers=officer).status_code == 200
    r = client.post(f"/api/investigations/{iid}/review", headers=officer, json=dict(decision="approve"))
    assert r.status_code == 409 and "Four-eyes" in r.json()["detail"]


def test_investigation_escalates_to_decision_case(client, analyst, state, showcase_gid):
    gid = [q["group_id"] for q in state.queue if q["group_id"] != showcase_gid][3]
    inv = client.post("/api/investigations", headers=analyst, json=dict(subject_type="group", subject_id=str(gid))).json()
    r = client.post(f"/api/investigations/{inv['id']}/escalate", headers=analyst)
    assert r.status_code == 200, r.text
    case = client.get(f"/api/cases/{r.json()['case_id']}", headers=analyst).json()
    assert case["group_id"] == gid


def test_assist_returns_verified_suggestion_without_ai(client, analyst):
    invs = client.get("/api/investigations", headers=analyst).json()["investigations"]
    r = client.post(f"/api/investigations/{invs[0]['id']}/assist", headers=analyst)
    assert r.status_code == 200
    d = r.json()
    assert d["generated_by"]["kind"] == "deterministic"
    assert all(c["verification"] in ("verified", "warning") for c in d["summary"])
    assert "Suggestion only" in d["note"]


def test_relationships_have_type_source_validity_and_verification(client, analyst, showcase_gid):
    d = client.get(f"/api/relationships?group_id={showcase_gid}", headers=analyst).json()
    types = {r["type"] for r in d["relationships"]}
    assert {"direct_lending", "fund_position", "secured_claim", "ownership"} <= types
    for r in d["relationships"]:
        assert r["type"] and r["source"] and r["target"] and r["verification"] and r["record"]
        assert "valid_from" in r and "valid_to" in r
    pos = [r for r in d["relationships"] if r["type"] == "fund_position"]
    assert all(r["verification"] in ("matched_auto", "matched_confirmed") for r in pos)


def test_relationship_paths_explain_links(client, analyst, state):
    t = state.book.trade.dropna(subset=["supplier_group_id", "customer_group_id"]).iloc[0]
    a, b = f"G{int(t['supplier_group_id'])}", f"G{int(t['customer_group_id'])}"
    d = client.get(f"/api/relationships/paths?a={a}&b={b}", headers=analyst).json()
    assert d["paths"] and d["paths"][0]["length"] == 1 and d["paths"][0]["steps"][0]["type"] == "supplies"
    assert client.get("/api/relationships/paths?a=G1;DROP&b=G2", headers=analyst).status_code == 404


def test_financial_analysis_traces_reproduce_stored_values(client, analyst, showcase_gid):
    d = client.get(f"/api/groups/{showcase_gid}/analysis", headers=analyst).json()
    assert d["basis"]["reported_period"] and d["basis"]["source"] == "borrower package"
    traced = [t for t in d["traces"] if t["value"] is not None and t["stored"] is not None]
    assert len(traced) >= 6
    assert all(t["reproduced"] for t in traced), [t["key"] for t in traced if not t["reproduced"]]
    assert d["covenant"] and d["covenant"]["formula"]
    assert any(r["peer_median"] is not None for r in d["ratios"])
    sens = d["sensitivity"]
    assert sens and sens[0]["ebitda_change"] == 0.0
    assert all(sens[i]["headroom"] >= sens[i + 1]["headroom"] for i in range(len(sens) - 1) if sens[i]["headroom"] is not None and sens[i + 1]["headroom"] is not None)


def test_exposure_trace_and_reconciliation_endpoints(client, analyst, showcase_gid):
    tr = client.get(f"/api/groups/{showcase_gid}/exposure-trace", headers=analyst).json()
    assert tr["total_ead"] == pytest.approx(tr["direct_ead"] + tr["lt_ead"])
    rec = client.get("/api/exposure/reconciliation", headers=analyst).json()
    # each fund facility: linked + unlinked positions = the facility's own EAD
    assert rec["funds"] and all(f["check"] == pytest.approx(0.0, abs=1e-6) for f in rec["funds"])
    assert rec["bridge"]["difference"] == pytest.approx(0.0, abs=1e-6)
    assert {r["system"] for r in rec["bridge"]["systems"]} >= {"loan_system", "fund_report"}


def test_csv_import_reports_every_rejected_row(client, analyst, state):
    names = list(state.book.groups["name"].iloc[:2])
    csv = ("supplier_name,customer_name,est_revenue_share,confidence,as_of\n"
           f"{names[0]},{names[1]},0.3,medium,2026-09-30\n"
           f"{names[0]},{names[1]},1.7,medium,2026-09-30\n"
           f"Zzqx Nonexistent Holdings,{names[1]},0.2,low,2026-09-30\n")
    r = client.post("/api/data/imports/trade_dependencies", headers=analyst, files={"file": ("deps.csv", csv.encode(), "text/csv")})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["counts"] == dict(rows=3, ok=1, warning=0, error=2)
    assert all(row["messages"] for row in d["rows"] if row["status"] == "error")
    c = client.post(f"/api/data/imports/{d['id']}/commit", headers=analyst, json=dict(include_warnings=True)).json()
    assert c["committed"] == 1 and c["rejected"] == 2 and len(c["rejected_rows"]) == 2


def test_value_report_separates_kinds_and_protects_assumptions(client, analyst, admin):
    v = client.get("/api/value", headers=analyst).json()
    kinds = {m["kind"] for m in v["metrics"]}
    assert kinds <= set(v["kinds"]) and {"observed", "calculated", "hypothetical", "not_measured"} <= kinds
    m = {x["key"]: x for x in v["metrics"]}
    assert m["losses_avoided"]["kind"] == "not_measured" and m["losses_avoided"]["value"] is None
    assert m["manual_hours_avoided"]["kind"] == "hypothetical" and m["manual_hours_avoided"]["formula"] and m["manual_hours_avoided"]["inputs"]
    assert 0 < m["exposure_reconciled"]["value"] < 1 and m["double_count_avoided"]["value"] > 0
    c = {x["key"]: x for x in v["comparisons"]}
    assert {"names_exact_name", "names_normalised_name", "queue_pd_only", "direct_view"} <= set(c)
    for x in v["comparisons"]:
        assert x["baseline"]["value"] is not None and x["platform"]["value"] is not None and x["sample"], x["key"]
    assert all(w["problem"] and w["decision"] and w["evidence"] for w in v["workflows"])
    assert client.put("/api/value/assumptions/analyst_hourly_cost", headers=analyst, json=dict(value=120)).status_code == 403
    r = client.put("/api/value/assumptions/analyst_hourly_cost", headers=admin, json=dict(value=120))
    assert r.status_code == 200 and r.json()["source"] == "organisation baseline"


def test_ai_settings_require_local_url(client, admin, analyst):
    assert client.put("/api/settings/ai", headers=analyst, json=dict(provider="none")).status_code == 403
    r = client.put("/api/settings/ai", headers=admin, json=dict(provider="ollama", ollama_url="http://203.0.113.5:11434", ollama_model="x"))
    assert r.status_code == 422
    r = client.put("/api/settings/ai", headers=admin, json=dict(provider="none"))
    assert r.status_code == 200 and r.json()["status"]["mode"] == "deterministic"


def test_migration_adds_new_columns_in_place(tmp_path):
    from sqlalchemy import create_engine, inspect

    from undercurrent import db
    p = tmp_path / "old.db"
    eng = create_engine(f"sqlite:///{p.as_posix()}")
    # a v1 database: the table as it was, without the recorded-time column
    db.Base.metadata.create_all(eng, tables=[db.FinancialStatement.__table__])
    with eng.begin() as c:
        c.exec_driver_sql("ALTER TABLE financial_statement DROP COLUMN received_date")
        c.exec_driver_sql("INSERT INTO financial_statement (id, group_id, period, period_end, \"values\", unit_reported, mapping, quality_status) "
                          "VALUES (1, 7, '2026Q2', '2026-06-30', '{}', 'USD m', '{}', 'ok')")
    applied = db.migrate(eng)
    assert "financial_statement.received_date" in applied
    cols = {c["name"] for c in inspect(eng).get_columns("financial_statement")}
    assert "received_date" in cols
    with eng.connect() as c:
        assert c.exec_driver_sql("SELECT period FROM financial_statement WHERE id=1").scalar() == "2026Q2"


def test_backup_and_restore_staging(client, admin, env, tmp_path):
    b = client.post("/api/admin/backup", headers=admin)
    assert b.status_code == 200, b.text
    name = b.json()["name"]
    assert any(x["name"] == name for x in client.get("/api/admin/backups", headers=admin).json()["backups"])
    assert client.post("/api/admin/restore", headers=admin, json=dict(name="../../etc/passwd")).status_code == 422
    from undercurrent.config import Settings
    from undercurrent.services import storage
    other = Settings(UC_DATA_DIR=str(tmp_path / "data"), UC_ARTIFACT_DIR=str(tmp_path / "art"))
    storage.backup_dir(other).mkdir(parents=True, exist_ok=True)
    import shutil
    shutil.copy2(storage.backup_dir(env) / name, storage.backup_dir(other) / name)
    storage.stage_restore(other, name)
    meta = storage.apply_pending_restore(other)
    assert meta and (tmp_path / "data" / "undercurrent.db").exists() and any((tmp_path / "art").glob("*.joblib"))
    assert not (tmp_path / "data" / "restore_pending").exists()


def test_desktop_token_guards_the_local_service(monkeypatch, bootstrapped):
    from fastapi.testclient import TestClient

    from undercurrent.api.app import create_app
    from undercurrent.config import get_settings
    monkeypatch.setenv("UC_DESKTOP_TOKEN", "t0ken-for-this-session")
    get_settings.cache_clear()
    try:
        app = create_app()
        c = TestClient(app)
        assert c.get("/api/health").status_code == 403
        assert c.get("/api/health", headers={"x-uc-desktop": "wrong"}).status_code == 403
        c.cookies.set("uc_desktop", "t0ken-for-this-session")
        assert c.get("/api/health").status_code == 200
    finally:
        monkeypatch.delenv("UC_DESKTOP_TOKEN")
        get_settings.cache_clear()


def test_workflow_demo_reset_clears_user_work(client, admin, analyst):
    assert client.post("/api/admin/demo-reset", headers=analyst, json=dict(mode="workflow")).status_code == 403
    r = client.post("/api/admin/demo-reset", headers=admin, json=dict(mode="workflow"))
    assert r.status_code == 200, r.text
    assert r.json()["cleared"]["investigation"] >= 1
    assert client.get("/api/investigations", headers=analyst).json()["investigations"] == []
    assert client.get("/api/watchlist", headers=analyst).json()["items"] == []


def test_a_new_record_does_not_inherit_the_history_of_a_deleted_one(client, admin, analyst, officer, state):
    """After a reset SQLite gives numbers out again, while the audit log rightly keeps the old entries."""
    groups = [q["group_id"] for q in state.queue]
    old = client.post("/api/investigations", headers=officer, json=dict(subject_type="group", subject_id=str(groups[5]))).json()["id"]
    old_case = client.post("/api/cases", headers=officer, json=dict(group_id=groups[6])).json()["id"]
    client.post(f"/api/cases/{old_case}/draft", headers=officer, json=dict(mode="deterministic")).raise_for_status()
    client.post("/api/admin/demo-reset", headers=admin, json=dict(mode="workflow")).raise_for_status()

    iid = client.post("/api/investigations", headers=analyst, json=dict(subject_type="group", subject_id=str(groups[8]))).json()["id"]
    case = client.post("/api/cases", headers=analyst, json=dict(group_id=groups[9])).json()["id"]
    assert iid == old and case == old_case, "the numbers were given out again"
    assert {a["actor"] for a in client.get(f"/api/investigations/{iid}", headers=analyst).json()["audit"]} == {"analyst"}
    assert {a["actor"] for a in client.get(f"/api/cases/{case}", headers=analyst).json()["audit"]} == {"analyst"}

    client.patch(f"/api/investigations/{iid}", headers=analyst, json=dict(conclusion="Nothing further to do; questions unresolved.", risk_rating="low", risk_rationale="No material change was found."))
    client.post(f"/api/investigations/{iid}/submit", headers=analyst).raise_for_status()
    r = client.post(f"/api/investigations/{iid}/review", headers=officer, json=dict(decision="approve", comment="Agreed."))
    assert r.status_code == 200, r.text  # the officer only worked on the deleted one
    client.post(f"/api/cases/{case}/draft", headers=analyst, json=dict(mode="deterministic")).raise_for_status()
    client.post(f"/api/cases/{case}/submit", headers=analyst, json=dict(override_comment="Checked by hand against the package.")).raise_for_status()
    r = client.post(f"/api/cases/{case}/decision", headers=officer, json=dict(decision="approve", comment="Agreed."))
    assert r.status_code == 200, r.text


def test_file_locations_are_shown_to_administrators_only(client, viewer, analyst, admin):
    keys = {"database_file", "data_dir", "artifact_dir", "log_file"}
    for who in (viewer, analyst):
        d = client.get("/api/admin/diagnostics", headers=who).json()
        assert d["schema_version"] and not keys & set(d)
    assert keys <= set(client.get("/api/admin/diagnostics", headers=admin).json())


def test_approval_is_refused_when_the_content_changed_after_submission(client, analyst, officer, state, showcase_gid):
    """Someone with database access edits a memo or an investigation while it waits for review."""
    from undercurrent import db

    gid = _other_group(state, showcase_gid)
    case = client.post("/api/cases", headers=analyst, json=dict(group_id=gid)).json()["id"]
    client.post(f"/api/cases/{case}/draft", headers=analyst, json=dict(mode="deterministic"))
    assert client.post(f"/api/cases/{case}/submit", headers=analyst, json=dict(override_comment="Checked by hand against the package.")).status_code == 200
    inv = client.post("/api/investigations", headers=analyst, json=dict(subject_type="group", subject_id=str(gid), purpose="monitoring")).json()
    for q in inv["findings"]:
        if q["kind"] == "question":
            client.patch(f"/api/investigations/{inv['id']}/findings/{q['id']}", headers=analyst, json=dict(status="answered", answer="Not relevant here."))
    client.patch(f"/api/investigations/{inv['id']}", headers=analyst, json=dict(conclusion="No change to the rating; keep on the regular cycle. Questions pending are minor.", risk_rating="low",
                                                                              risk_rationale="Leverage and headroom are stable."))
    sent = client.post(f"/api/investigations/{inv['id']}/submit", headers=analyst)
    assert sent.status_code == 200, sent.text

    def alter(suffix: str | None) -> None:
        with db.session_scope() as s:
            memo = s.query(db.Memo).filter_by(case_id=case).order_by(db.Memo.version.desc()).first()
            row = s.get(db.Investigation, inv["id"])
            base = memo.content["headline"].split(" [altered]")[0]
            memo.content = dict(memo.content, headline=base + (suffix or ""))
            row.conclusion = row.conclusion.split(" [altered]")[0] + (suffix or "")

    alter(" [altered]")
    r = client.post(f"/api/cases/{case}/decision", headers=officer, json=dict(decision="approve", comment="Agreed."))
    assert r.status_code == 409 and "changed after submission" in r.json()["detail"]
    r = client.post(f"/api/investigations/{inv['id']}/review", headers=officer, json=dict(decision="approve", comment="Agreed."))
    assert r.status_code == 409 and "differs from what was submitted" in r.json()["detail"]
    # returning it stays possible, otherwise the work could never leave review
    r = client.post(f"/api/investigations/{inv['id']}/review", headers=officer, json=dict(decision="return", comment="The text is not what you sent."))
    assert r.status_code == 200 and r.json()["review_status"] == "returned"
    alter(None)
    r = client.post(f"/api/cases/{case}/decision", headers=officer, json=dict(decision="approve", comment="Agreed."))
    assert r.status_code == 200 and r.json()["status"] == "approved"


def test_results_of_an_older_engine_are_recognised_and_not_shown_as_current(client, analyst, state):
    """A database upgraded from v0.2 brings stored losses in the old format."""
    kept, loss = state.evaluation, state._loss
    old = {k: v for k, v in kept["portfolio_baseline"].items() if k != "params"}
    old["with_contagion"] = {k: v for k, v in old["with_contagion"].items() if k != "el_se"}
    try:
        state.evaluation, state._loss = dict(kept, portfolio_baseline=old), None
        assert client.get("/api/meta", headers=analyst).json()["analytics_stale"] is True
        assert client.get("/api/models", headers=analyst).json()["outdated"] is True
        r = client.get("/api/portfolio/summary", headers=analyst)
        assert r.status_code == 200, r.text
        assert state.loss_baseline()["with_contagion"]["el_se"] > 0
    finally:
        state.evaluation, state._loss = kept, loss
    assert client.get("/api/models", headers=analyst).json()["outdated"] is False


def test_the_two_workspaces_share_no_company(client, analyst):
    """Every borrower, fund and sponsor of the sandbox against every company in the stored SEC filings."""
    from sqlalchemy import select

    from undercurrent import db
    with db.session_scope() as s:
        invented = {n.casefold() for m in (db.Entity, db.ObligorGroup) for n in s.execute(select(m.name)).scalars()}
    known = set()
    for period in [p["period"] for p in client.get("/api/real/context").json()["periods"]]:
        known |= {r["name"].casefold() for r in client.get("/api/real/positions", params={"period": period}).json()["rows"]}
    assert len(invented) > 300 and len(known) > 150
    assert not known & invented
    name = client.get("/api/signals/queue", headers=analyst).json()["rows"][0]["name"]
    assert client.get("/api/real/exposure", params={"issuer": name}).status_code == 404  # an error, never the sandbox's record
