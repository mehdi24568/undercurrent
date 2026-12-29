"""The library of lenders and the general reader: every lender is read by the same rules and tested against its own totals."""

from __future__ import annotations

import re
from collections import Counter

import pytest

from undercurrent import workspace as ws
from undercurrent.config import Settings
from undercurrent.credit import WHITEHORSE, generic, ingest, library, service, views
from undercurrent.credit import reading as rd

# beside three well-known lenders, the smallest one of each kind of result, whichever month ships
SMALLEST = [min((r for r in library.index()["lenders"] if r["status"] == k), key=lambda r: r["positions"])["cik"] for k in ("agrees", "difference", "not_reported")]


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    s = Settings(UC_DATA_DIR=tmp_path_factory.mktemp("lib"), UC_ONLINE=False)
    yield s
    service.close_stores()
    ws.close_all()


def test_the_library_names_its_source_and_shows_what_does_not_add_up():
    i = library.index()
    assert re.fullmatch(r"\d{4}_\d\d", i["dataset"]["name"]) and i["dataset"]["url"].startswith("https://www.sec.gov/") and len(i["dataset"]["members"]["soi.tsv"]["crc32"]) == 8
    rows = i["lenders"]
    status = Counter(r["status"] for r in rows)
    assert len(rows) > 150 and len({r["cik"] for r in rows}) == len(rows) and status["agrees"] > 100
    for r in rows:
        assert r["positions"] > 0 and r["accession"] and r["period"]
        # the recorded result follows from the recorded figures; nothing is called equal that is not
        if r["status"] == "agrees":
            assert abs(r["gap"]) <= max(500_000 / 1000 * r["positions"] ** 0.5, 5_000), r["name"]
        elif r["status"] == "difference":
            assert r["gap"] and abs(r["gap"]) > 0.5, r["name"]
        else:
            assert r["stated"] is None, r["name"]


@pytest.mark.parametrize("cik", ["1287750", "1655888", "1794776", *SMALLEST])
def test_a_lender_opened_from_the_library_gives_the_figures_the_library_lists(home, cik):
    e = library.entry(cik)
    p = service.add_lender(home, cik)
    assert p["positions"] >= e["positions"] and p["period"] == e["period"] and service.add_lender(home, cik)["id"] == cik  # opening it twice changes nothing
    with service.open_store(cik, home).session() as s:
        r = views.Reader(s)
        rep = r.report()
        assert views.total(rep.own_direct) == pytest.approx(e["fair_value"], abs=1) and rep.nav == e["net_assets"]
        out = r.portfolio()
        assert out["reconciled"]["ok"] == (e["status"] == "agrees" and out["reconciled"]["agree"] == out["reconciled"]["of"])
        if out["reconciled"]["gap"]:
            assert out["figures"]["investments"]["note"] or out["reconciled"]["ok"]
        for view in (r.context, r.positions, r.exposures, r.relationships, r.changes, r.timeline, r.sources):
            assert view()
        x = r.positions()["rows"][0]
        rec = r.position(x["id"])
        assert rec["sources"][0]["dataset"] == e["dataset"] and rec["sources"][0]["lines"][0]["line"] > 1


