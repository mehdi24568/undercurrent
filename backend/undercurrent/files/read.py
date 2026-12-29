"""Opening whatever file a person brings and finding the tables in it.

Every reader returns sheets of raw cells: text, numbers, dates or nothing, exactly as the file states them. Deciding what
a column means happens later, in ``shape``. A format that cannot be read gets an answer that says so and what to do.
"""

from __future__ import annotations

import codecs
import contextlib
import csv
import gzip
import io
import json
import re
import sqlite3
import tempfile
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from html.parser import HTMLParser
from pathlib import Path
from xml.etree.ElementTree import ParseError, XMLPullParser

from . import xlsx

MAX_ROWS = 2_000_000
MAX_COLUMNS = 2_000
MAX_UNPACKED = 1_500_000_000  # bytes; protects against an archive made to fill the memory
Cell = str | int | float | bool | date | datetime | None


class Unreadable(Exception):
    """The file cannot be used. The message is written for the person who chose it."""


@dataclass
class Sheet:
    name: str
    rows: list[list[Cell]]
    kind: str = "text"  # text cells still have to be interpreted; typed cells carry their own type
    detail: dict = field(default_factory=dict)
    numbers: list[int] | None = None  # line number of each row in the source, when it is not simply 1, 2, 3 …

    def number(self, i: int) -> int:
        return self.numbers[i] if self.numbers else i + 1


NOT_TABLES = {b"%PDF": "a PDF. A PDF holds a picture of a table, not the table. Export the data as CSV or Excel from the program it came from",
              b"\x89PNG": "a picture", b"\xff\xd8\xff": "a picture", b"GIF8": "a picture", b"PAR1": "a Parquet file. Save it as CSV or Excel first", b"ARROW1": "an Arrow file. Save it as CSV or Excel first",
              b"{\\rtf": "a text document", b"MZ": "a program", b"7z\xbc\xaf": "a 7-Zip archive. Unpack it first", b"Rar!": "a RAR archive. Unpack it first"}


