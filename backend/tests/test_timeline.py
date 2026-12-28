"""The deterioration timeline: order, dates, the three kinds of evidence, the frozen model and restatements."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from undercurrent import db
from undercurrent.analytics.book import period_end
from undercurrent.services import storage, timeline, uploads


def _when(e: dict) -> str:
    return e["happened_on"] or e["reported_on"] or e["known_on"]


@pytest.fixture(scope="module")
def showcase(client_as, showcase_gid):
    return client_as("viewer").get(f"/api/groups/{showcase_gid}/timeline").json()


def test_entries_are_in_order_and_dates_are_consistent(state):
    with db.session_scope() as s:
        for gid in state.exposures.index[:150]:
            d = timeline.build(s, state, int(gid))
            assert [_when(e) for e in d["events"]] == sorted(_when(e) for e in d["events"])
            assert len({e["id"] for e in d["events"]}) == len(d["events"]), d["name"]
            for e in d["events"]:
                assert e["kind"] in ("observed", "calculated", "model")
                if e["reported_on"] and e["known_on"]:
                    assert e["reported_on"] <= e["known_on"], (d["name"], e)  # nothing is used before it arrives
                if e["happened_on"] and e["reported_on"]:
                    assert e["happened_on"] <= e["reported_on"], (d["name"], e)
                assert not e["known_on"] or e["known_on"] <= state.book.knowledge_date


def test_reporting_period_and_receipt_match_the_accounts(state, showcase, showcase_gid):
    st = state.book.statements[state.book.statements["group_id"] == showcase_gid].set_index("period")
    assert showcase["receipts"]
    for r in showcase["receipts"]:
        assert r["period_end"] == period_end(r["period"]) and r["received_on"] == st.at[r["period"], "received_date"] and r["days"] > 0
    ebitda = next(x for x in showcase["series"] if x["key"] == "ebitda")
    assert ebitda["kind"] == "observed"
    for p in ebitda["points"]:
        assert p["value"] == pytest.approx(st.at[p["period"], "ebitda"]) and p["known_on"] == st.at[p["period"], "received_date"]


def test_every_series_has_one_kind_and_the_right_one(showcase):
    kinds = {x["key"]: x["kind"] for x in showcase["series"]}
    assert {kinds[k] for k in ("ebitda", "cash", "total_debt", "mark_min")} == {"observed"}
    assert {kinds[k] for k in ("leverage", "interest_cover", "headroom")} == {"calculated"}
    assert {kinds[k] for k in ("pd_then", "pd_now")} == {"model"}
    now = next(x for x in showcase["series"] if x["key"] == "pd_now")
    assert "not what was known then" in now["note"]


def test_a_prediction_is_never_called_an_outcome(showcase):
    model = [e for e in showcase["events"] if e["kind"] == "model"]
    assert model and all(e["category"] in ("prediction", "signal") for e in model)
    assert all("not an outcome" in e["detail"] for e in model if e["category"] == "prediction")
    assert showcase["prediction"]["horizon_ends"] > showcase["knowledge_date"] and "outcome is not known" in showcase["prediction"]["note"]
    assert showcase["detection"]["outcome"] is None


def test_detection_uses_the_model_that_never_saw_the_period(state, showcase, showcase_gid):
    det, frozen = showcase["detection"], state.frozen
    assert frozen["trained_to"] < frozen["valid_from"] <= det["starts"]["period"]
    for c in det["crossings"]:
        assert c["value"] == frozen["scores"][(showcase_gid, c["period"])] >= c["level"]
    scores = [v for (g, _), v in frozen["scores"].items() if g == showcase_gid]
    assert det["peak"]["value"] == max(scores)
    for e in showcase["events"]:
        if e["category"] == "prediction":
            assert e["based_on"] and e["based_on_received"] <= e["known_on"]  # the accounts it rests on had arrived


def test_without_frozen_scores_the_question_is_left_open(state, showcase_gid, monkeypatch):
    monkeypatch.setattr(state, "frozen", None)
    with db.session_scope() as s:
        d = timeline.build(s, state, showcase_gid)
    assert d["detection"]["available"] is False and d["detection"]["reason"]
    assert "pd_then" not in {x["key"] for x in d["series"]} and not [e for e in d["events"] if e["category"] == "prediction"]


def test_every_entry_can_be_traced(client_as, showcase):
    c = client_as("viewer")
    assert all(e["evidence"] for e in showcase["events"])
    docs = {ev["source_document_id"] for e in showcase["events"] for ev in e["evidence"] if ev.get("source_document_id")}
    assert docs and all(c.get(f"/api/source-documents/{d}").status_code == 200 for d in docs)


def test_recorded_events_show_the_date_of_the_source(state):
    ev = state.book.events
    gid = int(ev[ev["event_type"] == "default"].sort_values("event_date").iloc[-1]["group_id"])
    with db.session_scope() as s:
        d = timeline.build(s, state, gid, 16)
    e = next(x for x in d["events"] if x.get("event_type") == "default")
    assert e["happened_on"] == ev.loc[(ev["group_id"] == gid) & (ev["event_type"] == "default"), "event_date"].iloc[0]
    assert e["reported_on"] is None and "not the day it was reported" in e["date_note"]
    assert d["detection"]["outcome"]["on"] == e["happened_on"] and d["prediction"] is None


def test_a_restatement_keeps_both_versions_and_a_reset_brings_the_first_one_back(state, showcase_gid):
    csv = "line_item,value\nRevenue,{r}\nEBITDA,{e}\nAdjusted EBITDA,{e}\nCash interest,20\nCash,30\nTotal Debt,1100\nCFO,15\n"
    with db.session_scope() as s:
        q = select(db.FinancialStatement).where(db.FinancialStatement.group_id == showcase_gid, db.FinancialStatement.period == "2026Q1")
        fs = s.execute(q).scalar_one()
        first, received = dict(fs.values), fs.received_date
        for e in (31.0, 27.0):
            up = uploads.preview(s, state, showcase_gid, "2026Q1", "USD m", "restated.csv", csv.format(r=300, e=e).encode(), "analyst")
            uploads.commit(s, up, "analyst", override=True)
        d = timeline.build(s, state, showcase_gid)
        re = [e for e in d["events"] if e["category"] == "restatement"]
        assert d["restatements"] == len(re) == 2
        changes = [{c["item"]: (c["before"], c["after"]) for c in e["changes"]} for e in re]
        assert changes[0]["ebitda"] == (pytest.approx(first["ebitda"]), 31.0) and changes[1]["ebitda"] == (31.0, 27.0)
        assert all(e["happened_on"] == "2026-03-31" and e["reported_on"] > "2026-03-31" and "is kept" in e["detail"] for e in re)
        assert re[0]["previously_received"] == received
        counts = storage.reset_workflow(s, "admin")
        s.expire_all()
        back = s.execute(q).scalar_one()
        assert counts["restated_statements_restored"] >= 1 and back.values == first and back.received_date == received and back.upload_id is None
        s.rollback()


def test_limits_of_the_request(client_as, showcase_gid):
    c = client_as("viewer")
    assert c.get("/api/groups/999999/timeline").status_code == 404
    assert c.get(f"/api/groups/{showcase_gid}/timeline?quarters=99").status_code == 422
    short = c.get(f"/api/groups/{showcase_gid}/timeline?quarters=4").json()
    assert len(short["periods"]) == 4 and all(_when(e) >= short["start"] for e in short["events"])
