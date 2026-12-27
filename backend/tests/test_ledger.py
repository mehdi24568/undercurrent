"""The exposure ledger against a bank small enough to work out by hand.

Nothing here uses the synthetic world: every expected number is derived in a comment from the inputs next to it.
"""

from __future__ import annotations

import pandas as pd
import pytest

from undercurrent.analytics.book import Book, apply_merges, merge_map, merge_trade, revalue_balances
from undercurrent.analytics.ledger import bridge, exposure_ledger, large_exposure_lookthrough, measures

P = "2026Q3"
ALDER, BIRCH, CEDAR = 10, 11, 12
BANK, FUND, TOKEN_FUND = 1, 5, 6


def tiny_book(**over) -> Book:
    ents = pd.DataFrame([
        dict(id=BANK, name="Our Bank", kind="lender", group_id=None, is_ours=True), dict(id=2, name="Alder Ltd", kind="operating", group_id=ALDER, is_ours=False),
        dict(id=3, name="Birch GmbH", kind="operating", group_id=BIRCH, is_ours=False), dict(id=4, name="Cedar Inc", kind="operating", group_id=CEDAR, is_ours=False),
        dict(id=FUND, name="Credit Fund I", kind="fund", group_id=None, is_ours=False), dict(id=TOKEN_FUND, name="Token Fund", kind="fund", group_id=None, is_ours=False)]).set_index("id")
    groups = pd.DataFrame([dict(id=g, name=n, sector="IND", country="US", sponsor_id=None, status="performing", default_period=None, bank_direct=True, lookthrough=True)
                           for g, n in ((ALDER, "Alder"), (BIRCH, "Birch"), (CEDAR, "Cedar"))]).set_index("id")

    def fac(i, ref, typ, ent, gid, fund=None, coll="First lien, all assets", sen="1L"):
        return dict(id=i, facility_ref=ref, facility_type=typ, borrower_entity_id=ent, group_id=gid, fund_entity_id=fund, is_ours=True, collateral=coll, seniority=sen,
                    borrower_alias_id=None, source_document_id=None)
    facs = pd.DataFrame([fac(1, "TL-A", "Term loan", 2, ALDER), fac(2, "RCF-A", "Revolving credit facility", 2, ALDER),
                         fac(3, "TL-B", "Term loan", 3, BIRCH, coll="", sen="UNS"), fac(9, "BL-1", "Revolving credit facility", None, None, fund=FUND)]).set_index("id")
    raw = pd.DataFrame([dict(facility_id=1, period=P, commitment=100.0, drawn=100.0, status="performing"), dict(facility_id=2, period=P, commitment=50.0, drawn=20.0, status="performing"),
                        dict(facility_id=3, period=P, commitment=40.0, drawn=40.0, status="performing"), dict(facility_id=9, period=P, commitment=25.0, drawn=20.0, status="performing")])
    fx = pd.DataFrame([dict(period=P, currency="EUR", usd_per_unit=1.10)])
    ccy = pd.DataFrame([dict(facility_id=3, period=P, currency="EUR", commitment_ccy=40.0, drawn_ccy=40.0, booked_rate=1.0)])
    h = pd.DataFrame([dict(id=1, period=P, fund_entity_id=FUND, borrower_entity_id=2, group_id=ALDER, alias_id=1, par=30.0, fair_value=30.0, mark=100.0, non_accrual=False, instrument="1L TL"),
                      dict(id=2, period=P, fund_entity_id=FUND, borrower_entity_id=3, group_id=BIRCH, alias_id=2, par=10.0, fair_value=4.0, mark=40.0, non_accrual=True, instrument="1L TL"),
                      dict(id=3, period=P, fund_entity_id=FUND, borrower_entity_id=None, group_id=None, alias_id=3, par=10.0, fair_value=10.0, mark=100.0, non_accrual=False, instrument="1L TL")])

    def ins(i, ref, typ, ent, gid, rep=None):
        return dict(id=i, ref=ref, name=ref, instrument_type=typ, issuer_raw=ref, issuer_entity_id=ent, issuer_alias_id=None, group_id=gid, currency="USD", maturity="2030-01-01", coupon_pct=5.0,
                    represents_instrument_id=rep)
    inst = pd.DataFrame([ins(1, "CEDAR-29", "bond", 4, CEDAR), ins(2, "tCEDAR-29", "tokenised_bond", 4, CEDAR, rep=1), ins(3, "PG-1", "performance_guarantee", 4, CEDAR),
                         ins(4, "NS-1", "derivative_netting_set", 2, ALDER), ins(5, "TF-1", "tokenised_fund", TOKEN_FUND, None)]).set_index("id")

    def pos(i, inst_id, book, nominal, carrying, attrs=None):
        return dict(id=i, instrument_id=inst_id, period=P, book=book, nominal_ccy=nominal, fx_rate=1.0, nominal_usd=nominal, carrying_usd=carrying, status="performing", attributes=attrs or {},
                    source_document_id=None)
    positions = pd.DataFrame([pos(1, 1, "treasury", 10.0, 9.5, dict(clean_price=95.0)), pos(2, 2, "digital_assets", 10.0, 9.5), pos(3, 3, "trade_finance", 8.0, 0.0),
                              pos(4, 4, "derivatives", 200.0, 0.0, dict(positive_mtm=12.0, negative_mtm=5.0, collateral_held=3.0)), pos(5, 5, "digital_assets", 6.0, 6.0)])
    pool = pd.DataFrame([dict(id=1, instrument_id=5, period=P, borrower_raw="Alder", borrower_entity_id=2, alias_id=None, group_id=ALDER, description="Loan A", par_usd=60.0, mark=100.0, non_accrual=False, source_document_id=None),
                         dict(id=2, instrument_id=5, period=P, borrower_raw="Birch", borrower_entity_id=3, alias_id=None, group_id=BIRCH, description="Loan B", par_usd=50.0, mark=80.0, non_accrual=False, source_document_id=None)])
    gua = pd.DataFrame([dict(id=1, guarantee_ref="G-1", facility_id=3, guarantor_raw="Cedar Inc", guarantor_entity_id=4, guarantor_alias_id=None, guarantee_type="corporate", coverage_pct=0.5, cap_usd=15.0,
                             valid_from="2025-01-01", valid_to="2028-01-01", legal_opinion=True)])
    pools = pd.DataFrame([dict(id=1, pool_ref="C-1", group_id=ALDER, collateral_type="inventory", value_usd=120.0, haircut=0.25, valuation_date="2026-06-30", valuation_basis="appraisal")]).set_index("id")
    links = pd.DataFrame([dict(id=1, pool_id=1, facility_id=1, rank=1), dict(id=2, pool_id=1, facility_id=2, rank=1)])
    funds = pd.DataFrame([dict(entity_id=FUND, name="Credit Fund I", manager="M", financed=True, bl_facility_id=9, advance_rate=0.5, bank_share=0.8)]).set_index("entity_id")
    none = pd.DataFrame()
    base = dict(as_of=P, periods=[P], groups=groups, entities=ents, statements=none, facilities=facs, balances=revalue_balances(raw, ccy, fx), holdings=h,
                claims=pd.DataFrame(columns=["group_id", "collateral", "secured_party_entity_id", "secured_party_raw"]), trade=pd.DataFrame(columns=["supplier_group_id", "customer_group_id", "share"]),
                schedules=none, events=none, macro=none, funds=funds, ours_id=BANK, tier1_capital=1000.0, knowledge_date="2026-11-20", fx=fx, facility_ccy=ccy, instruments=inst, positions=positions,
                constituents=pool, guarantees=gua, pools=pools, pool_links=links)
    base.update(over)
    return Book(**base)