@pytest.mark.parametrize(("line", "name"), [
    ("3 Step Sports LLC | First lien senior secured loan", "3 Step Sports LLC"), ("15484880 Canada Inc. and 15484910 Canada Inc. | Class A2 shares", "15484880 Canada Inc."), ("1988 CLO 3, Ltd. - Class ER | Non-Affiliated Issuer", "1988 CLO 3, Ltd."),
    ("2080 Media, Inc. | 1st Lien Senior Secured Delayed Draw Loan", "2080 Media, Inc."), ("Corporate Debt | 1596213 B.C. Ltd. | First lien", "1596213 B.C. Ltd."), ("GreyLion TGNL Holdings | Limited Partnership Interests | Non-Affiliated Issuer", "GreyLion TGNL Holdings"),
    ("Health Care Services AB Centers Acquisition Corporation | Term Loan", "AB Centers Acquisition Corporation"), ("Debt Investments 12.5% Software Acme Parent, LLC First Lien Term Loan", "Acme Parent, LLC"), ("Electric Equipment & Engineering Co. | LLC Units", "Electric Equipment & Engineering Co."),
    ("HS Spa Holdings, Inc. | LP interest | Non-Affiliated Issuer", "HS Spa Holdings, Inc."), ("Majesco | LP interest | Non-Affiliated Issuer", "Majesco"), ("Secured Debt Capital Markets 1596213 B.C. Ltd. Asset Type First Lien Revolver", "1596213 B.C. Ltd."), ("Esselunga S.p.A. | Bonds", "Esselunga S.p.A."),
    ("Senior Direct Lending Program, LLC | Membership interest | Affiliated Issuer", "Senior Direct Lending Program, LLC"), ("US Salt Investors, LLC | Non-Affiliated Issuer", "US Salt Investors, LLC"),
    ("US Corporate Debt First Lien Senior Secured U.S. Debt Acme Parent, LLC", "Acme Parent, LLC"), ("Vista Equity Partners Fund V-A, L.P. | Limited partnership interests", "Vista Equity Partners Fund V-A, L.P."),
    ("Bond Aviation Holdings LLC, Term Loan | Transportation 1", "Aviation Holdings LLC"), ("Portfolio Company Investment Type NCNA Debt and Equity Inv. Sentry Centers Holdings, LLC", "Sentry Centers Holdings, LLC"),
    ("Investments Netherlands Debt Investments Materials CLI Bidco B.V. Investment Type First Lien", "CLI Bidco B.V."), ("PANOS Brands, LLC First Lien Secured Term Loan One", "PANOS Brands, LLC"), ("FEH Group, LLC. | Class A common interest 1", "FEH Group, LLC")])
def test_a_name_keeps_the_words_and_numbers_that_belong_to_it(line, name):
    assert generic.company_in(line)[0] == name


def month(name, *filings):
    head = "adsh\tcik\tname\tform\tperiod\tfiled\tinlineurl"
    rows = [f"{acc}\t{cik}\tLENDER {cik}\t10-Q\t{period}\t{filed}\t".encode() for acc, cik, period, filed in filings]
    return library.Month(dict(name=name), ingest.Member("sub.tsv", "0", head.encode(), list(enumerate(rows, 2)), len(rows)))


def test_each_lender_stands_with_its_latest_report_of_the_current_quarter():
    chosen = library.newest([
        month("2026_11", ("n1", "1", "20260930", "20261109"), ("n2", "2", "20260930", "20261110"), ("n1a", "1", "20260930", "20261120")),
        month("2026_10", ("o3", "3", "20260930", "20261027"), ("o4", "4", "20260831", "20261006")),  # the early ones, and one with its own calendar
        month("2026_08", ("a1", "1", "20260630", "20260808"), ("a5", "5", "20260630", "20260810"))])  # 5 has reported nothing since
    assert {k: r["cells"]["adsh"] for k, r in chosen.items()} == {"1": "n1a", "2": "n2", "3": "o3", "4": "o4"}
    assert chosen["3"]["set"] == "2026_10" and library.newest([]) == {}
    # a quarter later the first new reports do not push out the lenders that are still to file
    later = library.newest([month("2027_02", ("f3", "3", "20261231", "20270204")), month("2026_11", ("n1", "1", "20260930", "20261109"), ("n2", "2", "20260930", "20261110")), month("2026_10", ("o3", "3", "20260930", "20261027"))])
    assert {k: r["cells"]["adsh"] for k, r in later.items()} == {"1": "n1", "2": "n2", "3": "f3"}


def test_the_largest_lenders_are_there():
    names = {r["cik"]: r for r in library.index()["lenders"]}
    assert names["1287750"]["name"] == "ARES CAPITAL CORP" and names["1287750"]["period"] >= "2026-09-30" and "1280784" in names  # these two file before the others


