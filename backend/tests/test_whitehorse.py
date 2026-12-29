"""Reading WhiteHorse Finance's schedules: the genuine lines bundled with the application, and small cases built by hand.

The figures below were established from the filings' own totals before this code existed; they are not its output.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from datetime import datetime

import pytest
from sqlalchemy import func, select

from undercurrent.config import Settings
from undercurrent.credit import WHITEHORSE, ingest, scenario, service
from undercurrent.credit import reading as rd
from undercurrent.credit.store import Artifact, Candidate, Check, Fact, Filing, Position, RawRow
from undercurrent.credit.views import NotFound, Reader

LATEST, YEAR_END, AMENDED = "0001104659-26-124203", "0001558370-25-002455", "0001410578-25-001398"
M = 1_000_000


@pytest.fixture(scope="module")
def s(tmp_path_factory):
    settings = Settings(UC_DATA_DIR=tmp_path_factory.mktemp("real"))
    service.start(settings)
    st = service.open_store(WHITEHORSE, settings)
    with st.session() as session:
        yield session
    service.close_stores()


@pytest.fixture(scope="module")
def now(s):
    return Reader(s)


def read(ident="Acme, LLC First Lien Secured Term Loan", ddate="2026-03-31", lines=({},), adsh="a"):
    base = {"adsh": adsh, "ddate": ddate, "period": "2026-03-31", rd.IDENTIFIER: ident}
    return rd.positions([rd.Line(i, "", {**base, **c}) for i, c in enumerate(lines, 2)])


FV, COST = "Investment Owned, Fair Value", "Investment Owned, Cost"


# ------------------------------------------------------------------------------------ reading lines
def test_quoted_cells_keep_their_quotation_marks_and_tabs():
    line = next(rd.lines(b"a\tb\tc", [(7, b'"5/8"" pipe"\t\t"two\twords"\r\n')]))
    assert line.cells == {"a": '5/8" pipe', "c": "two\twords"} and line.line_no == 7
    assert line.sha256 == hashlib.sha256(b'"5/8"" pipe"\t\t"two\twords"').hexdigest()


def test_a_line_with_the_wrong_number_of_cells_is_an_error():
    with pytest.raises(ValueError, match="line 9 has 2 cells, the header has 3"):
        list(rd.lines(b"a\tb\tc", [(9, b"1\t2")]))


def test_one_position_spread_over_two_lines_is_read_once():
    [p] = read(lines=[{FV: "100", COST: "90"}, {FV: "100", "Investment, Acquisition Date": "2024-05-01"}])
    assert (p.value("fair_value"), p.value("cost"), p.value("acquired"), len(p.lines), p.problems) == (100.0, 90.0, "2024-05-01", 2, [])


def test_two_different_values_for_one_cell_are_reported():
    [p] = read(lines=[{FV: "100"}, {FV: "101", COST: "9"}])
    assert p.value("fair_value") == 100.0 and p.problems == [f"{FV}: two values in the source, 100 and 101"] or "101" in p.problems[0]


def test_a_missing_value_stays_missing():
    [p] = read(lines=[{"Investment, Acquisition Date": "2024-05-01"}])
    assert p.value("fair_value") is None and p.value("cost") is None
    assert {"no fair value tagged", "no cost tagged"} <= set(p.problems)


@pytest.mark.parametrize("bad", ["n/a", "nan", "inf", "1,000"])
def test_an_unreadable_number_is_reported_and_not_guessed(bad):
    [p] = read(lines=[{FV: bad, "Investment, Acquisition Date": "2024-05-01"}])
    assert p.value("fair_value") is None and any("not a number" in x for x in p.problems)


def test_negative_amounts_and_zero_are_values():
    assert rd.parse("-12.5", "number") == -12.5 and rd.parse("0", "number") == 0.0 and rd.parse("", "number") is None


def test_the_same_identifier_at_two_dates_is_two_positions():
    base = {"adsh": "a", "period": "2026-03-31", rd.IDENTIFIER: "X", "Investment, Acquisition Date": "2020-01-01"}
    ps = rd.positions([rd.Line(2, "", {**base, "ddate": "2026-03-31", FV: "1"}), rd.Line(3, "", {**base, "ddate": "2025-12-31", FV: "2"})])
    assert {(p.as_of, p.value("fair_value")) for p in ps} == {("2026-03-31", 1.0), ("2025-12-31", 2.0)}


def test_a_foreign_reference_rate_is_flagged_because_the_currency_is_not_stated():
    [p] = read(lines=[{FV: "1", COST: "1", "Investment, Variable Interest Rate, Type" + rd.EE: "x#EuroInterbankOfferedRateEURIBORMember", "Investment, Acquisition Date": "2024-01-01"}])
    assert any("does not state the currency" in x for x in p.problems)


@pytest.mark.parametrize(("text", "name"), [
    ("PANOS Brands, LLC First Lien Secured Term Loan One", "PANOS Brands, LLC"),
    ("WHF STRS Ohio Senior Loan Fund LLC Equity Interests", "WHF STRS Ohio Senior Loan Fund LLC"),
    ("Max Solutions, Inc. Warrants", "Max Solutions, Inc."),
    ("Class Valuation, LLC Second Lien Loan", "Class Valuation, LLC"),
    ("Mamp;M OpCo. LLC (d/b/a Escalent, Inc.) First Lien", "M&M OpCo. LLC (d/b/a Escalent, Inc.)")])
def test_the_company_name_is_cut_from_the_identifier(text, name):
    assert rd.issuer_name(text) == name


# ------------------------------------------------------------------------------------ who the issuer is
def reads(*rows):
    return [r for i, (ident, tag) in enumerate(rows) for r in read(ident, adsh=f"f{i}", lines=[{FV: "1", COST: "1", "Investment, Issuer Name" + rd.EE: f"x#{tag}", "Investment, Acquisition Date": "2024-01-01"}])]


def test_similar_names_are_never_joined():
    book = rd.IssuerBook.build(reads(("Salon Republic Holdings, LLC Term Loan", "AMember"), ("Salon Republic Investments LLC Common Units", "BMember")))
    assert len(book.entries) == 2
    [(a, b, why)] = rd.related(book)
    assert {a, b} == {"AMember", "BMember"} and "begin with" in why


def test_the_same_printed_name_under_two_tags_is_one_issuer():
    book = rd.IssuerBook.build(reads(("Acme, LLC First Lien Loan", "AcmeLlcMember"), ("ACME LLC Common Stock", "AcmeLlcOneMember")))
    assert len(book.entries) == 1 and rd.related(book) == []


def test_another_legal_form_is_another_company():
    assert len(rd.IssuerBook.build(reads(("Acme LLC First Lien Loan", "AMember"), ("Acme Inc First Lien Loan", "BMember"))).entries) == 2


def test_a_tag_that_contradicts_the_line_is_recorded():
    rs = reads(("Alpha, LLC First Lien Loan", "AlphaMember"), ("Alpha, LLC Term Loan", "AlphaMember"), ("Beta, Inc First Lien Loan", "BetaMember"), ("Beta, Inc Warrants", "AlphaMember"))
    book = rd.IssuerBook.build(rs)
    member, conflict = book.issuer(rs[3])
    assert member == "BetaMember" and conflict == "tagged as Alpha, LLC, but the line names Beta, Inc; grouped by the printed name"


# ------------------------------------------------------------------------------------ the genuine filings
def test_the_stored_history(s):
    fs = s.execute(select(Filing).order_by(Filing.period, Filing.available)).scalars().all()
    assert len(fs) == 18 and len({f.period for f in fs}) == 17 and (fs[0].period, fs[-1].period) == ("2022-09-30", "2026-09-30")
    assert Counter(f.form for f in fs) == {"10-Q": 13, "10-K": 4, "10-K/A": 1}
    assert all(f.url.startswith("https://www.sec.gov/") and f.cik == WHITEHORSE and len(f.accession) == 20 for f in fs)
    assert s.execute(select(func.count()).select_from(RawRow)).scalar_one() == 28125


def test_totals_agree_with_what_the_filings_state(s):
    checks = {(c.accession, c.code): c for c in s.execute(select(Check)).scalars()}
    filings = {a for a, _ in checks}
    for code in ("own_fair_value", "venture_fair_value", "venture_cost", "net_assets"):
        assert {checks[(a, code)].status for a in filings} == {"agrees"}, code
    off = [c for (_, code), c in checks.items() if code == "own_cost" and c.status != "agrees"]
    assert len(off) == 1 and off[0].reported - off[0].extracted == 3_384_000 and "Chase Products" in off[0].note and "left open" in off[0].note
    c = checks[(LATEST, "own_fair_value")]
    assert (c.extracted, c.reported) == (569_073_000.0, 569_073_000.0)


def test_the_latest_schedules(now):
    r = now.report()
    assert r.filing.accession == LATEST and (len(r.own), len(r.jv)) == (138, 103)
    assert (r.stake_value, r.jv_value, r.nav) == (115_660_000.0, 332_601_000.0, 253_954_000.0) and r.ownership.value == 0.6571


def test_most_industry_subtotals_agree_and_the_rest_are_named(s):
    """An independent check that lines were sorted into the right schedule: subtotals exist for each schedule and industry."""
    cs = s.execute(select(Check).where(Check.code.in_(["own_industry", "venture_industry"]))).scalars().all()
    assert len(cs) == 36 and sum(c.extracted for c in cs) / sum(c.reported for c in cs) > 0.93
    assert all(c.note for c in cs if c.status == "difference")


def test_a_subtotal_is_matched_to_its_industry_however_it_is_written(s):
    """The filings write "Aerospace Sector" above lines this application files under "Aerospace"."""
    assert ingest._label("Aerospace Sector [Member]") == ingest._label("Aerospace")
    assert ingest._label("Transaction and payment processing services") == ingest._label("Transaction Payment Processing Services")
    assert ingest._label("Multi-Sector Holdings") != ingest._label("Multi Holdings")
    assert Counter(c.status for c in s.execute(select(Check)).scalars()) == {"agrees": 138, "difference": 48, "noted": 49, "outstanding": 18}

def test_repeated_lines_are_kept_but_never_counted(s, now):
    rep = s.execute(select(Position).where(Position.accession == LATEST, Position.current, Position.schedule == "repeat")).scalars().all()
    assert len(rep) == 3 and sum(p.fair_value or 0 for p in rep) == 23_660_000
    ids = {p.id for p in rep}
    assert not ids & {p.id for p in now.report().own + now.report().jv}


def test_undrawn_commitments_are_not_stated_rather_than_zero(now):
    rows = [p for p in now.positions()["rows"] if p["schedule"] == "own"]
    assert sum(p["fair_value"] is None for p in rows) == 16 and all(p["mark"] is None for p in rows if p["fair_value"] is None)


def test_the_filers_tag_errors_are_recorded(s):
    [p] = s.execute(select(Position).where(Position.identifier.like("LMG Holdings%"), Position.as_of == "2022-12-31", Position.current, Position.fair_value > 10 * M)).scalars().all()
    assert "LMGHoldings" in p.issuer_key.replace("Lmg", "LMG") and any("Quest Events" in x for x in p.problems)


def test_net_assets_come_from_the_balance_sheet_not_the_misscaled_tag(s):
    v = {f.concept: f.value for f in s.execute(select(Fact).where(Fact.accession == YEAR_END, Fact.dimension == "")).scalars()}
    assert v["AssetsNet"] == 286_134 and v["StockholdersEquity"] == 286_134_000 == v["Assets"] - v["Liabilities"]


# ------------------------------------------------------------------------------------ time
def test_when_a_filing_could_first_be_read():
    summer, winter = datetime(2025, 6, 9, 23, 10), datetime(2025, 3, 7, 21, 34)
    assert ingest.available_at(summer, "2025-06-10")[0] == datetime(2025, 6, 10, 10, 0)  # 06:00 in New York, daylight time
    assert ingest.available_at(winter, "2025-03-07") == (winter, "On acceptance by EDGAR")
    assert ingest.available_at(datetime(2025, 3, 8, 1, 0), "2025-03-10")[0] == datetime(2025, 3, 10, 10, 0)


def test_nothing_is_shown_before_it_was_published(s):
    """The report for September 2026 was accepted on 9 November. On 8 November the newest report was June's."""
    assert Reader(s, known="2026-11-08").report().filing.period == "2026-06-30"
    assert Reader(s, known="2026-11-09").report().filing.period == "2026-09-30"
    old = Reader(s, known="2024-12-31")
    for f in old.visible:
        assert f.available <= datetime(2024, 12, 31, 23, 59, 59)
    assert old.periods()[-1] == "2024-09-30"
    with pytest.raises(NotFound, match="was available on 2024-12-31"):
        old.report("2024-12-31")
    for e in old.timeline()["events"]:
        assert e["available"] < "2025" and e["occurred"] <= e["available"][:10]