@pytest.fixture()
def lines():
    return exposure_ledger(tiny_book())


def by_group(lines, gid, pathways=None):
    return sum(x["ead"] for x in lines if x["group_id"] == gid and (pathways is None or x["pathway"] in pathways))


def one(lines, line_id):
    return next(x for x in lines if x["line_id"] == line_id)


def test_direct_exposure_by_product(lines):
    assert one(lines, "F1")["ead"] == 100.0  # term loan: drawn
    assert one(lines, "F2")["ead"] == pytest.approx(20 + 0.5 * 30)  # revolver: drawn + 50% of the undrawn 30
    assert one(lines, "P1")["ead"] == 9.5  # bond at carrying amount, not nominal
    assert one(lines, "P3")["ead"] == pytest.approx(8 * 0.5)  # performance guarantee: 50%
    assert one(lines, "P4")["ead"] == pytest.approx(max(12 - 5 - 3, 0) + 0.005 * 200)  # netting set: 4 + add-on 1


def test_currency_is_revalued_at_the_closing_rate_and_the_stale_rate_is_reported(lines):
    x = one(lines, "F3")
    assert x["source_usd"] == 40.0 and x["ead"] == pytest.approx(44.0)  # EUR 40 booked at 1.00, closing 1.10
    assert [a["type"] for a in x["adjustments"]] == ["fx_revaluation"] and x["adjustments"][0]["amount"] == pytest.approx(4.0)
    assert "fx_stale_rate" in {b["type"] for b in x["breaks"]}


