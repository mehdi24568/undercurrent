"""A direct reader for Excel workbooks (.xlsx, .xlsm): values only, no formatting, no formulas, many times faster than a
library that rebuilds the whole document. A workbook is a ZIP of XML files; the values need four of them.
"""

from __future__ import annotations

import io
import posixpath
import re
import zipfile
from datetime import date, datetime, timedelta
from xml.etree.ElementTree import ParseError, iterparse

DAYS = {*range(14, 18), 22, *range(27, 32), 34, 35, 36, *range(50, 59)}  # built-in number formats that show a day
_CLOCK = {18, 19, 20, 21, 32, 33, 45, 46, 47}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_REL2 = "{http://purl.oclc.org/ooxml/officeDocument/relationships}id"


class Odd(Exception):
    """The workbook uses something this reader does not know."""


def _tag(e) -> str:
    return e.tag.rsplit("}", 1)[-1]


def _each(z: zipfile.ZipFile, name: str, *want: str):
    """Finished elements of the wanted kinds, one after the other, without keeping the document in memory."""
    with z.open(name) as f:
        head = f.read(3000)
        if b"<!ENTITY" in head.upper():
            raise Odd("entities")
        f.seek(0)
        stack = []
        for ev, e in iterparse(f, ("start", "end")):  # noqa: S314 - entity definitions are refused above
            if ev == "start":
                stack.append(e)
                continue
            stack.pop()
            if _tag(e) in want:
                yield e
                if stack:
                    stack[-1].remove(e)


def _is_day(code: str) -> str:
    c = re.sub(r'"[^"]*"|\\.|\[(?!h|m|s)[^\]]*\]|_.|\*.', "", code.lower()).split(";")[0]
    if re.search(r"[yd]", c) and not re.search(r"[0#?]", c.replace("00", "")):
        return "day"
    return "clock" if re.search(r"h|s", c) and re.search(r":|\bh+\b", c) else ""


def _formats(z: zipfile.ZipFile, names: set[str]) -> list[str]:
    """For each cell style: whether its number is a day, a time of day, or simply a number."""
    if "xl/styles.xml" not in names:
        return []
    own, out = {}, []
    for e in _each(z, "xl/styles.xml", "numFmts", "cellXfs"):
        if _tag(e) == "numFmts":
            own = {int(x.get("numFmtId", 0)): _is_day(x.get("formatCode", "")) for x in e}
        else:
            for x in e:
                i = int(x.get("numFmtId", 0))
                out.append(own.get(i) if i in own else "day" if i in DAYS else "clock" if i in _CLOCK else "")
    return out


def _text(e) -> str:
    """Text of a shared or inline string without the reading aids some East Asian files carry."""
    parts = []
    for x in e:
        t = _tag(x)
        if t == "t":
            parts.append(x.text or "")
        elif t == "r":
            parts += [y.text or "" for y in x if _tag(y) == "t"]
    return "".join(parts)


_COLS: dict[str, int] = {}


def _col(ref: str) -> int:
    letters = ref.rstrip("0123456789")
    n = _COLS.get(letters)
    if n is None:
        n = 0
        for ch in letters:
            n = n * 26 + ord(ch) - 64
        _COLS[letters] = n
    return n - 1


def _when(v: float, kind: str, start: datetime):
    if kind == "clock" and v < 1:
        return (datetime(2000, 1, 1) + timedelta(seconds=round(v * 86400))).time().isoformat()
    if not 0 < v < 2_958_466:
        return v
    d = start + timedelta(days=int(v) + (1 if v < 60 and start.year == 1899 else 0), seconds=round((v % 1) * 86400))
    return date(d.year, d.month, d.day) if d.hour == d.minute == d.second == 0 else d


def workbook(data: bytes, limit: int = 2_000_000, only_first: bool = False) -> list[tuple[str, list[list]]]:
    """Every sheet as (name, rows). Raises ``Odd`` when the file is not laid out as expected."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
            sheets, start = [], datetime(1899, 12, 30)
            for e in _each(z, "xl/workbook.xml", "workbookPr", "sheets"):
                if _tag(e) == "workbookPr":
                    if e.get("date1904") in ("1", "true"):
                        start = datetime(1904, 1, 1)
                else:
                    sheets = [(x.get("name", "Sheet"), x.get(_REL) or x.get(_REL2)) for x in e]
            rels = {x.get("Id"): (x.get("Target", ""), x.get("Type", "")) for x in _each(z, "xl/_rels/workbook.xml.rels", "Relationship")}
            shared = [_text(e).replace("\xa0", " ").strip() or None for e in _each(z, next(n for n in names if n.lower() == "xl/sharedstrings.xml"), "si")] if any(n.lower() == "xl/sharedstrings.xml" for n in names) else []
            kinds = _formats(z, names)
            out = []
            for name, rid in sheets:
                target, typ = rels.get(rid, ("", ""))
                if not typ.endswith("/worksheet"):
                    continue  # a chart sheet
                path = target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/" + target)
                out.append((name, _rows(z, path, shared, kinds, start, limit, name)))
                if only_first:
                    break
            return out
    except (ParseError, KeyError, ValueError, IndexError, StopIteration, zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
        raise Odd(str(e)) from e


def _rows(z: zipfile.ZipFile, path: str, shared: list, kinds: list[str], start: datetime, limit: int, name: str) -> list[list]:
    rows: list[list] = []
    for r in _each(z, path, "row"):
        at = int(r.get("r") or len(rows) + 1)
        if at > limit:
            raise OverflowError(name)
        if at - len(rows) > 1 and at < len(rows) + 100_000:
            rows += [[] for _ in range(at - len(rows) - 1)]
        row: list = []
        for c in r:
            ref, t = c.get("r"), c.get("t", "n")
            j = _col(ref) if ref else len(row)
            v = None
            for x in c:
                k = _tag(x)
                if k == "v" and x.text:
                    if t == "s":
                        v = shared[int(x.text)]
                    elif t == "n":
                        f = float(x.text)
                        kind = kinds[int(c.get("s", 0))] if kinds else ""
                        v = _when(f, kind, start) if kind else int(f) if f.is_integer() and abs(f) < 1e15 else f
                    elif t == "b":
                        v = x.text == "1"
                    elif t == "d":
                        v = date.fromisoformat(x.text[:10])
                    elif t != "e":
                        v = x.text.replace("\xa0", " ").strip() or None
                elif k == "is":
                    v = _text(x).replace("\xa0", " ").strip() or None
            if v is None:
                continue
            if j > 16_384:
                raise ValueError("column")
            while len(row) < j:
                row.append(None)
            if j < len(row):
                row[j] = v
            else:
                row.append(v)
        rows.append(row)
    return rows
