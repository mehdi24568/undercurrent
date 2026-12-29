"""Reading the SEC's data sets: finding them, fetching them, and failing without damage.

A stand-in for sec.gov serves real ZIP archives with invented amounts for a filer that does not exist outside these
tests. Nothing here reaches the network.
"""

from __future__ import annotations

import io
import json
import re
import struct
import threading
import zipfile
from datetime import date

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from undercurrent.config import Settings
from undercurrent.credit import PARSER_VERSION, WHITEHORSE, ingest, sec, service
from undercurrent.credit import reading as rd
from undercurrent.credit.store import Artifact, Check, Filing, Position, RawRow, Refresh, SourceColumn

CIK = "1552198"
HEAD = ["adsh", "cik", "name", "ddate", "qtrs", "form", "filed", "period", "inlineurl", "cstm"]
FV, COST, PCT, TYPE, ISSUER = "Investment Owned, Fair Value", "Investment Owned, Cost", "Investment Owned, Net Assets, Percentage", "Investment, Type" + rd.EE, "Investment, Issuer Name" + rd.EE
SOI = [*HEAD, rd.IDENTIFIER, "Industry Sector Axis", FV, COST, PCT, TYPE, ISSUER, "Investment, Industry Sector" + rd.EE]
SUB = ["adsh", "cik", "name", "form", "period", "fy", "fp", "filed", "accepted", "instance", "inlineurl"]


def tsv(names, rows) -> bytes:
    def cell(v):
        v = "" if v is None else str(v)
        return '"' + v.replace('"', '""') + '"' if any(c in v for c in '"\t') else v
    return "\n".join("\t".join(cell(r.get(n) if isinstance(r, dict) else r[i]) for i, n in enumerate(names)) for r in [names, *rows]).encode() + b"\n"


def archive(filings=(), positions=(), soi_names=SOI, numbers=()) -> bytes:
    """One data set. ``positions``: (accession, period, date, identifier, {column: value})."""
    subs = [dict(adsh=a, cik=CIK, name="TEST FILER", form=form, period=p.replace("-", ""), fy=p[:4], fp="Q1", filed=filed.replace("-", ""), accepted=acc, instance="x_htm.xml", inlineurl=f"https://www.sec.gov/ix?doc=/{a}")
            for a, form, p, filed, acc in filings]
    soi = [{"adsh": a, "cik": CIK, "name": "TEST FILER", "ddate": d, "qtrs": "0", "form": "10-Q", "filed": p, "period": p, rd.IDENTIFIER: i, **cells} for a, p, d, i, cells in positions or ()]
    soi.append({"adsh": "9999999999-26-000001", "cik": "77", "name": "ANOTHER FILER", "ddate": "2026-03-31", "period": "2026-03-31", rd.IDENTIFIER: "Somebody else, Loan", FV: "5"})
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("datasets/sub.tsv", tsv(SUB, subs))
        z.writestr("datasets/soi.tsv", tsv(soi_names, soi) if positions is not None else b"")
        z.writestr("datasets/num.tsv", tsv(["adsh", "tag", "version", "ddate", "qtrs", "uom", "segments", "dimn", "value", "footnote", "footlen"], numbers))
    return out.getvalue()


def loan(fv, cost=None, issuer="AcmeLlcMember", **kw):
    return {FV: fv, COST: cost, PCT: "0.01", TYPE: "http://t#FirstLienSecuredTermLoanMember", ISSUER: f"http://t#{issuer}", **kw}


A1, A2 = "0000000001-26-000001", "0000000001-26-000002"
Q1 = [(A1, "10-Q", "2026-03-31", "2026-05-08", "2026-05-08 16:05:00.0")]
P1 = [(A1, "2026-03-31", "2026-03-31", "Acme, LLC First Lien Secured Term Loan", loan(100, 90))]