def test_a_position_cannot_be_opened_before_its_filing(s, now):
    pid = now.report().own[0].id
    assert now.position(pid)["position"]["id"] == pid
    with pytest.raises(NotFound, match="published after 2026-01-01"):
        Reader(s, known="2026-01-01").position(pid)


def test_before_the_first_filing_there_is_nothing(s):
    with pytest.raises(NotFound, match="Nothing about this company had been published by 2020-01-01"):
        Reader(s, known="2020-01-01").report()


def test_an_amendment_joins_the_original_without_replacing_it(s, now):
    a = s.get(Filing, AMENDED)
    assert (a.form, a.amends, a.period) == ("10-K/A", YEAR_END, "2024-12-31")
    assert Reader(s, known="2025-06-09").report("2024-12-31").filing.accession == YEAR_END
    assert Reader(s, known="2025-06-10").report("2024-12-31").filing.accession == AMENDED
    assert now.report(accession=YEAR_END).filing.accession == YEAR_END  # the first version stays readable
    one, two = (Counter((p.identifier, p.fair_value) for p in now.report(accession=x).own) for x in (YEAR_END, AMENDED))
    assert one == two


def test_an_event_never_precedes_its_source(now):
    for key in list(now.names)[:40]:
        t = now.timeline(key)
        for e in t["events"]:
            assert e["occurred"] is None or e["occurred"] <= e["available"][:10], e
            assert e["accession"] and e["url"].startswith("https://www.sec.gov/")