def read(name: str, data: bytes, depth: int = 0) -> list[Sheet]:
    """The tables in a file, whatever its name says it is."""
    if not data.strip(b"\x00\r\n\t \xef\xbb\xbf"):
        raise Unreadable("The file is empty.")
    for magic, what in NOT_TABLES.items():
        if data.startswith(magic):
            raise Unreadable(f"This is {what}.")
    if data[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as g:
            try:
                inner = g.read(MAX_UNPACKED + 1)
            except (OSError, EOFError) as e:
                raise Unreadable("The compressed file is damaged and cannot be unpacked.") from e
        if len(inner) > MAX_UNPACKED:
            raise Unreadable("The file is too large once unpacked.")
        return read(re.sub(r"\.gz$", "", name, flags=re.I), inner, depth + 1)
    if data[:4] == b"PK\x03\x04":
        return _zip(name, data, depth)
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return _xls(data)
    if data[:16] == b"SQLite format 3\x00":
        return _sqlite(data)
    text, encoding = decode(data)
    head = text[:4000].lstrip("\ufeff \r\n\t")
    if head[:1] in "{[" and (found := _json(text)):
        sheets = found
    elif re.match(r"<(?:!doctype html|html|table|head|body|meta|div|style)\b", head, re.I) or ("<table" in text[:200_000].lower() and head.startswith("<")):
        sheets = _html(text)
    elif head.startswith("<?xml") or re.match(r"<[A-Za-z][\w:.-]*[\s>]", head):
        sheets = _xml(text)
    else:
        sheets = [_delimited(name, text)]
    for s in sheets:
        s.detail.setdefault("encoding", encoding)
    return _usable(sheets)


def _usable(sheets: list[Sheet]) -> list[Sheet]:
    out = []
    for s in sheets:
        rows, numbers = [], []
        for i, r in enumerate(s.rows):
            while r and (r[-1] is None or r[-1] == ""):
                r = r[:-1]
            if r:
                rows.append(r)
                numbers.append(s.number(i))
        if rows:
            if max(map(len, rows)) > MAX_COLUMNS:
                raise Unreadable(f"The table \"{s.name}\" has more than {MAX_COLUMNS:,} columns. It may have to be turned, with rows as columns.")
            s.rows, s.numbers = rows, numbers
            out.append(s)
    if not out:
        raise Unreadable("No table was found in this file.")
    return out


# ---------------------------------------------------------------------------------------------- text
def decode(data: bytes) -> tuple[str, str]:
    """Text of a file whose encoding is not stated. A mark at the start decides; then strict UTF-8; then what the bytes suggest."""
    for bom, enc in ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if data.startswith(bom):
            try:
                return data.decode(enc), enc.replace("-sig", "")
            except UnicodeDecodeError as e:
                raise Unreadable("The file says how its text is encoded, but the text does not follow it. It may be damaged.") from e
    sample = data[:20_000]
    zeros = sample.count(0)
    if zeros > len(sample) * 0.2:
        enc = "utf-16-le" if sample[1::2].count(0) > sample[::2].count(0) else "utf-16-be"
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError as e:
            raise Unreadable("This is not a text file and not a format known here.") from e
    if zeros or sum(b < 9 or 13 < b < 32 for b in sample) > len(sample) * 0.02:
        raise Unreadable("This is not a text file and not a format known here. CSV, TSV, Excel, OpenDocument, JSON, XML, HTML tables, SQLite and ZIP can be read.")
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace"), "windows-1252"


def _delimited(name: str, text: str) -> Sheet:
    lines = text.splitlines()
    if lines and (m := re.fullmatch(r"\s*sep=(.)\s*", lines[0])):  # Excel's own hint
        delimiter, text = m.group(1), text.split("\n", 1)[1] if "\n" in text else ""
    else:
        delimiter, share = _delimiter(text)
        if share < 0.6 and (fixed := _fixed_width(lines)):  # commas inside amounts do not make columns
            return Sheet(_stem(name), fixed, detail=dict(format="fixed-width text"))
    csv.field_size_limit(10_000_000)
    rows, numbers = [], []
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, skipinitialspace=delimiter != "\t")
    try:
        before = 0
        for r in reader:
            rows.append([c.strip() if c.strip() else None for c in r])
            numbers.append(before + 1)
            before = reader.line_num
            if len(rows) > MAX_ROWS:
                raise Unreadable(f"The table has more than {MAX_ROWS:,} rows. Split it into smaller files.")
    except csv.Error as e:
        raise Unreadable(f"Line {reader.line_num} cannot be read: {e}.") from e
    label = {",": "comma", ";": "semicolon", "\t": "tab", "|": "vertical bar", ":": "colon", " ": "space", "^": "caret", "~": "tilde"}.get(delimiter, delimiter)
    return Sheet(_stem(name), rows, detail=dict(format="delimited text", delimiter=label), numbers=numbers)


def _delimiter(text: str) -> tuple[str, float]:
    """The character that splits the lines into the same number of cells most often, and the share of lines it does so for."""
    sample = text[:400_000]
    best, score, share = ",", 0.0, 0.0
    for d in ("\t", ";", ",", "|", "^", "~"):
        if d not in sample:
            continue
        widths: Counter = Counter()
        try:
            for n, r in enumerate(csv.reader(io.StringIO(sample, newline=""), delimiter=d, skipinitialspace=d != "\t")):
                if n > 400:
                    break
                if any(c.strip() for c in r):
                    widths[len(r)] += 1
        except csv.Error:
            continue
        wide = [(w, c) for w, c in widths.items() if w > 1]
        if not wide:
            continue
        w, c = max(wide, key=lambda x: (x[1] * min(x[0], 12), x[0]))
        s = c / sum(widths.values()) * (1 + min(w, 40) / 40)
        if s > score:
            best, score, share = d, s, sum(c for _, c in wide) / sum(widths.values())
    return best, share


def _fixed_width(lines: list[str]) -> list[list[Cell]] | None:
    """Columns lined up with spaces, as printed reports have them."""
    body = [x.rstrip() for x in lines if x.strip()]
    if len(body) < 3:
        return None
    width = max(map(len, body))
    blank = [all(i >= len(x) or x[i] == " " for x in body[:500]) for i in range(width)]
    cuts, i = [], 0
    while i < width:
        if blank[i]:
            j = i
            while j < width and blank[j]:
                j += 1
            if j - i >= 2 and i > 0:
                cuts.append(j)
            i = j
        else:
            i += 1
    if not cuts:
        return None
    edges = [0, *cuts, width]
    return [[x[a:b].strip() or None for a, b in zip(edges, edges[1:], strict=False)] for x in body]


def _stem(name: str) -> str:
    return re.sub(r"\.[A-Za-z0-9]{1,5}$", "", Path(name.replace("\\", "/")).name)[:120] or "Table"