class FakeSec:
    """Answers like sec.gov: byte ranges for archives, JSON for the two APIs, 404 for what does not exist."""

    def __init__(self, sets: dict[str, bytes], page: bool = True, folder: int = 0):
        self.sets, self.page, self.folder, self.seen, self.fail = sets, page, folder, [], {}
        self.frames = {}
        self.facts = {"cik": int(CIK), "entityName": "TEST FILER", "facts": {"us-gaap": {}}}

    def __call__(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        self.seen.append((url, req.headers.get("range"), req.headers["user-agent"]))
        queue = next((v for k, v in self.fail.items() if k in url and v), None)
        if queue:
            r = queue.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        if url == sec.CATALOGUE:
            links = "".join(f'<a href="{sec.FOLDERS[self.folder].removeprefix(sec.HOST)}/{n}_bdc.zip">x</a>' for n in self.sets)
            return httpx.Response(200, text=links) if self.page else httpx.Response(403)
        if m := re.fullmatch(re.escape(sec.FOLDERS[self.folder]) + r"/(\w+)_bdc\.zip", url):
            data = self.sets.get(m.group(1))
            if data is None:
                return httpx.Response(404)
            lo, hi = re.fullmatch(r"bytes=(\d*)-(\d*)", req.headers["range"]).groups()
            start, end = (int(lo), min(int(hi or len(data)), len(data) - 1)) if lo else (max(len(data) - int(hi), 0), len(data) - 1)
            return httpx.Response(206, content=data[start:end + 1], headers={"content-range": f"bytes {start}-{end}/{len(data)}", "last-modified": "Wed, 06 May 2026 10:00:00 GMT"})
        if "companyfacts" in url:
            return httpx.Response(200, json=self.facts)
        if m := re.search(r"/frames/us-gaap/(\w+)/([\w-]+)/(\w+)\.json", url):
            data = self.frames.get(m.group(1)) if m.group(3) == "CY2026Q1I" else None
            return httpx.Response(200, json={"data": data}) if data else httpx.Response(404)
        if "submissions" in url:
            return httpx.Response(200, json={"name": "TEST FILER", "tickers": ["TST"], "stateOfIncorporation": "DE", "filings": {}})
        return httpx.Response(404)

    def client(self, **kw) -> sec.SecClient:
        self.pauses = []
        return sec.SecClient("Test suite test@example.org", transport=httpx.MockTransport(self), sleep=self.pauses.append, **kw)


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "SNAPSHOT", tmp_path / "none.zip")
    settings = Settings(UC_DATA_DIR=tmp_path)
    st = service._store(service._path(settings, WHITEHORSE))
    yield st
    st.close()


def run(store, fake, today=date(2026, 6, 15)):
    return service.refresh(store, Settings(), client=fake.client(), today=today)


# ------------------------------------------------------------------------------------ finding data sets
def test_the_latest_set_is_discovered_not_written_down():
    """The newest set is whatever the SEC lists on the day, whether it is quarterly or monthly."""
    fake = FakeSec({"2025q4": b"", "2026_01": b"", "2027_03": b""})
    found, how = fake.client().discover({"2025q4"}, date(2027, 4, 9))
    assert list(found) == ["2026_01", "2027_03"] and how == "the SEC's data-set page"
    assert max(found, key=sec.order) == "2027_03"


def test_without_the_page_later_names_are_tried_in_both_folders():
    fake = FakeSec({"2026_04": archive(), "2026_05": archive()}, page=False, folder=1)
    found, how = fake.client().discover({"2026_03"}, date(2026, 6, 20))
    assert list(found) == ["2026_04", "2026_05"] and all(u.startswith(sec.FOLDERS[1]) for u in found.values())
    assert "naming pattern" in how and "refused" in how  # the reason for the detour is kept
    asked = {u for u, *_ in fake.seen}
    assert not any("2025" in u or "2026_01" in u for u in asked)  # nothing older than what is stored
    assert any("2026_06" in u for u in asked)


def test_sets_are_ordered_by_the_time_they_cover():
    names = ["2026_02", "2025q4", "2026_11", "2022q4", "2026_10", "2025q1"]
    assert sorted(names, key=sec.order) == ["2022q4", "2025q1", "2025q4", "2026_02", "2026_10", "2026_11"]
    assert sec.expected(date(2026, 2, 1))[0] == "2022q4" and sec.expected(date(2026, 2, 1))[-3:] == ["2025q4", "2026_01", "2026_02"]
    assert sec.covers("2026_11") == "filings received in November 2026" and "quarter 3 of 2024" in sec.covers("2024q3")


def test_a_page_without_archives_is_an_error_not_an_empty_answer():
    with pytest.raises(sec.SourceError, match="layout may have changed"):
        FakeSec({}).client().catalogue()