def test_a_company_that_only_changed_its_printed_name_is_not_called_gone(now):
    key = next(k for k, n in now.names.items() if n.startswith("Telestream 2 LLC"))
    [gone] = [e for e in now.timeline(key)["events"] if e["kind"] == "gone"]
    assert gone["title"] == "Not listed under this name" and "may be the same company" in gone["text"]
    [z] = [z for z in now.changes("2025-12-31")["rows"] if z["key"] == key]
    assert z["state"] == "gone" and [m["name"] for m in z["maybe"]] == ["Telestream Holdings Corporation"]


# ------------------------------------------------------------------------------------ sums
def test_looking_through_the_venture_counts_every_dollar_once(now):
    for p in now.periods():
        r = now.report(p)
        assert sum(e["total"] for e in r.issuers()) == pytest.approx(sum(x.fair_value or 0 for x in r.own), abs=0.5), p


def test_connected_exposure_by_hand(now):
    """Infotree is held directly and inside the venture. The amounts are taken from the source lines, not from the reader."""
    key = next(k for k, n in now.names.items() if n.startswith("Infotree"))
    raw = {r.cells[rd.IDENTIFIER]: r.cells for r in now.s.execute(select(RawRow).where(RawRow.accession == LATEST)).scalars()
           if r.cells.get("ddate") == "2026-09-30" and rd.IDENTIFIER in r.cells and r.cells[rd.IDENTIFIER].startswith("Infotree") and FV in r.cells}
    e = now.exposure(key)
    listed = {p["identifier"]: p["fair_value"] for p in e["positions"] if p["fair_value"] is not None}
    assert listed == {i: float(c[FV]) for i, c in raw.items()} and listed
    direct, inside = (sum(p["fair_value"] or 0 for p in e["positions"] if p["schedule"] == w) for w in ("own", "venture"))
    assert direct and inside and e["total"]["value"] == pytest.approx(direct + inside * 115_660 / 332_601)
    assert [x["value"]["kind"] for x in e["steps"]][-1] == "calculated" and e["worst"]["value"] == pytest.approx(direct + inside * 0.6571)


