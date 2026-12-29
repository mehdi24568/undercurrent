"""The application over HTTP: explicit about its sources, honest when something is missing, closed to other websites."""

from __future__ import annotations

import time

import pytest

from undercurrent.config import get_settings

BOOK = "1552198"
CSV = b"Borrower,Type,Maturity,Cost,Fair value\r\nAlder Tools LLC,First lien term loan,2029-06-30,100,99\r\nBirch Foods Inc.,Second lien,2028-01-31,50,30\r\nTotal,,,150,129\r\n"


def get(web, path, **params):
    r = web.get(f"/api/portfolios/{BOOK}/{path}", params={k: v for k, v in params.items() if v is not None})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_first_start_opens_with_one_real_portfolio(web):
    s = web.get("/api/state").json()
    p = next(p for p in s["portfolios"] if p["id"] == BOOK)
    assert p["kind"] == "sec" and p["positions"] > 100 and p["periods"] == 17 and p["reconciled"]["ok"] and s["online"] is False and s["library"]["lenders"] > 150
    c = get(web, "context")
    assert c["filer"]["name"].upper() == "WHITEHORSE FINANCE, INC." and c["filer"]["lei"] == "5493006LP9COIV2ZIB05" and c["studied"] and c["kind"] == "sec"
    assert len(c["periods"]) == 17 and [len(p["versions"]) for p in c["periods"] if p["period"] == "2024-12-31"] == [2]


def test_every_view_answers(web):
    p = get(web, "portfolio")
    r = p["reconciled"]
    assert p["figures"]["investments"]["value"] == 569_073_000 and (r["ok"], r["agree"], r["of"], r["open"], r["original"], r["gap"]) == (True, 4, 4, [], "outstanding", 0)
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
    assert get(web, "search", q="infotree")[0]["held"]


def test_missing_things_are_errors_with_a_reason(web):
    for path, params, code, words in (("portfolio", {"period": "2019-12-31"}, 404, "No filing for 2019-12-31"), ("exposure", {"issuer": "nobody"}, 404, "not in the stored filings"), ("positions/999999999", {}, 404, "No such position"),
                                      ("portfolio", {"known": "2020-01-01"}, 404, "had been published by 2020-01-01"), ("portfolio", {"known": "yesterday"}, 422, "must be a date"), ("relationships", {"focus": "x"}, 404, "not in the stored filings")):
        r = web.get(f"/api/portfolios/{BOOK}/{path}", params=params)
        assert r.status_code == code and words in r.json()["detail"], (path, r.text)
    for path in ("portfolios/42/context", "portfolios/..%2Fworkspace/context", "portfolios/UPPER/context", "tables/none", "jobs/none", "borrowers/none", "real/portfolio", "ledger"):
        assert web.get(f"/api/{path}").status_code == 404, path


def test_scenarios_are_arithmetic_on_stated_assumptions(web):
    r = web.post(f"/api/portfolios/{BOOK}/scenario", json={"markdown": {"first_lien": 0.1}, "rate_shift": -0.01})
    assert r.status_code == 200 and r.json()["result"]["change"]["value"] < 0 and r.json()["result"]["change"]["kind"] == "modelled"
    for bad in ({"markdown": {"first_lien": 2}}, {"markdown": {"bonds": 0.1}}, {"rate_shift": 1}, {"due_before": "soon"}):
        assert web.post(f"/api/portfolios/{BOOK}/scenario", json=bad).status_code == 422, bad


CHANGES = [("post", "portfolios", {"cik": "1"}), ("delete", f"portfolios/{BOOK}", None), ("post", f"portfolios/{BOOK}/refresh", {}), ("post", f"portfolios/{BOOK}/filings/x/check", None), ("post", "lenders/update", None), ("post", "files/link", {"url": "https://example.org/x.csv"}),
           ("post", "files/commit", {"file": "0" * 64, "destination": "table"}), ("post", "tables/x/refresh", None), ("delete", "tables/x", None), ("post", "markets/refresh", None), ("put", "markets/live/watch", {"tickers": []}), ("post", "markets/onchain", None), ("put", "settings", {"markets_auto": False})]


@pytest.mark.parametrize(("method", "path", "body"), CHANGES)
def test_another_website_cannot_start_an_action(web, method, path, body):
    r = web.request(method, f"/api/{path}", json=body, headers={"X-Undercurrent": ""})
    assert r.status_code == 403 and "from the application" in r.json()["detail"]