# ---------------------------------------------------------------------------------------------- workbooks
def _zip(name: str, data: bytes, depth: int) -> list[Sheet]:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise Unreadable("The file is damaged: it cannot be opened as a workbook or an archive.") from e
    with z:
        names = set(z.namelist())
        if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
            raise Unreadable("The file is too large once unpacked.")
        if "xl/workbook.xml" in names or any(n.startswith("xl/") for n in names):
            return _usable(_xlsx(data))
        if "xl/workbook.bin" in names:
            raise Unreadable("This is a binary Excel workbook (.xlsb). Save it as .xlsx and try again.")
        if "content.xml" in names and "mimetype" in names:
            return _usable(_ods(z.read("content.xml")))
        if "word/document.xml" in names or "ppt/presentation.xml" in names:
            raise Unreadable("This is a text document or a presentation, not a table.")
        if depth > 1:
            raise Unreadable("This archive holds another archive inside an archive. Unpack it first.")
        out, reasons = [], []
        for n in sorted(names):
            if n.endswith("/") or n.startswith("__MACOSX") or Path(n).name.startswith("."):
                continue
            try:
                for s in read(n, z.read(n), depth + 1):
                    s.name = f"{_stem(n)} / {s.name}" if s.name != _stem(n) else s.name
                    s.detail["member"] = n
                    out.append(s)
            except (Unreadable, RuntimeError) as e:
                reasons.append(f"{n}: {e}")
        if not out:
            raise Unreadable("Nothing in this archive is a table. " + " ".join(reasons[:3]))
        return out


def _xlsx(data: bytes) -> list[Sheet]:
    try:
        return [Sheet(n, rows, "typed", dict(format="Excel workbook")) for n, rows in xlsx.workbook(data, MAX_ROWS)]
    except OverflowError as e:
        raise Unreadable(f"The sheet \"{e}\" has more than {MAX_ROWS:,} rows.") from e
    except xlsx.Odd:
        return _openpyxl(data)


def _openpyxl(data: bytes) -> list[Sheet]:
    import openpyxl
    from openpyxl.utils.exceptions import InvalidFileException
    try:
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (InvalidFileException, KeyError, ValueError, zipfile.BadZipFile, OSError, TypeError) as e:
        raise Unreadable("The workbook cannot be opened. If it is protected by a password, remove the protection and try again.") from e
    out = []
    try:
        for ws in book.worksheets:
            ws.reset_dimensions()  # some programs write a wrong size; read what is there
            rows, empty = [], 0
            for r in ws.iter_rows(values_only=True):
                cells = [_office(c) for c in r]
                empty = 0 if any(c is not None for c in cells) else empty + 1
                if empty > 5000:
                    break
                rows.append(cells)
                if len(rows) > MAX_ROWS:
                    raise Unreadable(f"The sheet \"{ws.title}\" has more than {MAX_ROWS:,} rows.")
            out.append(Sheet(ws.title, rows, "typed", dict(format="Excel workbook")))
    finally:
        book.close()
    return out


def _office(c) -> Cell:
    if isinstance(c, str):
        c = c.replace("\xa0", " ").strip()
        return c or None
    if isinstance(c, datetime):
        return c.date() if c.time() == time(0) else c
    if isinstance(c, timedelta):
        return c.total_seconds() / 86400
    if isinstance(c, time):
        return c.isoformat()
    return c


def _xls(data: bytes) -> list[Sheet]:
    try:
        import xlrd
    except ImportError as e:
        raise Unreadable("This is a workbook of Excel 97 to 2003. Save it as .xlsx and try again.") from e
    try:
        book = xlrd.open_workbook(file_contents=data, on_demand=True, logfile=io.StringIO())
    except Exception as e:  # the library raises many kinds of errors for damaged files
        raise Unreadable("The old Excel workbook cannot be opened. If it is protected by a password or not a workbook, save it as .xlsx and try again.") from e
    out = []
    for sh in book.sheets():
        rows = []
        for i in range(sh.nrows):
            row: list[Cell] = []
            for c in sh.row(i):
                v = c.value
                if c.ctype == xlrd.XL_CELL_DATE:
                    with contextlib.suppress(ValueError, OverflowError):
                        v = _office(xlrd.xldate_as_datetime(v, book.datemode))
                elif c.ctype == xlrd.XL_CELL_BOOLEAN:
                    v = bool(v)
                elif c.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR):
                    v = None
                row.append(_office(v))
            rows.append(row)
        out.append(Sheet(sh.name, rows, "typed", dict(format="Excel workbook (97 to 2003)")))
    return _usable(out)