def test_the_library_is_built_from_the_months_that_hold_the_reports():
    early = archive([(A2, "10-Q", "2026-03-31", "2026-04-28", "2026-04-28 16:05:00.0")], [(A2, "2026-03-31", "2026-03-31", "Acme, LLC First Lien Secured Term Loan", loan(100, 90)), (A2, "2026-03-31", "2025-12-31", "Acme, LLC First Lien Secured Term Loan", loan(80, 90))])
    late = archive()  # nobody but a filer without a report in its own list
    fake = FakeSec({"2026_05": late, "2026_04": early, "2026_03": archive()})
    fake.frames = {"InvestmentOwnedAtFairValue": [dict(accn=A2, cik=int(CIK), end="2026-03-31", val=100)]}
    steps = []
    blob = service.make_library(fake.client(), {n: f"{sec.FOLDERS[0]}/{n}_bdc.zip" for n in fake.sets}, lambda text, done, of: steps.append((done, of)))
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        m = json.loads(z.read("manifest.json"))
        assert z.read(f"{CIK}/soi.tsv").count(b"\n") == 1  # the header and one line: the date the report repeats is left out
        assert [d["name"] for d in m["datasets"]] == ["2026_04"] and [(e["cik"], e["dataset"], e["status"], e["fair_value"]) for e in m["lenders"]] == [(CIK, "2026_04", "agrees", 100.0)]
        assert json.loads(z.read("borrowers.json"))[0][0] == "Acme, LLC"
    assert steps[-1][0] < steps[-1][1] and not any("soi" in u for u, *_ in fake.seen)
    assert sum("2026_05" in u for u, *_ in fake.seen) == 2  # its index and its list of filings; not the long table


# ------------------------------------------------------------------------------------ fetching politely
def test_nothing_is_requested_without_a_declared_contact():
    for agent in ("", "   "):
        with pytest.raises(sec.NotDeclared, match="Enter a contact in Settings"):
            sec.SecClient(agent)


def test_the_declared_contact_is_sent_and_requests_are_spaced():
    fake = FakeSec({"2026_04": archive(Q1, P1)})
    c = fake.client()
    c.describe("2026_04", f"{sec.FOLDERS[0]}/2026_04_bdc.zip")
    c.describe("2026_04", f"{sec.FOLDERS[0]}/2026_04_bdc.zip")
    assert {a for *_, a in fake.seen} == {"Test suite test@example.org"}
    assert fake.pauses and max(fake.pauses) <= sec.MIN_INTERVAL


def test_only_sec_addresses_are_read():
    for url in ("https://example.org/a.zip", "http://www.sec.gov/x", "https://www.sec.gov.example.org/x"):
        with pytest.raises(sec.SourceError, match="not an SEC address"):
            FakeSec({}).client().get(url)


def test_a_busy_server_is_asked_again_with_growing_pauses():
    fake = FakeSec({"2026_04": archive()})
    fake.fail["2026_04"] = [httpx.Response(503), httpx.ConnectTimeout("slow"), httpx.Response(429, headers={"retry-after": "7"})]
    assert fake.client().describe("2026_04", f"{sec.FOLDERS[0]}/2026_04_bdc.zip").members
    long = [p for p in fake.pauses if p > sec.MIN_INTERVAL]
    assert long == [1.0, 2.0, 7, 4.0]


def test_it_gives_up_after_a_few_attempts_and_says_what_happened():
    fake = FakeSec({})
    fake.fail["2026_04"] = [httpx.ConnectError("down") for _ in range(9)]
    with pytest.raises(sec.SourceError, match=r"after 4 attempts: no answer from www.sec.gov \(ConnectError\)"):
        fake.client().describe("2026_04", f"{sec.FOLDERS[0]}/2026_04_bdc.zip")
    assert len(fake.fail["2026_04"]) == 5


def test_a_refusal_is_not_repeated():
    fake = FakeSec({})
    fake.fail["2026_04"] = [httpx.Response(403), httpx.Response(200)]
    with pytest.raises(sec.SourceError, match="does not name a contact"):
        fake.client().describe("2026_04", f"{sec.FOLDERS[0]}/2026_04_bdc.zip")
    assert len(fake.seen) == 1


def test_only_the_needed_files_of_an_archive_are_fetched():
    big = io.BytesIO(archive(Q1, P1))
    with zipfile.ZipFile(big, "a", zipfile.ZIP_STORED) as z:
        z.writestr("datasets/pre.tsv", b"\x07" * 3_000_000)
    fake = FakeSec({"2026_04": big.getvalue()})
    c = fake.client()
    x = service.fetch_set(c, "2026_04", f"{sec.FOLDERS[0]}/2026_04_bdc.zip", CIK)
    assert [m.name for m in x.members] == ["sub.tsv", "soi.tsv"]
    assert c.received < 200_000 < len(big.getvalue())
    assert all(r for _, r, _ in fake.seen)