def test_every_figure_says_what_it_is(now):
    seen = Counter()

    def walk(x):
        if isinstance(x, dict):
            if {"value", "kind", "how"} <= x.keys():
                seen[x["kind"]] += 1
                assert x["label"] and (x["kind"] == "unavailable") == (x["value"] is None)
                assert x["kind"] in ("reported", "normalized", "calculated", "inferred", "modelled", "unavailable")
                assert x["how"] or x["source"] or x["filing"]
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    key = now.report().issuers()[0]["key"]
    walk([now.portfolio(), now.exposures(), now.exposure(key), scenario.run(now.report(), scenario.Assumptions(markdown={"equity": 0.1}))])
    assert seen["reported"] > 3 and seen["calculated"] > 5 and seen["modelled"] > 3


def test_from_a_figure_back_to_the_source_line(now, s):
    p = now.report().own_direct[0]
    d = now.position(p.id)
    line = d["sources"][0]["lines"][0]
    raw = s.execute(select(RawRow).join(Artifact).where(Artifact.name == d["sources"][0]["dataset"], Artifact.member == "soi.tsv", RawRow.line_no == line["line"])).scalar_one()
    assert raw.sha256 == line["sha256"] and raw.cells[rd.IDENTIFIER] == p.identifier
    shown = {f["field"]: f for f in d["fields"]}
    assert float(shown["fair_value"]["original"]) == p.fair_value and shown["fair_value"]["state"] == "reported" and shown["instrument"]["state"] == "normalized"
    assert d["sources"][0]["url"].startswith("https://www.sec.gov/files/") and d["filing"]["url"].startswith("https://www.sec.gov/")


