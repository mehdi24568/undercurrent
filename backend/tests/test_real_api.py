"""The real workspace over HTTP: separate from the sandbox, explicit about its sources, and honest when something is missing."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from undercurrent.real import service


@pytest.fixture(scope="module")
def web(env):
    """No synthetic world is built here: the real workspace must not need one."""
    from undercurrent.api.app import create_app
    yield TestClient(create_app())
    service.close_stores()


def get(web, path, **params):
    r = web.get(f"/api/real/{path}", params={k: v for k, v in params.items() if v is not None})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_workspace_opens_without_the_sandbox(web):
    c = get(web, "context")
    assert c["filer"]["name"].upper() == "WHITEHORSE FINANCE, INC." and c["filer"]["lei"] == "5493006LP9COIV2ZIB05"
    assert len(c["periods"]) == 17 and [len(p["versions"]) for p in c["periods"] if p["period"] == "2024-12-31"] == [2]
    assert web.get("/api/ledger").status_code == 401  # the sandbox is not there, and nothing pretends otherwise


def test_every_view_answers(web):
    p = get(web, "portfolio")
    assert p["figures"]["investments"]["value"] == 569_073_000 and p["reconciled"] == {"ok": True, "agree": 4, "of": 4, "open": [], "original": "outstanding"}
    key = p["top"][0]["key"]
    assert get(web, "exposure", issuer=key)["total"]["value"] == pytest.approx(p["top"][0]["total"])
    rows = get(web, "positions")["rows"]
    assert len(rows) == 241 and get(web, f"positions/{rows[0]['id']}")["sources"]
    assert get(web, "exposures")["total"] == 569_073_000
    assert get(web, "relationships", focus=key)["focus"] == key
    assert get(web, "changes")["previous"]["period"] == "2026-06-30"
    assert get(web, "timeline")["events"] and get(web, "timeline", issuer=key)["events"]
    src = get(web, "sources")
    assert len(src["datasets"]) == 24 and len(src["filings"]) == 18 and src["catalogue"].startswith("https://www.sec.gov/")
    lib = get(web, "library")
    assert len(lib) > 150 and [x["name"] for x in lib if x["imported"]] == ["WHITEHORSE FINANCE, INC."] and not any("fair_value" in x or "total" in x for x in lib)
    assert get(web, "search", q="infotree")[0]["held"]


def test_no_fictional_company_appears(web):
    text = " ".join(web.get(f"/api/real/{x}").text for x in ("context", "portfolio", "positions", "exposures", "relationships", "changes", "timeline", "sources"))
    for name in ("Halvane", "Varrow", "Rowan Ellery", "synthetic", "Synthetic"):
        assert name not in text


def test_missing_things_are_errors_with_a_reason(web):
    for path, params, code, words in (("portfolio", {"period": "2019-12-31"}, 404, "No filing for 2019-12-31"), ("exposure", {"issuer": "nobody"}, 404, "not in the stored filings"), ("positions/999999999", {}, 404, "No such position"),
                                      ("portfolio", {"known": "2020-01-01"}, 404, "had been published by 2020-01-01"), ("portfolio", {"known": "yesterday"}, 422, "must be a date"), ("relationships", {"focus": "x"}, 404, "not in the stored filings")):
        r = web.get(f"/api/real/{path}", params=params)
        assert r.status_code == code and words in r.json()["detail"], (path, r.text)


def test_no_record_no_figures(web, tmp_path, monkeypatch):
    """Without stored filings the workspace reports an error. It never falls back to sandbox data."""
    from undercurrent.api import routes_real
    from undercurrent.config import Settings
    monkeypatch.setattr(service, "SNAPSHOT", tmp_path / "none.zip")
    monkeypatch.setattr(routes_real, "get_settings", lambda: Settings(UC_DATA_DIR=tmp_path))
    for path in ("context", "portfolio", "positions"):
        r = web.get(f"/api/real/{path}")
        assert r.status_code == 404 and r.json()["detail"] == "No filing of this company is stored"


def test_known_on_travels_through_the_views(web):
    assert get(web, "context", known="2025-01-31")["latest"]["period"] == "2026-09-30"  # what is stored
    assert get(web, "context", known="2025-01-31")["periods"][0]["period"] == "2024-09-30"  # what could be known
    assert get(web, "portfolio", known="2025-01-31")["filing"]["period"] == "2024-09-30"
    assert get(web, "timeline", known="2025-01-31")["events"][0]["available"] < "2025-02"


def test_a_scenario_states_baseline_assumption_result_and_limits(web):
    r = web.post("/api/real/scenario", json={"markdown": {"first_lien": 0.1}, "rate_shift": -0.01})
    x = r.json()
    assert r.status_code == 200 and x["baseline"]["investments"]["kind"] == "calculated" and x["result"]["investments"]["kind"] == "modelled"
    assert x["result"]["investments"]["value"] < x["baseline"]["investments"]["value"] == 569_073_000 and x["limits"] and x["contributors"] and x["income"]["change"]["value"] < 0
    for bad in ({"markdown": {"nonsense": 0.1}}, {"markdown": {"first_lien": 1.4}}, {"rate_shift": 0.5}, {"industry_markdown": -1}, {"due_before": "soon"}):
        assert web.post("/api/real/scenario", json=bad).status_code == 422, bad


def test_refreshing_needs_a_declared_contact_and_the_application(web):
    assert web.post("/api/real/refresh").status_code == 403
    r = web.post("/api/real/refresh", headers={"X-Undercurrent": "1"})
    assert r.status_code == 409 and "SEC_USER_AGENT" in r.json()["detail"]
    c = get(web, "context")
    assert not c["can_refresh"] and "SEC_USER_AGENT" in c["refresh_note"] and c["last_refresh"] is None


def test_a_source_failure_is_reported_with_the_state_of_the_records(web, monkeypatch):
    from undercurrent.real.sec import SourceError
    monkeypatch.setattr(service, "refresh", lambda *a, **k: (_ for _ in ()).throw(SourceError("Could not read x after 4 attempts.")))
    r = web.post("/api/real/refresh", headers={"X-Undercurrent": "1"})
    assert r.status_code == 502 and r.json()["detail"] == "Could not read x after 4 attempts. The stored records are unchanged."


def test_password_mode_protects_the_real_workspace_too(web, env):
    from undercurrent.api import deps
    web.app.dependency_overrides[deps.settings_dep] = lambda: env.model_copy(update={"auth_mode": "password"})
    try:
        assert web.get("/api/real/portfolio").status_code == 401
        assert web.post("/api/real/refresh", headers={"X-Undercurrent": "1"}).status_code == 401
    finally:
        web.app.dependency_overrides.clear()


def test_real_and_synthetic_records_live_in_separate_files(web, env):
    import sqlite3
    get(web, "context")
    con = sqlite3.connect(f"file:{(env.data_dir / 'real.db').as_posix()}?mode=ro", uri=True)
    tables = {n for n, in con.execute("select name from sqlite_master where type='table'")}
    con.close()
    from undercurrent import db
    assert "position" in tables and not tables & {t.name for t in db.Base.metadata.sorted_tables}