def test_a_damaged_file_is_rejected():
    data = bytearray(archive(Q1, P1))
    at = data.find(b"datasets/soi.tsv") + len("datasets/soi.tsv") + 12
    data[at] ^= 0xFF
    fake = FakeSec({"2026_04": bytes(data)})
    c = fake.client()
    remote = c.describe("2026_04", f"{sec.FOLDERS[0]}/2026_04_bdc.zip")
    with pytest.raises((sec.SourceError, Exception)) as e:
        c.member(remote, "soi.tsv")
    assert "checksum" in str(e.value) or "decompress" in str(e.value)


def test_a_wrong_checksum_is_rejected():
    raw = archive(Q1, P1)
    at = raw.rfind(b"datasets/soi.tsv") - 46 + 16  # the CRC in the archive's index
    bad = raw[:at] + struct.pack("<I", 1) + raw[at + 4:]
    c = FakeSec({"2026_04": bad}).client()
    with pytest.raises(sec.SourceError, match="arrived damaged"):
        c.member(c.describe("2026_04", f"{sec.FOLDERS[0]}/2026_04_bdc.zip"), "soi.tsv")


# ------------------------------------------------------------------------------------ refreshing the store
def test_a_refresh_stores_lines_and_derives_positions(store):
    r = run(store, FakeSec({"2026_05": archive(Q1, P1)}))
    assert r["status"] == "completed" and r["found"] == ["2026_05"]
    with store.session() as s:
        p = s.execute(select(Position)).scalar_one()
        assert (p.fair_value, p.cost, p.schedule, p.kind, p.current) == (100.0, 90.0, "own", "first_lien", True)
        assert s.execute(select(func.count()).select_from(RawRow)).scalar_one() == 2  # one filing line, one position line; the other filer is not kept
        a = s.execute(select(Artifact).where(Artifact.member == "soi.tsv")).scalar_one()
        assert (a.lines_total, a.lines_kept, a.origin, a.parser_version) == (2, 1, "network", PARSER_VERSION) and len(a.checksum) == 8


def test_a_second_refresh_fetches_nothing_again(store):
    fake = FakeSec({"2026_05": archive(Q1, P1)})
    run(store, fake)
    fake.seen.clear()
    r = run(store, fake)
    assert r["message"] == "No newer data set has been published" and not any("_bdc.zip" in u for u, *_ in fake.seen)


def test_a_new_period_adds_to_the_history(store):
    fake = FakeSec({"2026_05": archive(Q1, P1)})
    run(store, fake)
    fake.sets["2026_08"] = archive([(A2, "10-Q", "2026-06-30", "2026-08-07", "2026-08-07 08:00:00.0")], [(A2, "2026-06-30", "2026-06-30", "Acme, LLC First Lien Secured Term Loan", loan(70, 90))])
    run(store, fake, date(2026, 9, 1))
    with store.session() as s:
        assert [(f.period, f.accession) for f in s.execute(select(Filing).order_by(Filing.period)).scalars()] == [("2026-03-31", A1), ("2026-06-30", A2)]
        assert [p.fair_value for p in s.execute(select(Position).order_by(Position.as_of)).scalars()] == [100.0, 70.0]


@pytest.mark.parametrize("breakage", ["network", "layout", "cells"])
def test_a_failed_refresh_changes_nothing_and_says_why(store, breakage):
    fake = FakeSec({"2026_05": archive(Q1, P1)})
    run(store, fake)
    good = archive([(A2, "10-Q", "2026-06-30", "2026-08-07", "2026-08-07 08:00:00.0")], [(A2, "2026-06-30", "2026-06-30", "Acme, LLC First Lien Secured Term Loan", loan(70))])
    if breakage == "network":
        fake.sets |= {"2026_07": archive(), "2026_08": good}
        fake.fail["2026_07"] = [httpx.ReadTimeout("x") for _ in range(9)]
        expect = "after 4 attempts"
    elif breakage == "layout":
        fake.sets["2026_08"] = archive([(A2, "10-Q", "2026-06-30", "2026-08-07", "2026-08-07 08:00:00.0")], [(A2, "2026-06-30", "2026-06-30", "x", {})], soi_names=["accession", *SOI[1:]])
        expect = "layout of the file has changed"
    else:
        z = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(good)) as src, zipfile.ZipFile(z, "w") as out:
            for n in src.namelist():
                d = src.read(n)
                out.writestr(n, d.replace(b"\nadsh", b"\nadsh") if "soi" not in n else d.split(b"\n")[0] + b"\n" + d.split(b"\n")[1] + b"\textra\n")
        fake.sets["2026_08"] = z.getvalue()
        expect = "cells, the header has"
    with store.session() as s:
        before = [s.execute(select(func.count()).select_from(t)).scalar_one() for t in (Artifact, RawRow, Position, Check)]
    with pytest.raises(sec.SourceError, match=expect):
        run(store, fake, date(2026, 9, 1))
    with store.session() as s:
        assert [s.execute(select(func.count()).select_from(t)).scalar_one() for t in (Artifact, RawRow, Position, Check)] == before
        last = s.execute(select(Refresh).order_by(Refresh.id.desc())).scalars().first()
        assert last.status == "failed" and re.search(expect, last.message)


