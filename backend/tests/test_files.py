"""Files as people really have them: any encoding, any delimiter, any layout. Every table here is written by the test, with
made-up companies, so the right answer is known."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import sqlite3
import zipfile
from datetime import date, datetime

import httpx
import openpyxl
import pytest

from undercurrent import workspace as ws
from undercurrent.config import Settings
from undercurrent.credit import service, views
from undercurrent.files import importer, read, shape, xlsx
from undercurrent.files.read import Unreadable

LOANS = [["Borrower", "Facility type", "Industry", "Maturity", "Spread", "All-in rate", "Principal", "Cost", "Fair value"],
         ["Alder Tools LLC", "First lien term loan", "Machinery", "2029-06-30", "5.50%", "9.80%", "1,000,000", "990,000", "985,000"],
         ["Birch Foods Inc.", "Second lien term loan", "Food", "2028-03-15", "8.25%", "12.55%", "500,000", "495,000", "300,000"],
         ["Cedar Health LP", "Class A units", "Health care", "", "", "", "", "100,000", "180,000"]]


def csv_of(rows, sep=",", enc="utf-8"):
    return "\r\n".join(sep.join(f'"{c}"' if sep in str(c) else str(c) for c in r) for r in rows).encode(enc)


@pytest.fixture
def home(tmp_path):
    s = Settings(UC_DATA_DIR=tmp_path / "d", UC_ONLINE=False)
    yield s
    service.close_stores()
    ws.close_all()
    importer.forget()


def put(home, name, data):
    f = importer.keep(home, name, data)
    importer.remember(home, f["file"], f["name"])
    return f, importer.look(home, f["file"], f["best"])


def take(home, file, data, **kw):
    f, seen = put(home, file, data)
    o = dict(header=seen["header"], roles=seen["roles"], scale=seen["scale"], currency=seen["currency"] or "USD", as_of=seen["as_of"] or "2026-09-30", name="Test book", destination=seen["destination"]) | kw
    return importer.commit_portfolio(home, f["file"], f["best"], o) if o["destination"] == "portfolio" else importer.commit_table(home, f["file"], f["best"], o)


# ------------------------------------------------------------------------------------ opening files
def workbook(rows, sheet="Loans", **extra) -> bytes:
    b = openpyxl.Workbook()
    b.active.title = sheet
    for r in rows:
        b.active.append(r)
    for n, rs in extra.items():
        w = b.create_sheet(n)
        for r in rs:
            w.append(r)
    out = io.BytesIO()
    b.save(out)
    return out.getvalue()


def ods(rows) -> bytes:
    def cell(c):
        if isinstance(c, (int, float)):
            return f'<table:table-cell office:value-type="float" office:value="{c}"><text:p>{c}</text:p></table:table-cell>'
        return f'<table:table-cell office:value-type="string"><text:p>{c}</text:p></table:table-cell>' if c else "<table:table-cell/>"
    body = "".join("<table:table-row>" + "".join(map(cell, r)) + '<table:table-cell table:number-columns-repeated="1000"/></table:table-row>' for r in rows)
    ns = 'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
    empty = '<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:number-columns-repeated="1024"/></table:table-row>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        z.writestr("content.xml", f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {ns}><office:body><office:spreadsheet><table:table table:name="Loans">{body}{empty}</table:table></office:spreadsheet></office:body></office:document-content>')
    return out.getvalue()


def sqlite_of(rows, tmp_path) -> bytes:
    p = tmp_path / "x.db"
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE loans (" + ", ".join(f'"{h}" TEXT' for h in rows[0]) + ")")
    c.executemany(f"INSERT INTO loans VALUES ({','.join('?' * len(rows[0]))})", rows[1:])
    c.commit()
    c.close()
    return p.read_bytes()


def html_of(rows) -> bytes:
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows[1:])
    return ("<html><body><p>Report</p><table><tr>" + "".join(f"<th>{c}</th>" for c in rows[0]) + "</tr>" + body + "</table></body></html>").encode()


def zipped(name, data) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(name, data)
        z.writestr("readme.pdf", b"%PDF-1.7")
        z.writestr("__MACOSX/._x", b"junk")
    return out.getvalue()


def records(rows):
    return [dict(zip(rows[0], r, strict=True)) for r in rows[1:]]


def xml_of(rows) -> bytes:
    def tag(h):
        return h.replace(" ", "_").replace("-", "_")
    loans = "".join("<loan>" + "".join(f"<{tag(h)}>{c}</{tag(h)}>" for h, c in r.items()) + "</loan>" for r in records(rows))
    return f"<?xml version='1.0'?><book><asOf>2026</asOf><loans>{loans}</loans></book>".encode()


FORMS = {
    "comma.csv": lambda _: csv_of(LOANS), "semicolon.csv": lambda _: csv_of(LOANS, ";"), "tab.tsv": lambda _: csv_of(LOANS, "\t"), "pipe.txt": lambda _: csv_of(LOANS, "|"),
    "bom.csv": lambda _: b"\xef\xbb\xbf" + csv_of(LOANS), "utf16.csv": lambda _: csv_of(LOANS, "\t").decode().encode("utf-16"), "utf16-no-mark.csv": lambda _: csv_of(LOANS, "\t").decode().encode("utf-16-le"),
    "hint.csv": lambda _: b"sep=;\r\n" + csv_of(LOANS, ";"), "old-mac.csv": lambda _: csv_of(LOANS).replace(b"\r\n", b"\r"), "wrong-name.pdf": lambda _: csv_of(LOANS), "no-ending": lambda _: csv_of(LOANS),
    "book.xlsx": lambda _: workbook(LOANS), "book.ods": lambda _: ods(LOANS), "excel-is-html.xls": lambda _: html_of(LOANS), "page.html": lambda _: html_of(LOANS),
    "records.json": lambda _: json.dumps(records(LOANS)).encode(), "nested.json": lambda _: json.dumps({"asOf": "2026-09-30", "data": {"loans": records(LOANS)}}).encode(),
    "lines.jsonl": lambda _: "\n".join(map(json.dumps, records(LOANS))).encode(), "columns.json": lambda _: json.dumps({h: [r[i] for r in LOANS[1:]] for i, h in enumerate(LOANS[0])}).encode(),
    "store.sqlite": lambda tmp: sqlite_of(LOANS, tmp), "packed.csv.gz": lambda _: gzip.compress(csv_of(LOANS)), "packed.zip": lambda _: zipped("q3/loans.csv", csv_of(LOANS)),
    "book-in.zip": lambda _: zipped("loans.xlsx", workbook(LOANS)), "records.xml": lambda _: xml_of(LOANS),
}


@pytest.mark.parametrize("name", FORMS)
def test_the_same_loans_are_read_from_every_format(name, home, tmp_path):
    data = FORMS[name](tmp_path)
    _, seen = put(home, name, data)
    assert seen["destination"] == "portfolio" and seen["rows"] == 3, (seen["header"], seen["columns"])
    col = {c["index"]: c["name"] for c in seen["columns"]}
    got = {k: col[v].replace("_", " ") for k, v in seen["roles"].items()}
    assert got["company"] == "Borrower" and got["value"] == "Fair value" and got["cost"] == "Cost" and got["principal"] == "Principal"
    assert got["maturity"] == "Maturity" and got["industry"] == "Industry" and got["spread"] == "Spread"
    r = take(home, name, data)
    assert r["taken"] == 3 and r["value"] == 1_465_000 and r["companies"] == 3
    with service.open_store(r["portfolio"]["id"], home).session() as s:
        rows = {p["name"]: p for p in views.Reader(s).positions()["rows"]}
    a = rows["Alder Tools LLC"]
    assert (a["kind"], a["maturity"], round(a["spread"], 6), round(a["rate"], 6), a["principal"], a["cost"], a["fair_value"]) == ("first_lien", "2029-06-30", 0.055, 0.098, 1e6, 990_000, 985_000)
    assert rows["Birch Foods Inc."]["kind"] == "second_lien" and rows["Cedar Health LP"]["kind"] == "equity" and rows["Cedar Health LP"]["maturity"] is None


def test_a_single_column_and_a_fixed_width_report_are_tables_too():
    s = read.read("x.txt", b"amount\n1\n2\n3\n")[0]
    assert s.rows == [["amount"], ["1"], ["2"], ["3"]]
    printed = "Company            Value      Maturity\nAlder Tools LLC    1,200.50   2029-06-30\nBirch Foods Inc.     300.00   2028-03-15\n"
    assert read.read("report.prn", printed.encode())[0].rows[1] == ["Alder Tools LLC", "1,200.50", "2029-06-30"]


@pytest.mark.parametrize(("name", "data", "said"), [
    ("a.pdf", b"%PDF-1.4 ...", "a PDF"), ("a.parquet", b"PAR1abc", "Parquet"), ("a.png", b"\x89PNG\r\n", "a picture"), ("a.csv", b"", "empty"), ("a.csv", b"  \r\n ", "empty"), ("a.bin", bytes(range(1, 32)) * 50, "not a text file"),
    ("a.xlsx", b"PK\x03\x04 broken", "damaged"), ("a.gz", b"\x1f\x8b\x08 broken", "damaged"), ("a.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 nothing", "old Excel workbook"), ("a.html", b"<html><body>No table</body></html>", "no table"),
    ("a.json", b'{"a": [1, 2,\n "b"', "damaged"), ("a.zip", zipped("only.pdf", b"%PDF"), "Nothing in this archive"), ("a.xml", b"<?xml version='1.0'?><!DOCTYPE a [<!ENTITY b 'x'>]><a>&b;</a>", "entities")])
def test_what_cannot_be_read_is_refused_with_a_reason(name, data, said):
    with pytest.raises(Unreadable, match=said):
        read.read(name, data)


def test_the_fast_workbook_reader_agrees_with_the_library():
    b = openpyxl.Workbook()
    w = b.active
    rows = [["Text", "Whole", "Part", "Day", "Moment", "Yes", None, "Last"], ["a & b <c>", 12, 0.125, date(2026, 9, 30), datetime(2026, 9, 30, 14, 5), True, None, "é"], [None, -3, 1e-9, date(1999, 12, 31), None, False, None, 7]]
    for r in rows:
        w.append(r)
    w["C2"].number_format = "0.00%"
    w["B2"].number_format = '#,##0 "days"'
    b.create_sheet("Second")["C5"] = "far"
    out = io.BytesIO()
    b.save(out)
    sheets = xlsx.workbook(out.getvalue())
    assert [n for n, _ in sheets] == ["Sheet", "Second"] and sheets[0][1][0][:6] == rows[0][:6] and sheets[0][1][1] == rows[1] and sheets[0][1][2] == rows[2]
    assert sheets[1][1][4] == [None, None, "far"] and len(sheets[1][1]) == 5


# ------------------------------------------------------------------------------------ numbers and dates
@pytest.mark.parametrize(("cells", "want", "sure"), [
    (["1,234.56", "1,000"], [1234.56, 1000], True), (["1.234,56", "1.000"], [1234.56, 1000], True), (["1 234,56", "12"], [1234.56, 12], True), (["1'234.50"], [1234.5], True), (["(1,234.5)", "-3", "3-"], [-1234.5, -3, -3], True),
    (["$1,234.10", "€ 5", "USD 7.25", "9 EUR"], [1234.1, 5, 7.25, 9], True), (["12.5%", "7%"], [0.125, 0.07], True), (["250 bps"], [0.025], True), (["1.5m", "2bn", "3k"], [1.5e6, 2e9, 3e3], True), (["1.2E+06"], [1.2e6], True),
    (["1.234", "5.678"], [1.234, 5.678], False), (["1,234", "5,678", "9,012"], [1234, 5678, 9012], True), (["0,5", "1,25"], [0.5, 1.25], True), (["12.500,00", "3,5"], [12500, 3.5], True), (["1,234.0*", "5 (1)"], [1234, 5], True)])
def test_amounts_are_read_the_way_their_column_writes_them(cells, want, sure):
    style = shape.number_style(cells)
    assert [shape.number(c, style) for c in cells] == pytest.approx(want) and style.sure == sure


@pytest.mark.parametrize("cell", ["n/a", "-", "—", "", None, float("nan"), "#REF!", "N.A."])
def test_nothing_stated_stays_nothing(cell):
    assert shape.absent(cell) and shape.column(0, "x", [cell, "1"], [1, 2]).values[0] is None


@pytest.mark.parametrize(("cells", "want", "sure"), [
    (["31/12/2026", "03/04/2026"], ["2026-12-31", "2026-04-03"], True), (["12/31/2026", "03/04/2026"], ["2026-12-31", "2026-03-04"], True), (["03/04/2026", "05/06/2026"], ["2026-03-04", "2026-05-06"], False), (["03.04.2026"], ["2026-04-03"], True),
    (["30 Sep 2026", "1-Oct-26"], ["2026-09-30", "2026-10-01"], True), (["September 30, 2026"], ["2026-09-30"], True), (["Sep-29", "Oct 2030"], ["2029-09-30", "2030-10-31"], True), (["20260930"], ["2026-09-30"], True),
    (["Q3 2026", "2026Q4"], ["2026-09-30", "2026-12-31"], True), (["2026-09-30T14:00:00Z"], ["2026-09-30"], True), (["9/2029"], ["2029-09-30"], True), (["30 septembre 2026", "1 août 2027"], ["2026-09-30", "2027-08-01"], True)])
def test_days_are_read_the_way_their_column_writes_them(cells, want, sure):
    style = shape.date_style(cells)
    assert [shape.a_date(c, style) for c in cells] == want and style.sure == sure


def test_a_date_that_does_not_exist_is_reported_not_repaired():
    c = shape.column(0, "Maturity", ["2026-02-28", "2026-02-30", "2027-01-01", "2028-01-01", "2029-01-01", "2030-01-01"], [2, 3, 4, 5, 6, 7])
    assert c.type == "date" and c.values[1] is None and c.bad == [(3, "2026-02-30")]


def test_codes_keep_their_zeros_and_excel_day_numbers_become_days():
    assert shape.column(0, "Loan ID", ["00123", "00456"], [1, 2]).values == ["00123", "00456"]
    assert shape.column(0, "Maturity date", [46295, 46660], [1, 2]).values == ["2026-09-30", "2027-09-30"]
    assert shape.column(0, "Amount", [46295, 46660], [1, 2]).values == [46295, 46660]


def test_the_header_is_found_below_titles_and_without_one_the_columns_are_numbered():
    rows = [["Quarterly report"], ["As of September 30, 2026", None], ["(in thousands)"], [], ["Company", "Fair Value", "Cost"], ["Alder", "10", "11"], ["Birch", "20", "21"]]
    s = read._usable([read.Sheet("x", rows)])[0]
    x = shape.shape(s)
    assert s.number(x.header) == 5 and [c.name for c in x.columns] == ["Company", "Fair Value", "Cost"] and x.lines == [6, 7] and shape.suggest_scale(x, 1) == 1000
    bare = shape.shape(read.Sheet("x", [["Alder", "10"], ["Birch", "20"], ["Cedar", "30"]]))
    assert bare.header is None and [c.name for c in bare.columns] == ["Column 1", "Column 2"] and len(bare.lines) == 3


def test_a_remark_beside_a_long_table_is_told_and_is_not_a_column():
    body = [[f"Company {i}", str(100 + i)] for i in range(60)]
    x = shape.shape(read.Sheet("x", [["Company", "Fair Value"], *body[:59], [*body[59], "", "(1) Unaudited. See the notes."]]))
    assert [c.name for c in x.columns] == ["Company", "Fair Value"] and x.beside == ["(1) Unaudited. See the notes."] and len(x.lines) == 60
    # a short table keeps it, and so does a column that holds figures or was named
    assert len(shape.shape(read.Sheet("x", [["Company", "Fair Value"], *body[:4], ["Alder", "1", "on hold"]])).columns) == 3
    assert len(shape.shape(read.Sheet("x", [["Company", "Fair Value"], *body[:59], ["Alder", "1", "12.5"]])).columns) == 3
    assert len(shape.shape(read.Sheet("x", [["Company", "Fair Value", "Remark"], *body[:59], ["Alder", "1", "on hold"]])).columns) == 3


def test_the_company_is_only_guessed_from_a_column_that_names_many():
    rows = [["Label", "Fair Value", "State"], *[[f"Alder {i}" if i % 2 else f"Birch {i}", str(i + 1), "open"] for i in range(10)]]
    assert shape.suggest(shape.shape(read.Sheet("x", rows)).columns)["company"] == 0
    sparse = [["Hint", "Fair Value", "State"], *[["seen" if i == 3 else "", str(i + 1), "open"] for i in range(10)]]
    assert "company" not in shape.suggest(shape.shape(read.Sheet("x", sparse)).columns)


# ------------------------------------------------------------------------------------ tables as public services write them
def seen_in(name, text):
    s = max(read._usable(read.read(name, text.encode())), key=lambda s: len(s.rows))
    return s, shape.shape(s)


def test_the_header_is_found_below_a_description_with_two_columns():
    s, x = seen_in("population.csv", 'Data Source,World Tables,\n\nLast Updated Date,2026-12-15,\n\nCountry Name,Country Code,Indicator,2019,2020,2021\nAlderland,ALD,Population,100,110,121\nBirchland,BIR,Population,50,,52\n')
    assert s.number(x.header) == 5 and [c.name for c in x.columns] == ["Country Name", "Country Code", "Indicator", "2019", "2020", "2021"] and x.columns[4].values == [110, None]
    s, x = seen_in("rates.csv", '"CubeId";"rates"\n"PublishingDate";"2026-12-28 14:30"\n\n"Date";"D0";"Value"\n"2026-10";"ON";"0.45"\n"2026-10";"1W";""\n"2026-11";"ON";"0.44"\n"2026-11";"1W";"0.47"\n')
    assert s.number(x.header) == 4 and [c.type for c in x.columns] == ["date", "text", "number"] and x.columns[0].values[0] == "2026-10-31"


def test_a_line_of_repeated_codes_is_never_taken_for_the_header():
    lines = "".join(f"EXR.D.USD,D,USD,EUR,SP00,A,2026-12-{d:02d},1.1{d}\n" for d in range(1, 9))
    _, x = seen_in("fx.csv", "KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE\n" + lines)
    assert x.header == 0 and len(x.lines) == 8 and [(c.name, c.type) for c in x.columns][-2:] == [("TIME_PERIOD", "date"), ("OBS_VALUE", "number")]


def test_years_can_name_columns_but_a_line_of_values_is_not_a_header():
    _, x = seen_in("jobless.tsv", "freq,geo\\TIME_PERIOD\t2023 \t2024 \t2025 \nA,AL\t7.1 \t6.8 b\t: \nA,BI\t5.5 \t: \t5.1 \nA,CE\t9.0 e\t8.7 \t8.5 \n")
    assert x.header == 0 and [c.name for c in x.columns][1:] == ["2023", "2024", "2025"] and x.columns[1].values == [7.1, 5.5, 9.0] and x.columns[2].values == [6.8, None, 8.7]
    assert seen_in("bare.csv", "2023,5\n2024,6\n2025,7\n")[1].header is None


@pytest.mark.parametrize(("cells", "want", "remarks"), [
    (["5.2 b", "5.1", "4.9", "5.0"], [5.2, 5.1, 4.9, 5.0], "b"), (["1.2b", "3.4b", "900m"], [1.2e9, 3.4e9, 9e8], ""), (["1500000", "2.1m", "1800000"], [1.5e6, 2.1e6, 1.8e6], ""), (["7.5", "7.7 ep", "8.0"], [7.5, 7.7, 8.0], "ep")])
def test_a_letter_behind_a_figure_is_a_remark_or_a_size(cells, want, remarks):
    style = shape.number_style(cells)
    assert [shape.number(c, style) for c in cells] == pytest.approx(want) and style.remarks == remarks


def test_records_are_found_wherever_json_keeps_them():
    rows = [{"country": {"id": "AL", "value": "Alderland"}, "date": str(y), "value": 10 * y} for y in (2025, 2024, 2023)]
    s = read.read("x.json", json.dumps([{"page": 1, "total": 3}, rows]).encode())
    assert len(s) == 1 and s[0].rows[0] == ["country.id", "country.value", "date", "value"] and len(s[0].rows) == 4
    quote = {"chart": {"result": [{"meta": {"symbol": "X"}, "timestamp": [1766966400, 1767052800, 1767139200], "indicators": {"quote": [{"open": [1, 2, 3], "close": [2, 3, None]}], "adjclose": [{"adjclose": [2, 3, 4]}]}}], "error": None}}
    s = read.read("x.json", json.dumps(quote).encode())
    assert len(s) == 1 and s[0].rows[:2] == [["timestamp", "open", "close", "adjclose"], [1766966400, 1, 2, 2]] and s[0].rows[3][2] is None
    with pytest.raises(Unreadable, match="no list of records"):
        read.read("x.json", b"[]")


def test_a_time_of_day_is_kept_where_it_tells_lines_apart(home):
    start = 1_767_225_600  # 1 January 2026, 00:00 in UTC
    for unit in (1, 1000):
        x = shape.shape(read.read("candles.json", json.dumps([[(start + 3600 * k) * unit, 100 + k, 7] for k in range(30)]).encode())[0])
        c = x.columns[0]
        assert x.header is None and c.type == "date" and c.moments[1] == "2026-01-01T01:00:00" and c.values[25] == "2026-01-02" and "UTC" in c.note
    assert shape.column(0, "Shares", [1_767_225_600, 1_767_225_660, 1_767_225_720], [1, 2, 3]).type == "number"  # a large amount is not a time
    assert shape.column(0, "Day", ["2026-01-01 00:00", "2026-01-02 00:00"], [1, 2]).moments is None
    assert shape.column(0, "Day", ["1/2/2026 3:15 PM", "1/2/2026 12:05 AM", "1/20/2026 9:00 am"], [1, 2, 3]).moments == ["2026-01-02T15:15:00", "2026-01-02T00:05:00", "2026-01-20T09:00:00"]

    rows = [["Time", "Price"], *[[f"2026-01-0{1 + k // 24} {k % 24:02d}:30:00", str(100 + k)] for k in range(30)]]
    t = take(home, "ticks.csv", csv_of(rows))["table"]
    assert t["kind"] == "series" and t["columns"][0]["timed"] and importer.series(home, t["id"], "c0", ["c1"])["lines"][0]["points"][1] == ["2026-01-01T01:30:00", 101]
    assert importer.rows(home, t["id"], [dict(column="c0", op="eq", value="2026-01-02")])["total"] == 6 and importer.rows(home, t["id"], [dict(column="c0", op="le", value="2026-01-01")])["total"] == 24
    assert [p["count"] for p in importer.group(home, t["id"], "c0", "c1", "avg", [], "day")["points"]] == [24, 6]


def test_a_column_of_years_is_a_time_axis_and_accounting_years_are_names():
    c = shape.column(0, "Year", ["2023", "2024", "2025"], [1, 2, 3])
    assert c.type == "date" and c.values[0] == "2023-12-31" and "years" in c.note
    assert shape.column(0, "Year", ["2025", "2023", "2025"], [1, 2, 3]).type == "number"
    assert shape.column(0, "Period", ["2010-11", "2011-12", "2012-13"], [1, 2, 3]).values == ["2010-11", "2011-12", "2012-13"]
    assert shape.column(0, "Period", ["2010-10", "2010-11", "2010-12"], [1, 2, 3]).values == ["2010-10-31", "2010-11-30", "2010-12-31"]
    assert shape.column(0, "TIME_PERIOD", ["2025M11", "2025M12"], [1, 2]).values == ["2025-11-30", "2025-12-31"]


def test_a_web_table_keeps_its_columns_when_cells_reach_over_several_lines():
    page = """<table><tr><th>Date<th>Company<th>Amount<th>Remark
        <tr><td rowspan=2>2026-09-30<td>Alder<style>.x{color:red}</style><td rowspan="2">1,500.00<td>first
        <tr><td>Birch<td>second
        <tr><td>2026-10-01</td><td colspan="2">Cedar</td><td>third</td></tr></table>"""
    assert read.read("x.html", page.encode())[0].rows == [["Date", "Company", "Amount", "Remark"], ["2026-09-30", "Alder", "1,500.00", "first"], ["2026-09-30", "Birch", None, "second"], ["2026-10-01", "Cedar", None, "third"]]


def test_values_deep_inside_an_xml_feed_become_columns():
    entry = "".join(f'<entry><id>{d}</id><content type="application/xml"><m:properties><d:DAY m:type="Edm.DateTime">2026-12-{d:02d}T00:00:00</d:DAY><d:RATE>4.{d}</d:RATE></m:properties></content></entry>' for d in (21, 22, 23))
    _, x = seen_in("feed.xml", f'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:m="urn:m" xmlns:d="urn:d"><title>Yields</title>{entry}</feed>')
    by = {c.name: c for c in x.columns}
    assert by["DAY"].values == ["2026-12-21", "2026-12-22", "2026-12-23"] and by["RATE"].values == [4.21, 4.22, 4.23]
    assert not any(n.startswith(("DAY.", "RATE.")) for n in by)  # how the feed describes a value is not a value


def test_an_address_that_hangs_up_is_explained(tmp_path):
    def web(r):
        raise httpx.ReadError("closed", request=r)
    with pytest.raises(Unreadable, match="gave no answer.*bring it here"):
        importer.fetch(Settings(UC_DATA_DIR=tmp_path, UC_ONLINE=True), "https://data.example/x.csv", httpx.MockTransport(web))


# ------------------------------------------------------------------------------------ portfolios
@pytest.mark.parametrize(("header", "text", "scale", "currency"), [
    ("Société;Type de prêt;Secteur;Échéance;Prix de revient;Juste valeur;Taux;Marge", "Portefeuille au 30/09/2026, en milliers d'euros (€)", 1e3, "EUR"),
    ("Kreditnehmer;Kreditart;Branche;Fälligkeit;Anschaffungskosten;Marktwert;Zinssatz;Aufschlag", "Kreditbuch, Angaben in TEUR", 1e3, "EUR"),
    ("Prestatario;Tipo de préstamo;Sector;Vencimiento;Coste;Valor razonable;Tasa;Margen", "Importes en millones de EUR", 1e6, "EUR"),
    ("Società;Strumento;Settore;Scadenza;Costo;Valore di mercato;Tasso;Spread", "", 1.0, ""),
    ("Empresa;Instrumento;Setor;Vencimento;Custo;Valor justo;Taxa;Margem", "Valores em BRL", 1.0, "BRL"),
    ("Borrower;Loan type;Industry;Maturity;Cost;Market value;Interest rate;Spread", "Canadian dollars in thousands", 1e3, "CAD"),
    ("Kredietnemer;Soort;Bedrijfstak;Vervaldatum;Kostprijs;Marktwaarde;Rente;Opslag", "Bedragen in duizenden EUR", 1e3, "EUR"),
    ("Borrower;Loan type;Industry;Maturity;Amortised cost;Fair value;Interest rate;Spread", "$ in thousands", 1e3, "USD")])
def test_a_loan_book_is_understood_in_the_language_it_is_written_in(home, header, text, scale, currency):
    lines = [text, header, "Aulne SA;Senior;Software;31.12.2029;1.250,50;1.200,25;8,50 %;4,25 %", "Birke GmbH;Mezzanine;Energy;15.06.2028;800,00;640,10;9,75 %;5,50 %", "Cedro SL;Senior;Retail;01.03.2030;2.400,00;2.410,00;7,10 %;3,95 %"]
    _, seen = put(home, "book.csv", "\n".join(lines[0 if text else 1:]).encode())
    names = header.split(";")
    want = dict(company=0, instrument=1, industry=2, maturity=3, cost=4, value=5, rate=6, spread=7)
    assert {k: names[v] for k, v in seen["roles"].items()} == {k: names[v] for k, v in want.items()}
    assert (seen["destination"], seen["scale"], seen["currency"], seen["ask"]) == ("portfolio", scale, currency, [])


def test_a_schedule_with_headings_totals_and_blank_names(home):
    rows = [["Example Capital"], ["Schedule of investments as of September 30, 2026"], ["(dollars in thousands)"], [], ["Portfolio Company", "Investment Type", "Maturity", "Par", "Amortized Cost", "Fair Value"],
            ["Software", "", "", "", "", ""], ["Alder Tools LLC", "First Lien Term Loan", "6/30/2029", "1,000", "990", "985"], ["", "First Lien Revolver", "6/30/2029", "200", "198", "197"], ["Total Software", "", "", "1,200", "1,188", "1,182"],
            ["Food", "", "", "", "", ""], ["Birch Foods, Inc.", "Senior Subordinated Notes", "3/15/2028", "500", "495", "300"], ["Total investments", "", "", "1,700", "1,683", "1,482"]]
    r = take(home, "schedule_20260930.csv", csv_of(rows))
    assert r["dates"] == ["2026-09-30"] and r["taken"] == 3 and r["companies"] == 2 and r["value"] == 1_482_000
    assert [(c["status"], c["reported"]) for c in r["checks"]] == [("agrees", 1_482_000), ("agrees", 1_683_000)] and "line 12" in r["checks"][0]["against"]
    left = {x["what"]: x for x in r["left"]}
    assert left["totals and subtotals"]["count"] == 2 and left["lines without any amount, such as headings"]["lines"] == "6, 10"
    assert any("given the name above" in n and "lines 8" in n for n in r["notes"])
    with service.open_store(r["portfolio"]["id"], home).session() as s:
        x = views.Reader(s)
        assert x.context()["kind"] == "file" and x.portfolio()["reconciled"]["ok"] and x.portfolio()["figures"]["investments"]["value"] == 1_482_000
        rows = x.positions()["rows"]
        assert sorted(p["kind"] for p in rows) == ["first_lien", "first_lien", "junior"]
        p = x.position(next(p["id"] for p in rows if "Revolver" in p["identifier"]))
        assert p["sources"][0]["lines"][0]["line"] == 8 and {(f["column"], f["original"], f["value"]) for f in p["fields"]} >= {("Par", "200", 200_000), ("Maturity", "6/30/2029", "2029-06-30")}


BOOK = [["Company", "Fair Value"], ["Alder Tools", "1,250.5"], ["Birch Foods", "640.1"], ["Cedar Works", "2,410.0"], ["Dogwood Labs", "99.4"]]


@pytest.mark.parametrize("word", ["Total", "Grand total:", "Summe", "Gesamtsumme", "Insgesamt", "Total général", "Totaux", "Suma total", "Totale generale", "Soma", "Totaal", "Total portfolio", "Yhteensä", ""])
def test_a_total_is_recognised_in_any_language_and_is_not_a_company(home, word):
    r = take(home, "a.csv", csv_of([*BOOK, [word, "4,400.0"]]), as_of="2026-09-30")
    assert (r["taken"], r["companies"], r["value"]) == (4, 4, 4400.0)
    assert r["checks"][0]["status"] == "agrees" and r["checks"][0]["reported"] == 4400.0 and "line 6" in r["checks"][0]["against"]


def test_a_company_whose_name_reads_like_a_total_stays_a_company(home):
    r = take(home, "a.csv", csv_of([*BOOK, ["Total Wine", "750.0"], ["Total Safety U.S., Inc.", "4,400.0"]]), as_of="2026-09-30")
    assert r["taken"] == 6 and r["checks"][0]["status"] == "not_reported" and any("\"Total Wine\" on line 6" in n for n in r["notes"])
    # the same words are a subtotal when the lines above add up to them, or when they name a group of the file
    r = take(home, "b.csv", csv_of([["Company", "Industry", "Fair Value"], ["Alder", "Wine", "500"], ["Birch", "Wine", "250"], ["Total Wine", "", "750"], ["Cedar", "Food", "30"], ["Total Food", "", "31"], ["Total", "", "780"]]), as_of="2026-09-30")
    assert r["taken"] == 3 and r["value"] == 780 and r["checks"][0]["status"] == "agrees"


def test_notes_under_a_table_are_told_and_are_not_lines_of_it(home):
    rows = [["Name", "Ticker", "Weight"], *[[f"Share {i}", f"S{i}", f"{i}.5"] for i in range(1, 9)], [], ["Fund holdings are subject to change."], ["Past performance is no guarantee of future results."]]
    x = shape.shape(read.Sheet("x", rows))
    assert len(x.lines) == 8 and [k for k, _ in x.below] == [11, 12]
    r = take(home, "h.csv", csv_of(rows))
    assert r["table"]["rows"] == 8 and [(e["what"], e["count"], e["lines"]) for e in r["left"]] == [("notes printed under the table", 2, "11, 12")]
    # a short last line of a table with two columns is a line of the table
    assert len(shape.shape(read.Sheet("x", [["Name", "Note"], ["Alder", "a"], ["Birch", "b"], ["Cedar", "c"], ["Dogwood", ""]])).lines) == 4


def test_a_total_that_does_not_match_is_shown_and_not_corrected(home):
    r = take(home, "a.csv", csv_of([*LOANS, ["Total", "", "", "", "", "", "", "", "1,500,000"]]))
    c = r["checks"][0]
    assert c["status"] == "difference" and c["extracted"] == 1_465_000 and c["reported"] == 1_500_000 and "-35,000.00" in c["note"]
    assert r["portfolio"]["reconciled"]["ok"] is False


def test_several_dates_make_a_history_and_a_new_file_adds_to_it(home):
    head = ["As of", *LOANS[0]]
    rows = [head, *[["2026-06-30", *r] for r in LOANS[1:]], *[["2026-09-30", *r] for r in LOANS[1:3]]]
    r = take(home, "a.csv", csv_of(rows))
    pid = r["portfolio"]["id"]
    assert r["dates"] == ["2026-06-30", "2026-09-30"] and r["portfolio"]["periods"] == 2
    later = [LOANS[0], [*LOANS[1][:-1], "900,000"], ["Dogwood Media SA", "Unitranche", "Media", "2030-01-01", "6%", "10%", "100", "100", "100"]]
    r = take(home, "b.csv", csv_of(later), as_of="2026-12-28", into=pid)
    assert r["portfolio"]["periods"] == 3 and r["portfolio"]["id"] == pid
    with service.open_store(pid, home).session() as s:
        ch = views.Reader(s).changes()
        assert {x["name"] for x in ch["rows"]} >= {"Alder Tools LLC", "Birch Foods Inc.", "Dogwood Media SA"}
    # the same date again is a new version; the first one stays on record
    take(home, "c.csv", csv_of([LOANS[0], LOANS[1]]), as_of="2026-12-28", into=pid)
    with service.open_store(pid, home).session() as s:
        x = views.Reader(s)
        assert len(x.versions("2026-12-28")) == 2 and len(x.report("2026-12-28").own) == 1


def test_european_amounts_and_foreign_currencies(home, monkeypatch):
    from undercurrent.markets import fx
    monkeypatch.setattr(fx, "table", lambda s: {"USD": (["2026-09-30"], [1.25]), "GBP": (["2026-09-30"], [0.8])})
    rows = [["Emprunteur", "Montant", "Devise", "Échéance"], ["Aulne SAS", "1.250,50", "EUR", "31/12/2028"], ["Bouleau SA", "100,00", "USD", "30/06/2029"], ["Cèdre SARL", "10,00", "XYZ", "30/06/2029"]]
    data = csv_of(rows, ";", "cp1252")
    _, seen = put(home, "encours.csv", data)
    assert seen["detail"]["encoding"] == "windows-1252" and seen["currencies"] == ["EUR", "USD", "XYZ"] and {c["name"] for c in seen["columns"]} >= {"Échéance"}
    r = take(home, "encours.csv", data, currency="EUR", destination="portfolio")
    assert r["value"] == pytest.approx(1330.50) and r["currency"] == "EUR" and any("USD converted to EUR at 0.8" in n and "2026-09-30" in n for n in r["notes"])
    assert [x["what"] for x in r["left"]] == ["lines in XYZ, for which there is no exchange rate"]


@pytest.mark.parametrize(("change", "said"), [
    (dict(roles={"value": 8}), "company or borrower"), (dict(roles={"company": 0, "value": 1}), "does not hold numbers"), (dict(as_of=""), "Give the date"), (dict(as_of="2099-01-01"), "future"), (dict(currency="$$"), "three letters"), (dict(currency=""), "Give the currency")])
def test_a_reading_that_cannot_be_right_is_refused_and_leaves_nothing_behind(home, change, said):
    with pytest.raises(Unreadable, match=said):
        take(home, "a.csv", csv_of(LOANS), **change)
    assert ws.portfolios(ws.open_workspace(home)) == [] and not list(home.data_dir.glob("portfolios/*.db"))


def test_rates_are_understood_as_percent_basis_points_or_fractions():
    assert importer._rates([5.5, 6.0], False, True) == (0.01, "read as percent") and importer._rates([550, 600], False, True)[0] == 1e-4 and importer._rates([0.055], False, True)[0] == 1.0
    assert importer._rates([9.8, 12.1], False, False)[0] == 0.01 and importer._rates([0.098], False, False)[0] == 1.0 and importer._rates([0.055], True, True)[0] == 1.0


def test_removing_a_portfolio_removes_its_file_only(home):
    a, b = take(home, "a.csv", csv_of(LOANS)), take(home, "b.csv", csv_of(LOANS[:3]), name="Other")
    importer.drop_portfolio(home, a["portfolio"]["id"])
    assert [p["id"] for p in service.portfolios(home)] == [b["portfolio"]["id"]] and [p.stem for p in home.data_dir.glob("portfolios/*.db")] == [b["portfolio"]["id"]]
    with pytest.raises(service.Unknown):
        service.open_store("../workspace", home)


def test_the_stored_copy_goes_with_the_last_one_that_uses_it(home):
    def kept():
        return {f.stem for f in (home.data_dir / "files").iterdir()}
    data = csv_of(LOANS)
    sha = hashlib.sha256(data).hexdigest()
    a, b, t = take(home, "a.csv", data), take(home, "a.csv", data, name="Again"), take(home, "a.csv", data, destination="table")
    importer.drop_portfolio(home, a["portfolio"]["id"])
    importer.drop_table(home, t["table"]["id"])
    assert kept() == {sha}  # the second portfolio still leads back to it
    importer.drop_portfolio(home, b["portfolio"]["id"])
    assert kept() == set()


def test_a_file_that_was_only_looked_at_does_not_stay(home):
    used = take(home, "a.csv", csv_of(LOANS))
    looked = put(home, "b.csv", csv_of(LOANS[:3]))[0]
    importer.sweep(home)
    assert len(list((home.data_dir / "files").iterdir())) == 2  # it may still be on somebody's screen
    importer.sweep(home, hours=-1)
    left = [f.stem for f in (home.data_dir / "files").iterdir()]
    assert len(left) == 1 and left[0] != looked["file"] and service.portfolios(home)[0]["id"] == used["portfolio"]["id"]


# ------------------------------------------------------------------------------------ other tables
def test_a_series_is_recognised_and_drawn(home):
    rows = [["Date", "Close", "Volume"], *[[f"2026-0{m}-{d:02d}", f"{100 + m + d / 100}", str(1000 * d)] for m in range(1, 7) for d in (5, 15, 25)]]
    t = take(home, "prices.csv", csv_of(rows))["table"]
    assert t["kind"] == "series" and t["rows"] == 18
    s = importer.series(home, t["id"], "c0", ["c1", "c2"])
    assert s["lines"][0]["points"][0] == ["2026-01-05", 101.05] and s["count"] == 18
    g = importer.group(home, t["id"], "c0", "c2", "sum", [], "month")
    assert g["points"][0] == dict(key="2026-01", value=45_000, count=3) and g["dated"]


def test_a_table_can_be_filtered_sorted_and_summed(home):
    rows = [["Region", "Product", "Sales"], ["North", "A", "10"], ["South", "A", "20"], ["North", "B_1", "30"], ["West", "B%", ""]]
    t = take(home, "sales.csv", csv_of(rows), destination="table")["table"]["id"]
    r = importer.rows(home, t, [dict(column="c0", op="eq", value="North")], "c2", True)
    assert [x["cells"][2] for x in r["rows"]] == [30, 10] and r["sums"] == {"c2": 40} and [x["line"] for x in r["rows"]] == [4, 2]
    assert importer.rows(home, t, [dict(column="*", op="has", value="b_")])["total"] == 1  # an underscore is a character, not a wildcard
    assert importer.rows(home, t, [dict(column="c2", op="empty", value="")])["total"] == 1 and importer.rows(home, t, [dict(column="c2", op="ge", value="20")])["total"] == 2
    assert importer.group(home, t, "c0", "c2", "sum", [])["points"][0] == dict(key="North", value=40, count=2)
    for bad in ([dict(column="c9; DROP TABLE rows", op="has", value="")], [dict(column="c2", op="gt", value="x")]):
        with pytest.raises(Unreadable):
            importer.rows(home, t, bad)
    importer.drop_table(home, t)
    assert importer.tables(home) == [] and not list((home.data_dir / "files").glob("*"))


def test_a_table_from_an_address_can_be_read_again(home, monkeypatch):
    first = [["Date", "Rate"], ["2026-01-01", "1"], ["2026-01-02", "2"], ["2026-01-03", "3"]]
    old, new = csv_of(first), csv_of([*first, ["2026-01-04", "4"]])

    def web(r):
        if r.url.path == "/old.csv":
            return httpx.Response(302, headers={"location": "/new.csv"})
        return httpx.Response(200, content=old) if r.url.path == "/new.csv" else httpx.Response(403)
    on = Settings(UC_DATA_DIR=home.data_dir, UC_ONLINE=True)
    name, data = importer.fetch(on, "https://data.example/old.csv", httpx.MockTransport(web))
    assert name == "new.csv" and data == old
    with pytest.raises(Unreadable, match="403.*sign-in"):
        importer.fetch(on, "https://data.example/private", httpx.MockTransport(web))
    r = take(home, name, data, url="https://data.example/old.csv")
    monkeypatch.setattr(importer, "fetch", lambda *_: ("new.csv", new))
    out = importer.again(home, r["table"]["id"])
    assert out["changed"] and out["table"]["rows"] == 4 and out["table"]["name"] == r["table"]["name"]
    assert importer.again(home, r["table"]["id"])["changed"] is False


@pytest.mark.parametrize("url", ["http://127.0.0.1/x.csv", "http://localhost:8000/api/state", "http://[::1]/x", "http://10.0.0.5/x", "http://169.254.169.254/latest/meta-data", "file:///etc/passwd", "ftp://example.org/x", "https://user:pw@example.org/x"])
def test_an_address_inside_a_private_network_is_never_read(url):
    with pytest.raises(Unreadable):
        importer._public(url)


def test_a_file_name_cannot_leave_its_folder(home):
    f = importer.keep(home, "..\\..\\evil/../a.csv", csv_of(LOANS))
    assert f["name"] == "a.csv" and [p.parent for p in (home.data_dir / "files").iterdir()] == [home.data_dir / "files"]
    with pytest.raises(Unreadable):
        importer._where(home, "../../workspace")