def test_register_matches_are_candidates_except_for_the_filer(s):
    cs = s.execute(select(Candidate).where(Candidate.scheme == "lei")).scalars().all()
    assert [c.issuer_key for c in cs if c.confirmed] == [f"filer:{WHITEHORSE}"] and len(cs) > 10
    assert not any(c.confirmed for c in s.execute(select(Candidate).where(Candidate.scheme == "issuer")).scalars())


def test_the_graph_draws_only_supported_links(now):
    g = now.relationships()
    ids = {n["id"] for n in g["nodes"]}
    for ln in g["links"]:
        assert ln["source"] in ids and ln["target"] in ids and ln["evidence"] and ln["basis"] in ("stated", "confirmed", "candidate")
    key = next(k for k, n in now.names.items() if n.startswith("Telestream Topco"))
    kinds = {(ln["kind"], ln["basis"]) for ln in now.relationships(key)["links"]}
    assert ("maybe", "candidate") in kinds and ("maybe", "stated") not in kinds
    assert g["hidden"] == len([e for e in now.report().issuers() if e["direct"]]) - 14


# ------------------------------------------------------------------------------------ transparent scenarios
def test_no_assumption_no_change(now):
    x = scenario.run(now.report(), scenario.Assumptions())
    assert x["result"]["change"]["value"] == 0 and x["contributors"] == [] and x["result"]["investments"]["value"] == 569_073_000