_T, _O, _X = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}", "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}", "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"


def _parse(data: bytes | str):
    """XML without entity definitions, which a table never needs and an attack does."""
    head = data[:5000] if isinstance(data, str) else data[:5000].decode("latin-1")
    if "<!ENTITY" in head.upper():
        raise Unreadable("The file defines XML entities, which are not accepted.")
    p = XMLPullParser(["end"])
    try:
        p.feed(data)
        p.close()
        root = [el for _, el in p.read_events()][-1]
    except (ParseError, IndexError) as e:
        raise Unreadable(f"The XML is damaged: {e}.") from e
    return root


def _ods(content: bytes) -> list[Sheet]:
    out = []
    for t in _parse(content).iter(f"{_T}table"):
        rows: list[list[Cell]] = []
        for tr in t.iter(f"{_T}table-row"):
            cells: list[Cell] = []
            for td in tr:
                if td.tag not in (f"{_T}table-cell", f"{_T}covered-table-cell"):
                    continue
                kind, text = td.get(f"{_O}value-type"), "\n".join("".join(p.itertext()) for p in td.iter(f"{_X}p")).strip()
                v: Cell = text or None
                if kind in ("float", "percentage", "currency"):
                    v = float(td.get(f"{_O}value", "nan"))
                elif kind == "date":
                    raw = td.get(f"{_O}date-value", "")
                    v = date.fromisoformat(raw[:10]) if re.match(r"\d{4}-\d\d-\d\d", raw) else text
                elif kind == "boolean":
                    v = td.get(f"{_O}boolean-value") == "true"
                n = int(td.get(f"{_T}number-columns-repeated", "1"))
                cells += [v] * (n if v is not None else min(n, MAX_COLUMNS))
            n = int(tr.get(f"{_T}number-rows-repeated", "1"))
            if any(c is not None for c in cells):
                rows += [cells] * min(n, 10_000)
            elif n < 100:
                rows += [[]] * n
        out.append(Sheet(t.get(f"{_T}name", "Sheet"), rows, "typed", dict(format="OpenDocument spreadsheet")))
    return out


# ---------------------------------------------------------------------------------------------- structured text
def _json(text: str) -> list[Sheet] | None:
    try:
        obj = json.loads(text.lstrip("\ufeff"))
    except json.JSONDecodeError as e:
        rows = []
        for n, line in enumerate(text.splitlines(), 1):  # one object on each line
            if line.strip():
                try:
                    rows.append((n, json.loads(line)))
                except json.JSONDecodeError:
                    if n == 1 or not rows:
                        if text.lstrip()[:1] in "{[" and "\n" in text and re.match(r"\s*[{\[]\s*(\"|\{|\[|\d)", text):
                            raise Unreadable(f"The JSON is damaged at line {e.lineno}: {e.msg}.") from e
                        return None
                    raise Unreadable(f"Line {n} is not valid JSON.") from e
        return _records("Table", [r for _, r in rows], [n for n, _ in rows])
    sheets: list[Sheet] = []
    _walk("Table", obj, sheets, 0)
    if not sheets and isinstance(obj, dict) and obj:
        sheets = _records("Table", [obj])
    if not sheets:
        raise Unreadable("This JSON holds no list of records.")
    return sheets


def _side_by_side(obj: dict) -> dict[str, list]:
    """Lists of equal length anywhere in an object: the columns of one table, kept apart."""
    found: dict[str, list] = {}

    def collect(o, path: str, depth: int) -> None:
        if isinstance(o, dict) and depth < 6:
            for k, v in o.items():
                collect(v, f"{path}.{k}" if path else str(k), depth + 1)
        elif isinstance(o, list) and len(o) == 1 and isinstance(o[0], dict):
            collect(o[0], path, depth + 1)
        elif isinstance(o, list) and len(o) > 1 and not any(isinstance(x, (dict, list)) for x in o):
            found[path] = o
    collect(obj, "", 0)
    if not found:
        return {}
    size = max(Counter(map(len, found.values())).items(), key=lambda x: (x[1] > 1, x[0] * x[1]))[0]
    cols = {k: v for k, v in found.items() if len(v) == size}
    short = {k: k.rsplit(".", 1)[-1] for k in cols}
    return {short[k] if list(short.values()).count(short[k]) == 1 else k: v for k, v in cols.items()} if len(cols) > 1 else {}