def test_fund_facility_is_split_by_par_without_counting_the_fund_again(lines):
    # facility EAD = 20 + 50% × 5 = 22.5; pool par 50 → 60% / 20% / 20%
    assert [round(one(lines, f"H{i}")["ead"], 6) for i in (1, 2, 3)] == [13.5, 4.5, 4.5]
    assert sum(x["ead"] for x in lines if x["pathway"] == "fund_finance") == pytest.approx(22.5)
    assert not any(x["record"] == dict(type="facility", id=9) for x in lines), "the fund's own facility must not be a second line"


def test_tokenised_fund_interest_is_split_by_value(lines):
    # pool value = 60 + 50 × 80% = 100, our interest 6 → 3.6 and 2.4
    assert one(lines, "C1")["ead"] == pytest.approx(3.6) and one(lines, "C2")["ead"] == pytest.approx(2.4)


def test_token_that_mirrors_a_counted_bond_adds_nothing(lines):
    t = one(lines, "P2")
    assert t["ead"] == 0.0 and not t["counted"] and t["represents"] == "CEDAR-29" and t["status"] == "excluded"
    assert by_group(lines, CEDAR) == pytest.approx(9.5 + 4.0)


def test_collateral_is_used_once_and_adds_no_exposure(lines):
    # value 120 less 25% haircut = 90, shared pro rata over EADs of 100 and 35
    a, b = one(lines, "F1"), one(lines, "F2")
    assert a["secured"] == pytest.approx(90 * 100 / 135) and b["secured"] == pytest.approx(90 * 35 / 135)
    assert a["secured"] + b["secured"] + a["unsecured"] + b["unsecured"] == pytest.approx(135.0)


def test_collateral_rank_is_respected():
    links = pd.DataFrame([dict(id=1, pool_id=1, facility_id=1, rank=2), dict(id=2, pool_id=1, facility_id=2, rank=1)])
    L = exposure_ledger(tiny_book(pool_links=links))
    assert one(L, "F2")["secured"] == pytest.approx(35.0)  # first rank is covered in full
    assert one(L, "F1")["secured"] == pytest.approx(55.0)  # second rank gets what is left of 90


def test_old_valuation_gives_no_credit_and_stays_unknown():
    b = tiny_book()
    b.pools["valuation_date"] = "2025-06-30"
    x = one(exposure_ledger(b), "F1")
    assert x["secured"] == 0.0 and x["unvalued"] == 100.0 and "valuation_stale" in {k["type"] for k in x["breaks"]}


def test_guarantee_moves_exposure_and_the_book_total_is_unchanged(lines):
    x = one(lines, "F3")
    assert x["guaranteed"] == pytest.approx(min(15.0, 0.5 * 44.0))  # the cap binds
    birch = measures([y for y in lines if y["group_id"] == BIRCH], BIRCH, lines)
    cedar = measures([y for y in lines if y["group_id"] == CEDAR], CEDAR, lines)
    assert birch["economic"] == pytest.approx(birch["ead"] - 15) and cedar["economic"] == pytest.approx(cedar["ead"] + 15)
    book = measures(lines)
    assert book["economic"] == pytest.approx(book["ead"])


@pytest.mark.parametrize(("change", "word"), [
    (dict(valid_to="2026-01-01"), "expired"), (dict(legal_opinion=False), "legal opinion"), (dict(guarantor_entity_id=3), "own group"), (dict(guarantor_entity_id=None), "not identified")])
def test_ineligible_guarantees_give_no_credit(change, word):
    b = tiny_book()
    for k, v in change.items():
        b.guarantees[k] = [v]
    x = one(exposure_ledger(b), "F3")
    assert x["guaranteed"] == 0.0 and word in x["guarantors"][0]["reason"]


def test_book_total_and_bridge(lines):
    # Alder 135 + 5 + 13.5 + 3.6; Birch 44 + 4.5 + 2.4; Cedar 13.5; not linked 4.5
    assert by_group(lines, ALDER) == pytest.approx(157.1) and by_group(lines, BIRCH) == pytest.approx(50.9)
    br = bridge(lines)
    assert br["ead"] == pytest.approx(226.0)
    assert br["difference"] == pytest.approx(0.0, abs=1e-9)
    for x in lines:
        assert x["source_usd"] + sum(a["amount"] for a in x["adjustments"]) == pytest.approx(x["ead"])