def test_two_refreshes_cannot_run_at_once(store):
    held, done = threading.Event(), threading.Event()

    def hold():
        with store.lock:
            held.set()
            done.wait(10)
    other = threading.Thread(target=hold)
    other.start()
    held.wait(10)
    try:
        with pytest.raises(sec.SourceError, match="already running"):
            run(store, FakeSec({}))
    finally:
        done.set()
        other.join()


def test_an_empty_published_file_is_kept_on_record(store):
    """The SEC's archive for June 2026 holds an empty schedule file. That is a fact about the source, not a failure."""
    fake = FakeSec({"2026_05": archive(Q1, P1), "2026_06": archive(positions=None)})
    run(store, fake, date(2026, 7, 1))
    with store.session() as s:
        a = s.execute(select(Artifact).where(Artifact.name == "2026_06", Artifact.member == "soi.tsv")).scalar_one()
        assert (a.lines_total, a.note) == (0, "The published file is empty.")


def test_new_columns_are_kept_and_reported(store):
    """The SEC adds columns as filers use new tags. Unknown ones are stored with the line and listed for review."""
    run(store, FakeSec({"2026_05": archive(Q1, P1)}))
    extra = "Investment, Something Nobody Has Seen"
    more = [(A2, "2026-06-30", "2026-06-30", "Acme, LLC First Lien Secured Term Loan", loan(70, **{extra: "kept as it is"}))]
    run(store, FakeSec({"2026_05": archive(Q1, P1), "2026_08": archive([(A2, "10-Q", "2026-06-30", "2026-08-07", "2026-08-07 08:00:00.0")], more, soi_names=[extra, *SOI][::-1])}), date(2026, 9, 1))
    with store.session() as s:
        c = s.get(SourceColumn, extra)
        assert (c.field, c.first_seen, c.values) == (None, "2026_08", 1)
        assert s.get(SourceColumn, FV).field == "fair_value" and s.get(SourceColumn, FV).datasets == 2
        p = s.execute(select(Position).where(Position.accession == A2)).scalar_one()
        assert p.fair_value == 70.0  # columns are found by name, whatever their order
        assert s.get(RawRow, p.raw_ids[0]).cells[extra] == "kept as it is"


def test_source_records_cannot_be_changed_or_removed(store):
    run(store, FakeSec({"2026_05": archive(Q1, P1)}))
    for sql in ("UPDATE raw_row SET cells = '{}'", "DELETE FROM raw_row", "UPDATE artifact SET checksum = 'x'", "DELETE FROM artifact"):
        with pytest.raises(DBAPIError), store.session() as s:
            s.execute(text(sql))


def test_a_corrected_data_set_is_added_beside_the_old_one(store):
    """The SEC republishes archives. The newer version is read; the older one stays on record."""
    fake = FakeSec({"2026_05": archive(Q1, P1)})
    run(store, fake)
    x = service.fetch_set(FakeSec({"2026_05": archive(Q1, [(*P1[0][:4], loan(101, 90))])}).client(), "2026_05", f"{sec.FOLDERS[0]}/2026_05_bdc.zip", CIK)
    with store.session() as s:
        assert ingest.record(s, x) == 1  # only the schedule differs
        s.flush()
        ingest.derive(s, CIK)
        assert s.execute(select(Position.fair_value)).scalar_one() == 101.0
        assert s.execute(select(func.count()).select_from(Artifact).where(Artifact.member == "soi.tsv")).scalar_one() == 2