def _walk(name: str, obj, out: list[Sheet], depth: int) -> None:
    if isinstance(obj, list) and obj:
        if len(obj) == 1 and isinstance(obj[0], dict) and depth < 4 and any(isinstance(v, (dict, list)) and v for v in obj[0].values()):
            before = len(out)
            _walk(name, obj[0], out, depth + 1)  # a wrapper around the table
            if len(out) > before:
                return
        if all(isinstance(x, dict) for x in obj):
            out += _records(name, obj)
        elif all(isinstance(x, list) for x in obj):
            out.append(Sheet(name, [[_plain(c) for c in x] for x in obj], "typed", dict(format="JSON")))
        elif all(not isinstance(x, (dict, list)) for x in obj):
            out.append(Sheet(name, [["value"], *[[_plain(x)] for x in obj]], "typed", dict(format="JSON")))
        elif depth < 4:  # a description followed by the records, as many services answer
            for x in obj:
                if isinstance(x, list) or (isinstance(x, dict) and any(isinstance(v, (dict, list)) and v for v in x.values())):
                    _walk(name, x, out, depth + 1)
    elif isinstance(obj, dict):
        if not any(isinstance(v, list) and v and isinstance(v[0], (dict, list)) and len(v) > 1 for v in obj.values()) and (cols := _side_by_side(obj)):
            out.append(Sheet(name, [list(cols), *[[_plain(c) for c in r] for r in zip(*cols.values(), strict=True)]], "typed", dict(format="JSON")))
            return
        if len(obj) > 1 and all(isinstance(v, dict) for v in obj.values()) and not any(isinstance(x, (dict, list)) for v in obj.values() for x in v.values()):
            out += _records(name, [{"key": k, **v} for k, v in obj.items()])
            return
        if depth < 4:
            for k, v in obj.items():
                _walk(str(k), v, out, depth + 1)


def _plain(x) -> Cell:
    if isinstance(x, (dict, list)):
        return json.dumps(x, ensure_ascii=False)
    return x.strip() or None if isinstance(x, str) else x


def _flat(r: dict, path: str, out: dict, depth: int) -> None:
    for k, v in r.items():
        if isinstance(v, dict) and v and depth < 4:
            _flat(v, f"{path}{k}.", out, depth + 1)
        else:
            out[f"{path}{k}"] = _plain(v)


def _records(name: str, rows: list, numbers: list[int] | None = None) -> list[Sheet]:
    flat = []
    for r in rows:
        if not isinstance(r, dict):
            r = {"value": r}
        o: dict = {}
        _flat(r, "", o, 0)
        flat.append(o)
    cols = list(dict.fromkeys(k for r in flat for k in r))
    return [Sheet(name, [cols, *[[r.get(c) for c in cols] for r in flat]], "typed", dict(format="JSON"), [0, *numbers] if numbers else None)]


def _inside(el, path: str, out: dict, tag, depth: int) -> None:
    """What an element holds, however deep, under the names on the way to it."""
    for x in el:
        key = path + tag(x.tag)
        out.update({f"{key}.{tag(k)}": v for k, v in x.attrib.items() if not k.startswith("{")})  # an attribute of another vocabulary describes the format
        if len(x) and depth < 8:
            _inside(x, key + ".", out, tag, depth + 1)
        else:
            said = " ".join("".join(x.itertext()).split()) or None
            out[key] = f"{out[key]}; {said}" if out.get(key) and said else said or out.get(key)


