"""The deterministic claim verifier: sign, unit, date, name, direction, wording and omitted disagreements."""

from __future__ import annotations

import copy

import pytest

from undercurrent.ai.copilot import answer
from undercurrent.ai.evidence import build_evidence, find_conflicts
from undercurrent.ai.memo import compose_deterministic
from undercurrent.ai.verify import (
    extract_dates,
    extract_numbers,
    pack_corpus,
    unknown_names,
    verify_claim,
    verify_memo,
)

EV = {
    "E1": dict(id="E1", label="Covenant headroom", value=-0.12, unit="%", display="-12.0%", period="2026Q2", source={}),
    "E2": dict(id="E2", label="Our direct exposure (EAD)", value=169.2155, unit="USD m", display="169.2m", period="2026Q3", source={}),
    "E3": dict(id="E3", label="Net leverage (adjusted EBITDA)", value=5.2, unit="x", display="5.20x", period="2026Q3", source={}),
    "E4": dict(id="E4", label="Net leverage (adjusted EBITDA), year ago", value=6.1, unit="x", display="6.10x", period="2025Q3", source={}),
    "E5": dict(id="E5", label="Event 2026-05-14: covenant waiver", value="Reset of +0.75x agreed with Alder Bank", unit="text", display="Reset of +0.75x agreed with Alder Bank", period="2026Q2", source={}),
}


def status(text: str, typ: str, *cites: str, corpus=None) -> str:
    return verify_claim(dict(text=text, type=typ, evidence=list(cites)), EV, corpus)["status"]


def test_sign_must_agree():
    assert status("Headroom is \u221212.0%.", "calculated", "E1") == "verified"
    assert status("Headroom is -12.0%.", "calculated", "E1") == "verified"
    assert status("Leverage is 12.0% below the covenant requirement.", "calculated", "E1") == "verified"
    assert status("Headroom is 12.0%.", "calculated", "E1") == "unsupported"
    assert status("Exposure is \u2212169.2m.", "calculated", "E2") == "unsupported"


def test_unit_must_agree():
    assert status("Exposure is 169.2m.", "calculated", "E2") == "verified"
    assert status("Exposure is 0.17bn.", "calculated", "E2") == "verified"
    assert status("Exposure is 169.2 million.", "calculated", "E2") == "verified"
    assert status("Leverage is 169.2x.", "calculated", "E2") == "unsupported"
    assert status("Exposure is 5.2%.", "calculated", "E3") == "unsupported"


def test_part_of_a_number_is_not_a_match():
    assert status("Exposure is 69.2m.", "calculated", "E2") == "unsupported"
    assert status("The reset was 0.75x.", "observed", "E5") == "verified"
    assert status("The reset was 0.5x.", "observed", "E5") == "unsupported"


def test_dates_must_come_from_the_evidence():
    assert extract_dates("From Q3 2025 and 2026q3, filed 2026-05-14") == ["2026-05-14", "2025Q3", "2026Q3"]
    assert status("The waiver was agreed on 2026-05-14.", "observed", "E5") == "verified"
    assert status("The waiver was agreed on 2026-05-15.", "observed", "E5") == "unsupported"
    assert status("Exposure in 2025Q3 was 169.2m.", "calculated", "E2") == "miscited"


def test_unknown_organisations_are_caught():
    corpus = pack_corpus(dict(items=list(EV.values()), context=dict(name="Varrow Motion Systems")))
    assert unknown_names("The waiver was agreed with Alder Bank.", corpus) == []
    assert unknown_names("Varrow Motion Systems agreed it.", corpus) == []
    assert unknown_names("A loan from Northgate Capital is missing.", corpus) == ["Northgate Capital"]
    assert status("The waiver of 0.75x was agreed with Northgate Capital.", "observed", "E5", corpus=corpus) == "unknown_name"
    assert status("Northgate Capital might be involved.", "hypothesis", "E5", corpus=corpus) in ("warning", "verified")


def test_direction_must_match_the_cited_pair():
    assert status("Leverage is 5.20x, down from 6.10x.", "calculated", "E3", "E4") == "verified"
    assert status("Leverage is 5.20x, up from 6.10x.", "calculated", "E3", "E4") == "contradiction"


def test_speculation_cannot_be_typed_as_fact():
    assert status("The borrower may be hiding debt.", "observed", "E5") == "mislabelled"
    assert status("The borrower may be hiding debt.", "hypothesis", "E5") == "verified"


def test_units_in_words_and_structural_numbers():
    assert [(n["value"], n["unit"]) for n in extract_numbers("12.5 per cent, 3 billion and 7 borrowers, Tier 1, F12-citations [E12]")][:2] == [(12.5, "%"), (3.0, "bn")]


def test_disagreeing_evidence_is_listed_and_omissions_are_reported(state, showcase_gid):
    pack = build_evidence(state, showcase_gid)
    keys = {c["key"] for c in pack["conflicts"]}
    assert "unreported_debt" in keys
    memo = compose_deterministic(pack)
    assert any(s["key"] == "contradictions" for s in memo["sections"])
    v = verify_memo(memo, pack)
    assert v["conflicts"] == len(pack["conflicts"]) and v["conflicts_omitted"] == []
    silent = copy.deepcopy(memo)
    silent["sections"] = [dict(key="summary", heading="Summary", claims=[dict(text="All is well.", type="inference", evidence=[])])]
    silent["recommendation"]["evidence"] = []
    assert len(verify_memo(silent, pack)["conflicts_omitted"]) == len(pack["conflicts"])


def test_conflict_rules_by_hand():
    items = [dict(id="E1", value=100.0, display="100.0m"), dict(id="E2", value=97.0, display="97.0m"), dict(id="E3", value=0.02, display="2.0%")]
    ids = dict(debt="E1", sched="E2", pd="E3")
    sig = [dict(code="COVENANT_BREACH", severity="critical")]
    assert [c["key"] for c in find_conflicts(items, ids, sig)] == ["debt_totals", "model_vs_signals"]
    items[1]["value"] = 99.0
    assert find_conflicts(items, ids, []) == []


def test_every_drafted_memo_passes_its_own_verification(state):
    """The composer writes only what the evidence says, for strong and weak companies alike."""
    gids = [q["group_id"] for q in state.queue[:40]] + [q["group_id"] for q in state.queue[-15:]]
    for g in gids:
        pack = build_evidence(state, g)
        v = verify_memo(compose_deterministic(pack), pack)
        bad = [r for r in v["results"] if r["status"] not in ("verified", "warning")]
        assert not bad and not v["conflicts_omitted"], (g, bad[:2], v["conflicts_omitted"][:1])


@pytest.mark.parametrize("question", ["Why is this flagged?", "How much is our exposure?", "What do the source records say?", "What should I ask next?", "What happens under a severe stress?",
                                      "Compare with a year ago", "Is there hidden leverage?", "What information is missing?"])
def test_answers_about_companies_are_grounded(state, question):
    for q in state.queue[:12]:
        a = answer(state, question, dict(group_id=q["group_id"]))
        assert a["verification"]["verified"], (q["group_id"], a["verification"], a["answer"][:600])


@pytest.mark.parametrize("question,intent", [("How do our records reconcile?", "records"), ("Compare the stress scenarios", "scenario"), ("What tokenised assets do we hold?", "cross_market"), ("Where are we concentrated?", "portfolio")])
def test_portfolio_answers_are_checked_against_the_service_output(state, question, intent):
    a = answer(state, question, {})
    assert a["intent"] == intent and a["verification"]["verified"], (a["verification"], a["answer"][:500])