def test_no_action_was_left_out_of_that_list(web):
    guarded = {(m.upper(), path) for path, ways in web.app.openapi()["paths"].items() for m in ways if m in ("post", "put", "delete", "patch")}
    harmless = {("POST", "/api/portfolios/{pid}/scenario"), ("POST", "/api/files/look"), ("POST", "/api/tables/{tid}/rows"), ("POST", "/api/tables/{tid}/group"), ("POST", "/api/tables/{tid}/series")}  # these read and calculate
    assert len(guarded - harmless) == len(CHANGES) + 1  # and the upload, which is a form


def test_reading_from_the_sec_needs_the_network_and_a_contact(web):
    r = web.post(f"/api/portfolios/{BOOK}/refresh", json={})
    assert r.status_code == 502 and "offline" in r.json()["detail"] and get(web, "context")["can_refresh"] is False
    from undercurrent.api import deps
    from undercurrent.config import Settings
    on = Settings(UC_DATA_DIR=get_settings().data_dir, UC_ONLINE=True)
    web.app.dependency_overrides[deps.settings_dep] = lambda: on
    try:
        r = web.post(f"/api/portfolios/{BOOK}/refresh", json={})
        assert r.status_code == 409 and "Settings" in r.json()["detail"]
        assert web.put("/api/settings", json={"sec_contact": "nobody"}).status_code == 422 and web.put("/api/settings", json={"sec_contact": "a\nHost: x b@example.org"}).status_code == 422
        assert web.put("/api/settings", json={"sec_contact": "Test suite test@example.org"}).json()["sec_contact"] == "Test suite test@example.org"
        r = web.post(f"/api/portfolios/{BOOK}/refresh", json={})  # accepted; it then fails, because tests have no network
        assert r.status_code == 202
        for _ in range(200):
            j = web.get(f"/api/jobs/{r.json()['id']}").json()
            if j["status"] != "running":
                break
            time.sleep(0.1)
        assert j["status"] == "failed" and "Could not read" in j["error"] and get(web, "sources")["refreshes"][0]["status"] == "failed" and get(web, "portfolio")["figures"]["investments"]["value"] == 569_073_000
    finally:
        web.app.dependency_overrides.clear()
        web.put("/api/settings", json={"sec_contact": ""})


def test_a_lender_is_found_opened_and_removed(web):
    rows = web.get("/api/lenders").json()["rows"]
    x = next(r for r in rows if not r["open"] and r["positions"] < 200)
    assert not any(k in x for k in ("lines", "facts")) and any(h["kind"] == "lender" and h["id"] == x["cik"] for h in web.get("/api/search", params={"q": x["short"]}).json()["results"])
    assert web.post("/api/portfolios", json={"cik": x["cik"]}).status_code == 201 and web.get(f"/api/portfolios/{x['cik']}/portfolio").status_code == 200
    assert next(r for r in web.get("/api/lenders").json()["rows"] if r["cik"] == x["cik"])["open"]
    assert web.delete(f"/api/portfolios/{x['cik']}").status_code == 200 and web.get(f"/api/portfolios/{x['cik']}/portfolio").status_code == 404
    assert web.post("/api/portfolios", json={"cik": "99999999"}).status_code == 404 and web.post("/api/portfolios", json={"cik": "../x"}).status_code == 422


def test_a_file_goes_from_upload_to_analysis(web):
    f = web.post("/api/files", files={"file": ("loans.csv", CSV)}).json()
    seen = web.post("/api/files/look", json={"file": f["file"], "sheet": f["best"]}).json()
    assert seen["destination"] == "portfolio" and seen["roles"]["company"] == 0
    body = dict(file=f["file"], sheet=0, reading={"header": seen["header"]}, destination="portfolio", roles=seen["roles"], name="My loans", currency="EUR", as_of="2026-09-30")
    r = web.post("/api/files/commit", json=body)
    assert r.status_code == 201, r.text
    pid = r.json()["portfolio"]["id"]
    assert pid == "f-my-loans" and r.json()["checks"][0]["status"] == "agrees"
    for path in ("context", "portfolio", "positions", "exposures", "relationships", "changes", "timeline", "sources"):
        assert web.get(f"/api/portfolios/{pid}/{path}").status_code == 200, path
    assert web.get(f"/api/portfolios/{pid}/context").json()["currency"] == "EUR"
    assert web.post(f"/api/portfolios/{pid}/scenario", json={"markdown": {"first_lien": 0.5}}).json()["result"]["change"]["value"] == pytest.approx(-49.5)
    r = web.post("/api/files/commit", json=body | {"destination": "table", "name": "Same as a table"})
    tid = r.json()["table"]["id"]
    assert web.post(f"/api/tables/{tid}/rows", json={}).json()["total"] == 3 and web.get(f"/api/tables/{tid}").json()["source"]["name"] == "loans.csv"
    assert [a["kind"] for a in web.get("/api/activity").json()["rows"]][:2] == ["added", "added"]
    assert web.delete(f"/api/tables/{tid}").status_code == 200 and web.delete(f"/api/portfolios/{pid}").status_code == 200