def _xml(text: str) -> list[Sheet]:
    root = _parse(text.lstrip("\ufeff").encode("utf-8") if text.lstrip("\ufeff").startswith("<?xml") and 'encoding="utf-16' not in text[:100].lower() else re.sub(r"^\s*<\?xml[^>]*\?>", "", text))
    best, count = None, 0
    for el in root.iter():  # the element with the most children of one kind holds the records
        c = Counter(ch.tag for ch in el)
        if c and c.most_common(1)[0][1] > count and (len(c.most_common(1)[0][0]) and any(len(ch) or ch.attrib for ch in el)):
            best, count = (el, c.most_common(1)[0][0]), c.most_common(1)[0][1]
    if best is None or count < 2:
        raise Unreadable("No repeated records were found in this XML file.")

    def tag(t: str) -> str:
        return t.rsplit("}", 1)[-1]
    rows = []
    for ch in best[0]:
        if ch.tag != best[1]:
            continue
        r: dict = {tag(k): v for k, v in ch.attrib.items()}
        _inside(ch, "", r, tag, 0)
        rows.append(r)
    short = {k: k.rsplit(".", 1)[-1] for r in rows for k in r}  # content.properties.RATE is called RATE when nothing else is
    twice = {n for n, c in Counter(short.values()).items() if c > 1}
    out = _records(tag(best[1]), [{k if short[k] in twice else short[k]: v for k, v in r.items()} for r in rows])
    out[0].kind, out[0].detail = "text", dict(format="XML")
    return out


class _Tables(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[Cell]]] = []
        self.stack: list[list[list[Cell]]] = []
        self.cell: list[str] | None = None
        self.span = self.down = 1
        self.reach: list[dict[int, tuple[int, Cell]]] = []  # for each open table: cells that reach into the rows below, by column
        self.silent = 0  # inside a style sheet or a script

    def _fill(self) -> None:
        """Put the cells that reach down from the rows above into the places they cover."""
        row, reach = self.stack[-1][-1], self.reach[-1]
        while (at := reach.get(len(row))) is not None:
            left, value = at
            if left > 1:
                reach[len(row)] = (left - 1, value)
            else:
                del reach[len(row)]
            row.append(value)

    def _cell_ends(self) -> None:
        if self.cell is None or not self.stack:
            return
        text = " ".join("".join(self.cell).split()) or None
        self._fill()
        row, wide = self.stack[-1][-1], min(self.span, 100)
        if self.down > 1:  # an amount is not repeated, or it would count twice; a name or a date holds for every row it covers
            amount = text is not None and re.search(r"[.,$€£¥%]|\d{5}", text) and re.fullmatch(r"[-+(]?[\d.,'\s$€£¥%]+\)?", text)
            self.reach[-1].update({len(row) + i: (min(self.down, 5000) - 1, text if not i and not amount else None) for i in range(wide)})
        row += [text, *[None] * (wide - 1)]
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script"):
            self.silent += 1
        elif tag == "table":
            self.stack.append([])
            self.reach.append({})
        elif tag == "tr" and self.stack:
            self._cell_ends()
            if self.stack[-1]:
                self._fill()
            self.stack[-1].append([])
        elif tag in ("td", "th") and self.stack:
            self._cell_ends()  # many pages leave the end of a cell out
            if not self.stack[-1]:
                self.stack[-1].append([])
            size = {k: int(v) if v and v.isdigit() and int(v) else 1 for k, v in attrs if k in ("colspan", "rowspan")}
            self.cell, self.span, self.down = [], size.get("colspan", 1), size.get("rowspan", 1)
        elif tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self.silent = max(0, self.silent - 1)
        elif tag in ("td", "th"):
            self._cell_ends()
        elif tag == "table" and self.stack:
            self._cell_ends()
            self.tables.append(self.stack.pop())
            self.reach.pop()

    def handle_data(self, data):
        if self.cell is not None and not self.silent:
            self.cell.append(data)


def _html(text: str) -> list[Sheet]:
    p = _Tables()
    p.feed(text)
    p.close()
    tables = sorted((t for t in [*p.tables, *p.stack] if len(t) > 1 and max(map(len, t)) > 1), key=lambda t: -sum(map(len, t)))
    if not tables:
        raise Unreadable("This web page holds no table.")
    return [Sheet(f"Table {i}", t, detail=dict(format="web page")) for i, t in enumerate(tables[:40], 1)]


def _sqlite(data: bytes) -> list[Sheet]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        path = Path(tmp) / "in.db"
        path.write_bytes(data)
        c = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            out = []
            for n in names[:60]:
                q = c.execute('SELECT * FROM "' + n.replace('"', '""') + f'" LIMIT {MAX_ROWS}')
                out.append(Sheet(n, [[d[0] for d in q.description], *[[_office(v) if not isinstance(v, bytes) else None for v in r] for r in q]], "typed", dict(format="SQLite database")))
        except sqlite3.DatabaseError as e:
            raise Unreadable("The database file is damaged.") from e
        finally:
            c.close()
    return _usable([s for s in out if len(s.rows) > 1])
