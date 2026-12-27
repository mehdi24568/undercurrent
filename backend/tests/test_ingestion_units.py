"""Pure unit tests: spreading, validation, entity normalisation and matching, security primitives."""

from __future__ import annotations

import numpy as np
import pytest

from undercurrent.entities.resolution import (
    EntityResolver,
    MasterRecord,
    Resolution,
    build_training_pairs,
    evaluate,
    normalize,
)
from undercurrent.ingest.spreading import map_label, spread_package
from undercurrent.ingest.validation import check_statement, detect_unit_errors
from undercurrent.synth.world import LABEL_STYLES, LINE_ITEMS


@pytest.mark.parametrize("style", list(LABEL_STYLES))
def test_every_generator_label_style_maps_to_its_canonical_item(style):
    for item, label in zip(LINE_ITEMS, LABEL_STYLES[style], strict=True):
        m = map_label(label)
        assert m.item == item, f"{style}: {label!r} -> {m.item} (expected {item})"


def test_fuzzy_mapping_and_unmapped_labels():
    assert map_label("Accounts Receivable (net)").item == "receivables"
    assert map_label("Total Borrowings").item == "total_debt"
    assert map_label("Weather on the day").item is None


def test_spread_package_scales_thousands_and_reports_missing_items():
    values, mapping, issues = spread_package([("Net sales", 125_000.0), ("EBITDA", 20_000.0)], "USD k")
    assert values["revenue"] == pytest.approx(125.0)
    assert values["ebitda"] == pytest.approx(20.0)
    missing = {i["item"] for i in issues if i["issue_type"] == "missing_item"}
    assert {"cash", "total_debt", "adjusted_ebitda"} <= missing


def test_identity_checks_catch_inconsistent_statements():
    good = dict(revenue=100.0, cogs=60.0, gross_profit=40.0, ebitda=15.0, d_and_a=4.0, ebit=11.0, ebitda_addbacks=2.0,
                adjusted_ebitda=17.0, payables=10.0, total_debt=50.0, other_liabilities=5.0, equity=35.0, total_assets=100.0)
    assert check_statement(good) == []
    bad = dict(good, gross_profit=55.0)
    assert [i["item"] for i in check_statement(bad)] == ["gross_profit"]
    assert any(i["issue_type"] == "sign_error" for i in check_statement(dict(good, total_debt=-1.0)))


def test_unit_error_detection_finds_isolated_thousand_fold_slip():
    series = {"revenue": [100.0, 102.0, 101_500.0, 104.0, 105.0], "cash": [10.0, 11.0, 12.0, 13.0, 14.0]}
    hits = detect_unit_errors(series)
    assert hits == [(2, "revenue", 1e-3)]


def test_normalisation_handles_legal_forms_abbreviations_and_case():
    a = normalize("VARROW MOTION SYS., Inc.")
    b = normalize("Varrow Motion Systems Incorporated")
    assert a.core == b.core == "varrow motion sys"
    assert a.form == b.form == "inc"
    assert normalize("Rheinmark Bank A.G.").form == "ag"


@pytest.fixture(scope="module")
def resolver():
    X, y = build_training_pairs(7, n_entities=400)
    er = EntityResolver().fit(X, y)
    er.set_index([
        MasterRecord("R1", "Varrow Motion Systems Inc.", "US", "operating"),
        MasterRecord("R2", "Varrow Holdings Inc.", "US", "holding"),
        MasterRecord("R3", "Varrow Receivables Funding LLC", "US", "spv"),
        MasterRecord("R4", "Calder Foods Ltd", "GB", "operating"),
        MasterRecord("R5", "Calder Food Services Ltd", "GB", "operating"),
    ])
    return er


def test_resolver_links_noisy_variants(resolver):
    r = resolver.resolve("VARROW MOTIONSYS INC", country="US")
    assert r.ref == "R1" and r.status in ("auto", "review")
    assert resolver.resolve("Varrow Receivables Funding, L.L.C.").ref == "R3"


def test_resolver_distinguishes_hard_negatives(resolver):
    assert resolver.resolve("Varrow Holdings, Incorporated").ref == "R2"
    r = resolver.resolve("Calder Foods Limited", country="GB")
    assert r.ref == "R4"
    assert r.candidates[0]["reasons"], "decisions must carry explanations"


def test_registration_number_links_when_the_name_agrees(resolver):
    r = resolver.resolve("Calder Food Svcs", registration_no="R5")
    assert r.ref == "R5" and r.method == "registration_no" and r.status == "auto" and r.confidence == 1.0


def test_registration_number_that_contradicts_the_name_goes_to_review(resolver):
    """A mistyped registration number must not silently link the wrong company."""
    r = resolver.resolve("completely different name", registration_no="R5")
    assert r.ref == "R5" and r.status == "review" and r.confidence < 0.9


def test_unrelated_names_are_not_auto_linked(resolver):
    r = resolver.resolve("Zebrafish Aerospace Plc")
    assert r.status != "auto"


def test_er_evaluation_arithmetic():
    truth = [dict(source="s", raw_name=n, true_ref=t) for n, t in [("a", "1"), ("b", "2"), ("c", "3"), ("d", "4")]]
    res = {("s", "a"): Resolution("a", "1", 0.99, "auto", "m", []), ("s", "b"): Resolution("b", "9", 0.95, "auto", "m", []),
           ("s", "c"): Resolution("c", "3", 0.6, "review", "m", []), ("s", "d"): Resolution("d", None, 0.1, "unmatched", "m", [])}
    m = evaluate(res, truth)
    assert m["auto_precision"] == 0.5 and m["auto_recall"] == 0.25 and m["review_queue"] == 1 and m["unmatched"] == 1


def test_password_hash_and_tokens(env):
    from undercurrent.security import create_token, decode_token, hash_password, verify_password
    h = hash_password("correct horse")
    assert verify_password("correct horse", h) and not verify_password("wrong", h)
    tok = create_token("analyst", "analyst")
    assert decode_token(tok)["sub"] == "analyst"
    body, sig = tok.split(".")
    assert decode_token(body + "." + sig[:-2] + ("AA" if sig[-2:] != "AA" else "BB")) is None
    assert decode_token(create_token("analyst", "analyst", ttl_minutes=-1)) is None


def test_generator_is_deterministic(tmp_path):
    from undercurrent.synth.world import generate
    m1 = generate(99, tmp_path / "a" / "raw", tmp_path / "a" / "truth", n_groups=160)
    m2 = generate(99, tmp_path / "b" / "raw", tmp_path / "b" / "truth", n_groups=160)
    assert [f["sha256"] for f in m1["files"]] == [f["sha256"] for f in m2["files"]]
    assert m1["synthetic"] is True and "fictional" in m1["notice"]
    m3 = generate(100, tmp_path / "c" / "raw", tmp_path / "c" / "truth", n_groups=160)
    assert [f["sha256"] for f in m1["files"]] != [f["sha256"] for f in m3["files"]]
    assert np.isfinite(m1["n_defaults"])