def test_what_cannot_be_imported_is_refused_with_a_reason(web):
    r = web.post("/api/files", files={"file": ("a.pdf", b"%PDF-1.4")})
    assert r.status_code == 422 and "a PDF" in r.json()["detail"]
    assert web.post("/api/files/look", json={"file": "0" * 64}).status_code == 422 and web.post("/api/files/look", json={"file": "../../x"}).status_code == 422
    assert "offline" in web.post("/api/files/link", json={"url": "https://example.org/x.csv"}).json()["detail"]


def test_an_upload_over_the_limit_is_refused(web, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    r = web.post("/api/files", files={"file": ("a.csv", b"a,b\n1,2\n")})
    assert r.status_code == 413 and "limit" in r.json()["detail"]


def test_markets_say_so_when_nothing_was_read_yet(web):
    o = web.get("/api/markets").json()
    assert o["checked"] is None and all("value" not in x and x["status"] == "never" for x in o["series"]) and o["online"] is False
    assert web.get("/api/markets/members").json()["rows"] == [] and web.get("/api/markets/curve").json()["curves"] == [] and web.get("/api/markets/since", params={"day": "2026-09-30"}).json()["rows"] == []
    assert web.get("/api/markets/live").status_code == 502 and web.post("/api/markets/refresh").status_code == 409


# ------------------------------------------------------------------------------------ who may talk to the server
def test_security_headers(web):
    h = web.get("/api/health").headers
    assert "default-src 'self'" in h["content-security-policy"] and h["x-frame-options"] == "DENY" and h["x-content-type-options"] == "nosniff" and h["cache-control"] == "no-store"


def test_a_foreign_name_for_this_computer_is_refused(web):
    r = web.get("/api/state", headers={"host": "attacker.example"})
    assert r.status_code == 403 and "only on this computer" in r.json()["detail"]
    assert web.get("/api/state", headers={"host": "127.0.0.1:8000"}).status_code == 200 and web.get("/api/state", headers={"host": "localhost:5173"}).status_code == 200


@pytest.fixture
def server(monkeypatch):
    """The application as a server that others can reach, with settings of its own."""
    from fastapi.testclient import TestClient

    from undercurrent.api import app as module
    from undercurrent.config import Settings

    def make(**env):
        monkeypatch.setattr(module, "get_settings", lambda: Settings(UC_DATA_DIR=get_settings().data_dir, UC_ONLINE=False, UC_HOST="0.0.0.0", **env))  # noqa: S104 - the setting under test
        return TestClient(module.create_app(), follow_redirects=False)
    return make


def test_the_access_key_opens_the_server_once_and_leaves_the_address(server):
    c = server(UC_ACCESS_KEY="a long key")
    assert c.get("/api/state").status_code == 403 and c.get("/api/state?key=wrong").status_code == 403 and c.get("/api/health").status_code == 200
    r = c.get("/markets?key=a long key")
    assert r.status_code == 303 and r.headers["location"] == "/markets" and "HttpOnly" in r.headers["set-cookie"] and "samesite=strict" in r.headers["set-cookie"].lower() and "a long key" not in r.headers["set-cookie"]
    assert c.get("/api/health").status_code == 200 and c.get("/openapi.json").status_code == 200


def test_the_desktop_server_answers_only_its_own_window(server):
    c = server(UC_DESKTOP_TOKEN="token-of-this-session")
    assert c.get("/api/health").status_code == 403 and c.get("/api/health", headers={"x-uc-desktop": "x"}).status_code == 403
    assert c.get("/api/health", headers={"x-uc-desktop": "token-of-this-session"}).status_code == 200