def test_measures_do_not_mix_definitions(lines):
    m = measures([x for x in lines if x["group_id"] == ALDER], ALDER, lines)
    assert m["committed"] == pytest.approx(150.0)
    assert m["gross"] == pytest.approx(150 + 12 + (25 * 0.6) + 3.6)  # facility 25 × 60%: drawn 12 + undrawn 3
    assert m["legal"] == pytest.approx(140.0) and m["lookthrough"] == pytest.approx(17.1)
    assert m["secured"] + m["unsecured"] + m["unvalued"] == pytest.approx(m["ead"])
    assert m["net"] == pytest.approx(157.1 - 90)


def test_large_exposure_lookthrough_uses_the_tranche_rule(lines):
    lex = large_exposure_lookthrough(tiny_book(), lines)
    # tranche = 50% × 50 = 25, our share 80%: Alder min(25, 30) × 0.8 = 20; Birch min(25, 10) × 0.8 = 8
    assert lex[ALDER] == pytest.approx(140 + 3.6 + 20) and lex[BIRCH] == pytest.approx(44 + 2.4 + 8)


def test_large_exposure_lookthrough_adds_a_names_positions_before_the_cap():
    b = tiny_book()
    b.holdings.loc[b.holdings["id"] == 3, ["group_id", "borrower_entity_id"]] = [ALDER, 2]
    lex = large_exposure_lookthrough(b, exposure_ledger(b))
    assert lex[ALDER] == pytest.approx(140 + 3.6 + 0.8 * min(25, 40))


def test_repaid_facility_and_other_reporting_dates_are_not_counted():
    b = tiny_book()
    b.balances.loc[b.balances["facility_id"] == 1, "status"] = "repaid"
    x = one(exposure_ledger(b), "F1")
    assert x["ead"] == 0.0 and x["status"] == "excluded" and "repaid" in x["exclusion"]
    assert exposure_ledger(tiny_book(), "2026Q2") == []


def test_merge_moves_exposure_and_reversal_restores_it(lines):
    b = apply_merges(tiny_book(), {BIRCH: ALDER})
    L = exposure_ledger(b)
    assert by_group(L, ALDER) == pytest.approx(157.1 + 50.9) and by_group(L, BIRCH) == 0
    assert bridge(L)["ead"] == pytest.approx(bridge(lines)["ead"])
    assert by_group(exposure_ledger(tiny_book()), ALDER) == pytest.approx(157.1)


def test_guarantee_from_the_borrowers_group_loses_credit_after_a_merge():
    x = one(exposure_ledger(apply_merges(tiny_book(), {CEDAR: BIRCH})), "F3")
    assert x["guaranteed"] == 0.0 and "own group" in x["guarantors"][0]["reason"]


def test_merge_map_follows_chains():
    assert merge_map([(1, 2), (2, 3), (4, 4)]) == {1: 3, 2: 3}


def test_merged_trade_links_stay_unique():
    t = pd.DataFrame([dict(supplier_group_id=1, customer_group_id=2, share=0.3), dict(supplier_group_id=1, customer_group_id=3, share=0.4),
                      dict(supplier_group_id=5, customer_group_id=7, share=0.2), dict(supplier_group_id=6, customer_group_id=7, share=0.6),
                      dict(supplier_group_id=2, customer_group_id=3, share=0.9), dict(supplier_group_id=8, customer_group_id=None, share=0.1)])
    r = merge_trade(t, {3: 2, 6: 5})
    got = {(a, b): s for a, b, s in zip(r["supplier_group_id"], r["customer_group_id"], r["share"], strict=True) if pd.notna(b)}
    assert got == {(1, 2): pytest.approx(0.7), (5, 7): pytest.approx(0.6)}  # customers add up; suppliers keep the larger; the internal link goes
    assert len(r) == 3


def test_equity_cushion_counts_impaired_loans_at_fair_value():
    from undercurrent.analytics.ledger import fund_positions
    f = fund_positions(tiny_book(), P).loc[FUND]
    assert f["equity_cushion"] == pytest.approx(40 + 4 - 25)


def test_protection_alert_states_the_amount_in_doubt(lines):
    from undercurrent.analytics.signals import protection_at_stake
    x = dict(ead=100.0, secured=40.0, guarantors=[dict(cap=30.0, coverage_pct=0.5, reason="expired on 2025-01-01"), dict(cap=90.0, coverage_pct=0.8, reason=None)])
    assert protection_at_stake(x, dict(type="collateral_contested")) == 40.0  # credit that is still counted
    assert protection_at_stake(x, dict(type="valuation_stale")) == 100.0
    assert protection_at_stake(x, dict(type="guarantee_expired")) == 30.0  # the cap binds, and the valid guarantee is ignored