# ------------------------------------------------------------------------------------ the numeric table
def test_the_ownership_share_comes_from_the_numeric_table(store):
    from undercurrent.credit.views import Reader
    n = dict(adsh=A1, tag="EquityMethodInvestmentOwnershipPercentage", version="us-gaap/2025", ddate="20260331", qtrs="0", uom="pure", segments="x=y;", value="0.6571")
    run(store, FakeSec({"2026_05": archive(Q1, P1, numbers=[n, dict(n, tag="Other", value="9"), dict(n, adsh="9999999999-26-000001")])}))
    with store.session() as s:
        assert Reader(s).report().ownership.value == 0.6571


# ------------------------------------------------------------------------------------ checking the original
INSTANCE = """<?xml version="1.0"?><xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:d="http://xbrl.org/2006/xbrldi" xmlns:g="http://fasb.org/us-gaap/2025">
<context id="c1"><entity><identifier scheme="x">1</identifier><segment><d:typedMember dimension="us-gaap:InvestmentIdentifierAxis"><g:x>Acme, LLC First Lien Secured Term Loan</g:x></d:typedMember></segment></entity>
<period><instant>2026-03-31</instant></period></context>
<context id="c0"><entity><identifier scheme="x">1</identifier></entity><period><instant>2026-03-31</instant></period></context>
<g:InvestmentOwnedAtFairValue contextRef="c1" unitRef="USD" decimals="-3">{fv}</g:InvestmentOwnedAtFairValue>
<g:InvestmentOwnedAtCost contextRef="c1" unitRef="USD" decimals="-3">90</g:InvestmentOwnedAtCost>
<g:InvestmentOwnedAtFairValue contextRef="c0" unitRef="USD" decimals="-3">100</g:InvestmentOwnedAtFairValue></xbrl>"""


@pytest.mark.parametrize(("fv", "status", "same"), [("100", "agrees", 2), ("101", "difference", 1)])
def test_positions_are_compared_with_the_original_document(store, fv, status, same):
    fake = FakeSec({"2026_05": archive(Q1, P1)})
    run(store, fake)
    with store.session() as s:
        assert s.execute(select(Check.status).where(Check.code == "original")).scalar_one() == "outstanding"  # never presented as done
    fake.fail["Archives"] = [httpx.Response(200, content=INSTANCE.replace("{fv}", fv).encode())]
    r = service.verify_original(store, Settings(), A1, client=fake.client())
    assert (r["same"], r["compared"]) == (same, 2) and r["url"].endswith("/x_htm.xml")
    with store.session() as s:
        ingest.derive(s, CIK)  # a later refresh keeps the result
        c = s.execute(select(Check).where(Check.code == "original")).scalar_one()
        assert c.status == status and ("100 here, 101 there" in c.note) == (status == "difference")


def test_a_document_with_entity_declarations_is_not_read():
    from undercurrent.credit.original import read_instance
    with pytest.raises(sec.SourceError, match="declares entities"):
        read_instance(b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>', "2026-03-31")


# ------------------------------------------------------------------------------------ the register of legal entities
def test_a_register_match_is_a_candidate_until_something_confirms_it(store):
    from undercurrent.credit.store import Candidate, Issuer
    run(store, FakeSec({"2026_05": archive(Q1, P1)}))

    def answer(req):
        name = req.url.params["filter[entity.legalName]"]
        hit = lambda n, j: {"attributes": {"lei": f"LEI-{n[:4]}-{j}", "entity": {"legalName": {"name": n}, "jurisdiction": j, "status": "ACTIVE"}}}  # noqa: E731
        rows = {"Acme, LLC": [hit("Acme LLC", "US-TX"), hit("Acme LLC Holdings", "US-DE")], "TEST FILER": [hit("Test Filer", "US-DE")]}
        return httpx.Response(200, json={"data": rows.get(name, [])})

    with store.session() as s:
        acme = s.execute(select(Issuer.key)).scalar_one()
    got = service.look_up_identifiers({acme: "Acme, LLC", f"filer:{CIK}": "TEST FILER"}, pause=0, transport=httpx.MockTransport(answer))
    assert [h["legal_name"] for h in got["found"][acme]] == ["Acme LLC"]  # a longer name is a different name
    with store.session() as s:
        service.record_identifiers(s, json.loads(json.dumps(got)), service.GLEIF, service.now(), "network")
        c = {x.issuer_key: x for x in s.execute(select(Candidate).where(Candidate.scheme == "lei")).scalars()}
        assert not c[acme].confirmed and "not confirmed" in c[acme].basis
        assert c[f"filer:{CIK}"].confirmed and "state of incorporation" in c[f"filer:{CIK}"].basis