def test_a_markdown_is_plain_arithmetic(now):
    r = now.report()
    first, equity = (sum(p.fair_value or 0 for p in r.own_direct if p.kind == k) for k in ("first_lien", "equity"))
    x = scenario.run(r, scenario.Assumptions(markdown={"first_lien": 0.05, "equity": 0.2}, venture=False))
    assert x["result"]["change"]["value"] == pytest.approx(-(first * 0.05 + equity * 0.2))
    inside = sum((p.fair_value or 0) * {"first_lien": 0.05, "equity": 0.2}.get(p.kind, 0) for p in r.jv)
    y = scenario.run(r, scenario.Assumptions(markdown={"first_lien": 0.05, "equity": 0.2}))
    assert y["result"]["change"]["value"] - x["result"]["change"]["value"] == pytest.approx(-inside * 0.6571)
    assert y["result"]["net_assets"]["value"] == pytest.approx(r.nav + y["result"]["change"]["value"])


def test_markdowns_do_not_stack(now):
    r = now.report()
    key = r.issuers()[0]["key"]
    a = scenario.run(r, scenario.Assumptions(issuer=key, issuer_markdown=0.5))
    b = scenario.run(r, scenario.Assumptions(issuer=key, issuer_markdown=0.5, industry=r.issuers()[0]["industry"], industry_markdown=0.5))
    mine = {g["key"]: g["change"] for g in b["contributors"]}
    assert mine[key] == pytest.approx(a["result"]["change"]["value"])


def test_the_venture_cannot_cost_more_than_was_put_in(now):
    x = scenario.run(now.report(), scenario.Assumptions(markdown={k: 1.0 for k in rd.KINDS if k != "venture"}))
    assert x["result"]["change"]["value"] == pytest.approx(-569_073_000)


def test_without_a_stated_ownership_share_the_venture_is_left_out_and_said_so(now):
    x = scenario.run(now.report("2024-12-31"), scenario.Assumptions(markdown={"first_lien": 0.1}))
    assert not x["venture"]["available"] and any("not in the stored records" in t for t in x["limits"])


def test_rates_stop_at_the_floor_and_foreign_rates_stay_out(now):
    r = now.report()
    a, b = (scenario.rates(r, x, False, None) for x in (-0.05, -0.01))
    ps = [p for p in r.own_direct if p.kind in rd.DEBT and p.fair_value is not None and p.principal and p.rate and p.spread and p.base_rate and p.base_rate not in rd.FOREIGN and p.rate > p.spread]
    want = sum(p.principal * (max(p.rate - p.spread - 0.01, p.floor or 0) - (p.rate - p.spread)) for p in ps)
    assert b["change"]["value"] == pytest.approx(want) and b["loans"] == len(ps) and a["change"]["value"] < b["change"]["value"] < 0
    assert b["left_out"] == sum(p.kind in rd.DEBT and p.fair_value is not None for p in r.own_direct) - len(ps)


def test_no_probability_or_rating_anywhere(now):
    import json
    import re
    blob = json.dumps([now.portfolio(), now.exposures(), scenario.run(now.report(), scenario.Assumptions(markdown={"first_lien": 0.1}))]).lower()
    for word in ("probability of default", "expected loss", "rating", '"pd"', "confidence"):
        assert not re.search(rf"\b{word}\b" if word.isalpha() else word, blob), word


# ------------------------------------------------------------------------------------ freshness
def test_the_next_report_is_due_after_the_filing_deadline(now):
    assert ingest.stale_after("2026-09-30") == "2027-03-31" and ingest.stale_after("2026-12-31") == "2027-05-15" and ingest.stale_after("2026-03-31") == "2026-08-14"
    c = now.context()
    assert (c["origin"], c["latest"]["period"], c["next_due"]) == ("snapshot", "2026-09-30", "2027-03-31") and c["retrieved_at"] and c["datasets"]["latest"] == "2026_11"