def test_every_lender_in_the_library_opens_without_an_error(home):
    """A sample across the sizes; the build itself read all of them with the same code."""
    rows = sorted(library.index()["lenders"], key=lambda r: r["positions"])
    for e in rows[:: max(1, len(rows) // 12)]:
        x, facts, url = library.extract(e["cik"])
        assert sum(len(m.lines) for m in x.members if m.name == "soi.tsv") == sum(n for _, n in e["lines"]["soi.tsv"]) and all(ln[1].count(b"\t") for m in x.members for ln in m.lines[:3])


def test_borrowers_are_grouped_by_printed_name_only():
    top = library.find(limit=20)["rows"]
    assert top[0]["lenders"] >= 20 and all(a["lenders"] >= b["lenders"] for a, b in zip(top, top[1:], strict=False))
    b = library.borrower(top[0]["key"])
    assert len(b["held"]) == b["lenders"] and len({h["cik"] for h in b["held"]}) == b["lenders"]
    marks = [h["mark"] for h in b["held"] if h["mark"] and h["cost"] > 1e5 and set(h["kinds"]) <= set(rd.DEBT)]
    assert b["low"] == min(marks) and b["high"] == max(marks) and b["compared"] == len(marks)
    assert library.borrower("nobody") is None and library.find("zzzz no such name")["total"] == 0


def test_removing_the_first_lender_does_not_bring_it_back(home):
    service.start(home)
    assert WHITEHORSE in {p["id"] for p in service.portfolios(home)}
    service.remove(home, WHITEHORSE)
    service.start(home)
    assert WHITEHORSE not in {p["id"] for p in service.portfolios(home)}
    with pytest.raises(service.Unknown):
        service.add_lender(home, "999999999")


# ------------------------------------------------------------------------------------ the general rules
def line(ident, fv, cost=None, **cells):
    c = {"adsh": "a", "cik": "1", "ddate": "2026-09-30", "period": "2026-09-30", rd.IDENTIFIER: ident, "Investment Owned, Fair Value": str(fv), **({"Investment Owned, Cost": str(cost)} if cost is not None else {}), **cells}
    return rd.Line(1, "", c)


def reads(*rows):
    return rd.positions(rows, lambda _: "own")


def test_subtotals_are_left_out_because_the_stated_total_says_so():
    rs = reads(line("Alder LLC, First lien", 100, 101), line("Birch Inc., First lien", 200, 199), line("Total software", 300, 300), line("Cedar LP, Common units", 50, 40), line("Total investments", 350, 340))
    c = generic.choose(rs, 350, 340)
    assert c.exact and sorted(rs[i].identifier for i in c.keep) == ["Alder LLC, First lien", "Birch Inc., First lien", "Cedar LP, Common units"]
    assert c.left == [("totals and subtotals printed as lines", 2, 650)]
    named = generic.choose(reads(line("Software", 300, 300), line("Software | Alder LLC", 100, 101), line("Software | Birch Inc.", 200, 199), line("Cedar LP", 50, 40)), 350, 340)
    assert named.exact and named.left == [("subtotals", 1, 300)]


def test_a_total_that_cannot_be_reached_stays_open():
    rs = reads(line("Alder LLC, First lien", 100, 101), line("Birch Inc., First lien", 200, 199))
    c = generic.choose(rs, 777, 780)
    assert not c.exact and len(c.keep) == 2


@pytest.mark.parametrize(("text", "name"), [
    ("Alder Tools, LLC, First Lien Secured Term Loan, 9.80%, due 6/30/2029", "Alder Tools, LLC"), ("Investments-non-controlled/non-affiliated Software Birch Foods Inc. Term Loan", "Birch Foods Inc."),
    ("Cedar Health Holdings, L.P. | Common Units", "Cedar Health Holdings, L.P.")])
def test_a_company_is_taken_from_the_printed_line(text, name):
    assert generic.company_in(text)[0] == name


def test_short_names():
    assert [ingest.short_name(x) for x in ("ARES CAPITAL CORP", "WHITEHORSE FINANCE, INC.", "FS KKR Capital Corp", "Golub Capital BDC, Inc.")] == ["Ares Capital", "Whitehorse Finance", "FS KKR Capital", "Golub Capital BDC"]
