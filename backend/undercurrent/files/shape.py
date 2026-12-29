"""What the columns of a table mean: where the header is, which columns hold numbers and dates, and how they are written.

``1.234,56`` and ``1,234.56`` are the same amount; ``03/04/2026`` can be two different days. One cell cannot tell, so the
decision is made for a whole column from the cells that leave no doubt. Where nothing in the column decides, the choice is
marked as a guess and the person importing the file is asked.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from .read import Cell, Sheet

NOTHING = {"", "-", "--", "—", "–", "n/a", "na", "n.a.", "n.a", "nan", "null", "none", "nil", "#n/a", "#value!", "#ref!", "#div/0!", "#name?", ".", "…", "?", "tbd", "n/m", "nm", ":", ".."}
_CUR = r"(?:US\$|C\$|A\$|R\$|[$€£¥₹]|USD|EUR|GBP|CHF|JPY|CAD|AUD|SEK|NOK|DKK|NZD|PLN|CZK|HUF|RON|TRY|ZAR|INR|CNY|HKD|SGD|KRW|MXN|BRL|ILS|kr\.?|zł)"
_NUM = re.compile(rf"^\(?\s*(?P<s1>[-+−–]?)\s*{_CUR}?\s*\(?\s*(?P<s2>[-+−–]?)\s*{_CUR}?\s*(?P<n>\d[\d.,'’\s\u00a0\u202f]*|[.,]\d+)(?:[eE](?P<e>[-+]?\d+))?\s*(?P<u>%|bps?|bp|x|k|m|mm|mn|mio|bn|b|million|billion|thousand)?\s*{_CUR}?\s*(?P<s3>-?)\s*\)?\s*(?:\*+|\(\d{{1,2}}\)|\[\d{{1,2}}\])*$", re.I)
_UNIT = {"%": 0.01, "bps": 1e-4, "bp": 1e-4, "k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "mn": 1e6, "mio": 1e6, "million": 1e6, "bn": 1e9, "b": 1e9, "billion": 1e9, "x": 1.0}
MONTHS = {m: i for i, ms in enumerate((("jan", "january", "janvier", "januar", "enero", "gennaio"), ("feb", "february", "février", "fevrier", "fév", "februar", "febrero", "febbraio"), ("mar", "march", "mars", "märz", "marzo"),
                                        ("apr", "april", "avril", "avr", "abril", "aprile"), ("may", "mai", "mayo", "maggio"), ("jun", "june", "juin", "juni", "junio", "giugno"), ("jul", "july", "juillet", "juli", "julio", "luglio"),
                                        ("aug", "august", "août", "aout", "agosto"), ("sep", "sept", "september", "septembre", "septiembre", "settembre"), ("oct", "october", "octobre", "oktober", "okt", "octubre", "ottobre"),
                                        ("nov", "november", "novembre", "noviembre"), ("dec", "december", "décembre", "decembre", "déc", "dezember", "dez", "diciembre", "dicembre")), 1) for m in ms}


def text_of(c: Cell) -> str:
    if c is None:
        return ""
    if isinstance(c, float):
        return str(int(c)) if c.is_integer() and abs(c) < 1e15 else repr(c)
    if isinstance(c, (date, datetime)):
        return c.isoformat()
    return re.sub(r"\s+", " ", str(c)).strip()


def absent(c: Cell) -> bool:
    return c is None or (isinstance(c, float) and math.isnan(c)) or (isinstance(c, str) and c.strip().lower() in NOTHING)


# ---------------------------------------------------------------------------------------------- numbers
@dataclass
class Numbers:
    comma_decimal: bool = False
    sure: bool = True
    percent: bool = False
    remarks: str = ""  # letters behind figures that are remarks and not units


_REMARK = re.compile(r"^(.*\d)\s*([A-Za-z]{1,3})$")


def _digits(c: Cell) -> re.Match | None:
    return _NUM.match(c) if isinstance(c, str) else None


def number_style(cells: list[Cell]) -> Numbers:
    """Which mark is the decimal one, judged from every number in the column."""
    dot, comma, groups, percent, seen = 0, 0, Counter(), 0, 0
    for c in cells:
        m = _digits(c)
        if not m:
            continue
        seen += 1
        percent += m["u"] == "%"
        n = re.sub(r"[\s\u00a0\u202f'’]", "", m["n"]).rstrip(".,")
        d, k = n.rfind("."), n.rfind(",")
        if d >= 0 and k >= 0:
            dot, comma = dot + (d > k), comma + (k > d)
        elif d >= 0 or k >= 0:
            mark = "." if d >= 0 else ","
            parts = n.split(mark)
            if len(parts) > 2:  # a mark that repeats separates thousands
                dot, comma = dot + (mark == ","), comma + (mark == ".")
            elif len(parts[-1]) != 3 or parts[0] in ("", "0"):
                dot, comma = dot + (mark == "."), comma + (mark == ",")
            else:
                groups[mark] += 1  # 1,234 or 1.234: could be either
    style = Numbers(percent=percent > seen / 2 if seen else False)
    if dot or comma:
        style.comma_decimal, style.sure = comma > dot, not (dot and comma)
    elif groups["."] and not groups[","]:
        style.comma_decimal, style.sure = False, False  # 1.234 alone reads as a decimal; ask
    elif groups[","]:
        style.sure = groups[","] > 2 or not groups["."]
    style.remarks = _remarks(cells, style)
    return style


def _remarks(cells: list[Cell], style: Numbers) -> str:
    """Statistics offices put letters behind a figure: "5.2 b" is a break in the series and not five billion.
    Where at least half of the figures stand alone, the size of the others says which of the two was meant."""
    alone, bare, scaled, letters, other = [], [], [], set(), 0
    for c in cells:
        if isinstance(c, (int, float)) and not isinstance(c, bool):
            alone.append(abs(float(c)))
        elif isinstance(c, str):
            m, r = _digits(c), _REMARK.match(c.strip())
            if m and (m["u"] or "%") == "%":
                alone.append(abs(number(c, style) or 0.0))
            elif r and _digits(r[1]):
                letters.add(r[2])
                if m:
                    scaled.append(abs(number(c, style) or 0.0))
                    bare.append(abs(number(r[1], style) or 0.0))
                else:
                    other += 1
    if not letters or len(alone) < len(scaled) + other:
        return ""
    if scaled:
        def middle(v: list[float]) -> float:
            return math.log10(sorted(v)[len(v) // 2] or 1e-9)
        if abs(middle(scaled) - middle(alone)) <= abs(middle(bare) - middle(alone)):
            return ""
    return ", ".join(sorted(letters)[:6])


def number(c: Cell, style: Numbers) -> float | None:
    """The value of a cell, or None when it is not a number."""
    if isinstance(c, bool):
        return None
    if isinstance(c, (int, float)):
        return float(c) if not (isinstance(c, float) and math.isnan(c)) else None
    if style.remarks and isinstance(c, str) and (r := _REMARK.match(c.strip())) and _digits(r[1]):
        c = r[1]
    m = _digits(c)
    if not m or not isinstance(c, str):
        return None
    n = re.sub(r"[\s\u00a0\u202f'’]", "", m["n"])
    n = n.replace(".", "").replace(",", ".") if style.comma_decimal else n.replace(",", "")
    if n.count(".") > 1:
        return None
    try:
        v = float(n) * 10 ** int(m["e"] or 0)
    except (ValueError, OverflowError):
        return None
    v *= _UNIT.get((m["u"] or "").lower(), 1.0)
    minus = any(m[k] in ("-", "−", "–") for k in ("s1", "s2", "s3")) or (c.lstrip().startswith("(") and ")" in c)
    return -v if minus else v


# ---------------------------------------------------------------------------------------------- dates
@dataclass
class Dates:
    day_first: bool = False
    sure: bool = True


_DMY = re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?:[ T,]+\d{1,2}:\d\d.*)?$")
_YMD = re.compile(r"^(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})(?:[ T].*)?$")
_D_MON_Y = re.compile(r"^(?:[a-z]{3,9}\.?,?\s+)?(\d{1,2})(?:st|nd|rd|th)?[\s\-./]*([a-zéûôäü]{3,10})\.?[\s\-./,]*(\d{4}|\d{2})(?:[ T,]+\d{1,2}:\d\d.*)?$", re.I)
_MON_D_Y = re.compile(r"^(?:[a-z]{3,9}\.?,\s+)?([a-zéûôäü]{3,10})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})(?:[ T,]+\d{1,2}:\d\d.*)?$", re.I)
_MON_Y = re.compile(r"^([a-zéûôäü]{3,10})\.?[\s\-./']+(\d{4}|\d{2})$", re.I)
_Y_MON = re.compile(r"^(\d{4})[\s\-./]+([a-zéûôäü]{3,10})\.?$", re.I)
_Y_M = re.compile(r"^(\d{4})(?:[\-/]M?|M)(\d{1,2})$")
_QUARTER = re.compile(r"^(?:Q([1-4])[\s\-/']*(\d{4})|(\d{4})[\s\-/]*Q([1-4]))$", re.I)
_CLOCK = re.compile(r"(?<![\d:])(\d{1,2}):(\d\d)(?::(\d\d))?(?:[.,]\d+)?\s*([ap])?\.?(?:m\b)?", re.I)
_MON_YEAR_NUM = re.compile(r"^(\d{1,2})[/\-](\d{4})$")


def date_style(cells: list[Cell]) -> Dates:
    day = month = other = 0
    for c in cells:
        if isinstance(c, str) and (m := _DMY.match(c.strip())):
            a, b = int(m[1]), int(m[2])
            if a > 12 >= b:
                day += 1
            elif b > 12 >= a:
                month += 1
            elif "." in c:
                day += 0  # 03.04.2026 is written day first wherever dots are used
                other += 1
            else:
                other += 2 if a != b else 0
    dotted = any(isinstance(c, str) and re.match(r"^\d{1,2}\.\d{1,2}\.\d{2,4}", c.strip()) for c in cells[:50])
    if day or month:
        return Dates(day > month, not (day and month))
    return Dates(dotted, dotted or not other)


def _year(y: str) -> int:
    n = int(y)
    return n if n > 99 else 2000 + n if n < 70 else 1900 + n


def _make(y: int, m: int, d: int) -> str | None:
    try:
        return date(y, m, d).isoformat() if 1850 <= y <= 2200 else None
    except ValueError:
        return None


def _end(y: int, m: int) -> str | None:
    return next((x for d in (31, 30, 29, 28) if (x := _make(y, m, d))), None)


def a_date(c: Cell, style: Dates, serial: bool = False) -> str | None:
    """The day a cell names, as YYYY-MM-DD, or None. ``serial`` accepts Excel's day numbers."""
    if isinstance(c, datetime):
        return c.date().isoformat()
    if isinstance(c, date):
        return c.isoformat()
    if isinstance(c, (int, float)) and not isinstance(c, bool):
        if float(c).is_integer() and 19000101 <= c <= 22001231:
            s = str(int(c))
            return _make(int(s[:4]), int(s[4:6]), int(s[6:]))
        if serial and 10_000 <= c <= 110_000:
            return date.fromordinal(date(1899, 12, 30).toordinal() + int(c)).isoformat()
        return None
    if not isinstance(c, str):
        return None
    s = c.strip()
    if m := _YMD.match(s):
        return _make(int(m[1]), int(m[2]), int(m[3]))
    if m := _DMY.match(s):
        a, b, y = int(m[1]), int(m[2]), _year(m[3])
        return _make(y, b, a) if style.day_first else _make(y, a, b)
    if re.fullmatch(r"(?:19|20|21)\d{6}", s):
        return _make(int(s[:4]), int(s[4:6]), int(s[6:]))
    if (m := _D_MON_Y.match(s)) and m[2].lower() in MONTHS:
        return _make(_year(m[3]), MONTHS[m[2].lower()], int(m[1]))
    if (m := _MON_D_Y.match(s)) and m[1].lower() in MONTHS:
        return _make(int(m[3]), MONTHS[m[1].lower()], int(m[2]))
    if (m := _MON_Y.match(s)) and m[1].lower() in MONTHS:
        return _end(_year(m[2]), MONTHS[m[1].lower()])
    if (m := _Y_MON.match(s)) and m[2].lower() in MONTHS:
        return _end(int(m[1]), MONTHS[m[2].lower()])
    if (m := _Y_M.match(s)) and 1 <= int(m[2]) <= 12:
        return _end(int(m[1]), int(m[2]))
    if m := _QUARTER.match(s):
        return _end(int(m[2] or m[3]), int(m[1] or m[4]) * 3)
    if (m := _MON_YEAR_NUM.match(s)) and 1 <= int(m[1]) <= 12:
        return _end(int(m[2]), int(m[1]))
    if serial and re.fullmatch(r"[1-9]\d{4}(?:\.0+)?", s):
        return a_date(float(s), style, True)
    return None


def _clock(c: Cell) -> str:
    """The time of day a cell carries, as HH:MM:SS, or nothing."""
    if isinstance(c, datetime):
        return f"{c:%H:%M:%S}"
    if isinstance(c, str) and (m := _CLOCK.search(c)):
        h = int(m[1]) % 12 + (12 if m[4].lower() == "p" else 0) if m[4] else int(m[1])
        if h < 24 and int(m[2]) < 60 and int(m[3] or 0) < 60:
            return f"{h:02d}:{m[2]}:{m[3] or '00'}"
    return "00:00:00"


STAMP_NAME = re.compile(r"time|date|stamp|epoch|unix|^ts?$|updated|created|\bat$")


def _stamps(cells: list[Cell], name: str) -> int:
    """1 or 1000 when a column counts the seconds or milliseconds since 1970, as programs write a time."""
    v = [int(c) if isinstance(c, (int, float)) and not isinstance(c, bool) and float(c).is_integer() else int(c) if isinstance(c, str) and re.fullmatch(r"\d{10}|\d{13}", c.strip()) else 0 for c in cells]
    for unit in (1, 1000):
        if min(v) >= 631_152_000 * unit and max(v) < 4_102_444_800 * unit:  # 1990 to 2100
            steps = [b - a for a, b in zip(v, v[1:], strict=False)]
            running = len(v) > 3 and (min(steps) > 0 or max(steps) < 0) and (unit == 1000 or 2 * sum(s % 60 == 0 for s in steps) > len(steps))
            if STAMP_NAME.search(name) or (running and re.fullmatch(r"column \d+", name)):
                return unit
    return 0


# ---------------------------------------------------------------------------------------------- columns
DATE_NAME = re.compile(r"date|maturity|matures|due|as.?of|period|expir|acquired|settle|echeance|fallig|datum|stichtag|fecha|vencim|scadenza|^data\b|^(?:day|jour|tag|dia|giorno|dag)$|^dt$|time")


@dataclass
class Column:
    index: int
    name: str
    type: str  # number, date, text
    values: list
    filled: int
    bad: list[tuple[int, str]] = field(default_factory=list)  # line and text of cells that do not follow the column's type
    note: str = ""
    sure: bool = True
    percent: bool = False
    day_first: bool = False
    comma_decimal: bool = False
    moments: list | None = None  # the dates with their time of day, where the time tells lines apart

    def view(self) -> dict:
        vs = [v for v in self.moments or self.values if v is not None]
        out = dict(index=self.index, name=self.name, type=self.type, timed=self.moments is not None, filled=self.filled, empty=len(self.values) - self.filled, bad=len(self.bad), bad_examples=[dict(line=n, text=t[:60]) for n, t in self.bad[:3]],
                   note=self.note, sure=self.sure, percent=self.percent, day_first=self.day_first, comma_decimal=self.comma_decimal, samples=[text_of(v)[:80] for v in list(dict.fromkeys(map(text_of, vs)))[:4]])
        if self.type in ("number", "date") and vs:
            out.update(low=min(vs), high=max(vs))
        else:
            out["distinct"] = len(set(vs))
        return out


@dataclass
class Shaped:
    header: int | None  # index of the header row, None when the table has none
    columns: list[Column]
    lines: list[int]  # source line of each data row
    above: list[str]  # text printed above the table
    rows: list[list[Cell]]
    beside: list[str] = field(default_factory=list)  # remarks printed next to the table
    below: list[tuple[int, str]] = field(default_factory=list)  # line and text of the notes printed under it


def _looks(c: Cell) -> str:
    if absent(c):
        return ""
    if isinstance(c, (date, datetime)):
        return "date"
    if isinstance(c, (int, float)) and not isinstance(c, bool):
        return "number"
    s = str(c)
    if a_date(s, Dates()) or _DMY.match(s.strip()):
        return "date"
    return "number" if _digits(s) else "text"


_PERIOD = re.compile(r"^(?:FY ?)?(?:19|20|21)\d\d(?:[/\-]\d\d)?(?:[ \-]?(?:Q[1-4]|[HS][12]|M\d\d))?[ *]?[a-z]?$", re.I)


def _period(c: Cell) -> bool:
    """A year, a quarter, a month or a day, as it may stand at the head of a column."""
    if isinstance(c, (int, float)) and not isinstance(c, bool):
        return 1900 <= c <= 2150 and float(c).is_integer()
    return isinstance(c, (date, datetime)) or bool(_PERIOD.match(text_of(c)) or a_date(c, Dates()))


def _headed_by_periods(rows: list[list[Cell]], kinds: list[list[str]], i: int) -> bool:
    """Whether the numbers and dates of a row name its columns: different periods, above cells that are none."""
    at = [j for j, k in enumerate(kinds[i]) if k in ("number", "date")]
    if not at or (len(at) == 1 and i) or not all(_period(rows[i][j]) for j in at) or len({text_of(rows[i][j]) for j in at}) < len(at):
        return False
    below = [r[j] for r in rows[i + 1:i + 25] for j in at if j < len(r) and not absent(r[j])]
    return bool(below) and sum(map(_period, below)) < 0.5 * len(below)


def find_header(rows: list[list[Cell]]) -> int | None:
    """The row whose cells name the columns: text above cells of another kind, as wide as the rows below it."""
    best, score = None, 0.0
    top = rows[:80]
    kinds = [[_looks(c) for c in r] for r in rows[:140]]
    widths = [sum(k != "" for k in r) for r in kinds]
    for i in range(len(top)):
        if _headed_by_periods(rows, kinds, i):
            kinds[i] = ["text" if k else "" for k in kinds[i]]
    for i in range(len(top)):
        filled = widths[i]
        if not filled or i + 1 >= len(rows):
            continue
        text = sum(k == "text" for k in kinds[i])
        names = [text_of(c).lower() for c in top[i] if not absent(c)]
        below = [w for w in widths[i + 1:i + 40] if w]
        if not below or text < 0.6 * filled:
            continue
        typical = sorted(below)[len(below) // 2]
        if filled == 1 and typical > 1:
            continue
        turn = again = 0
        for j, k in enumerate(kinds[i]):
            if k != "text":
                continue
            under = [r[j] for r in kinds[i + 1:i + 25] if j < len(r) and r[j]]
            turn += bool(under) and 2 * sum(u in ("number", "date") for u in under) >= len(under)
            own = text_of(rows[i][j])  # a name does not come again below itself, an entry does
            again += sum(j < len(r) and text_of(r[j]) == own for r in rows[i + 1:i + 13]) > 1
        cover = filled / typical if filled < typical else 0.5 + 0.5 * typical / filled  # columns may be named and empty
        length = sum(len(n) for n in names) / len(names)
        s = cover * 2 + 2.5 * turn / filled + (len(set(names)) / len(names)) + min(filled, 12) / 12 - i * 0.02 - (0.8 if length > 45 else 0) - 3 * again / filled
        if s > score + 1e-9:
            best, score = i, s
    if best is None:
        return None
    # all text and nothing changes below: a header only if the first row does not look like the rest
    if not any(k in ("number", "date") for r in kinds[best + 1:best + 60] for k in r):
        first, rest = [text_of(c) for c in rows[best]], [{text_of(r[j]) for r in rows[best + 1:200] if j < len(r)} for j in range(len(rows[best]))]
        if any(f and f in s for f, s in zip(first, rest, strict=True)):
            return None
    return best


def _names(row: list[Cell] | None, width: int, over: list[Cell] | None = None) -> list[str]:
    out, seen = [], Counter()
    for j in range(width):
        n = text_of(row[j]) if row and j < len(row) else ""
        if not n and over and j < len(over):
            n = text_of(over[j])
        n = n[:120] or f"Column {j + 1}"
        seen[n.lower()] += 1
        out.append(n if seen[n.lower()] == 1 else f"{n} ({seen[n.lower()]})")
    return out


def shape(sheet: Sheet, header: int | None | str = "auto", types: dict[int, str] | None = None, day_first: bool | None = None, comma_decimal: bool | None = None) -> Shaped:
    rows = sheet.rows
    h = find_header(rows) if header == "auto" else header
    if isinstance(h, int) and not 0 <= h < len(rows):
        h = None
    body = rows[h + 1:] if isinstance(h, int) else rows
    start = h + 1 if isinstance(h, int) else 0
    width = max((len(r) for r in ([rows[h]] if isinstance(h, int) else []) + body), default=0)
    over = rows[h - 1] if isinstance(h, int) and h > 0 and sum(not absent(c) for c in rows[h - 1]) > 1 else None
    names = _names(rows[h] if isinstance(h, int) else None, width, over)
    lines = [sheet.number(start + i) for i in range(len(body))]
    body, lines, below = _notes(body, lines)
    cols, beside = [], []
    for j in range(width):
        cells = [r[j] if j < len(r) else None for r in body]
        if not isinstance(h, int) and all(absent(c) for c in cells):
            continue
        unnamed = isinstance(h, int) and names[j].startswith("Column ")
        said = [c for c in cells if not absent(c)] if unnamed else []
        if unnamed and not said:
            continue
        if unnamed and len(body) >= 30 and len(said) <= max(2, 0.02 * len(body)) and all(_looks(c) == "text" for c in said):
            beside += [text_of(c) for c in said]  # a remark printed beside or below the table, not a column of it
            continue
        cols.append(column(j, names[j], cells, lines, (types or {}).get(j), day_first, comma_decimal))
    return Shaped(h if isinstance(h, int) else None, cols, lines, [text_of(c) for r in rows[:start - 1 if start else 0] for c in r if isinstance(c, str)][:20], body, beside, below)


def _notes(body: list[list[Cell]], lines: list[int]) -> tuple[list[list[Cell]], list[int], list[tuple[int, str]]]:
    """Set aside what is printed under a table: lines at its end with a single text, where the table's own lines hold several cells."""
    held = [sum(not absent(c) for c in r) for r in body]
    usual = sorted(held)[len(held) // 2] if held else 0
    end = len(body)
    while end and held[end - 1] <= 1 and all(absent(c) or _looks(c) == "text" for c in body[end - 1]):
        end -= 1
    if usual < 3 or end < 3:
        return body, lines, []
    return body[:end], lines[:end], [(lines[i], next(text_of(c) for c in body[i] if not absent(c))) for i in range(end, len(body)) if held[i]]


def column(j: int, name: str, cells: list[Cell], lines: list[int], want: str | None = None, day_first: bool | None = None, comma_decimal: bool | None = None) -> Column:
    here = [c for c in cells if not absent(c)]
    if not here:
        return Column(j, name, want or "text", [None] * len(cells), 0, note="empty")
    nums, dates = number_style(here), date_style(here)
    if comma_decimal is not None and not nums.sure:
        nums = Numbers(comma_decimal, True, nums.percent)
    if day_first is not None and not dates.sure:
        dates = Dates(day_first, True)
    sample = here if len(here) <= 3000 else here[:: len(here) // 3000 + 1]
    named = bool(DATE_NAME.search(plain(name)))
    serial = named and all(isinstance(c, (int, float)) or (isinstance(c, str) and re.fullmatch(r"\d{5}(?:\.0+)?", c.strip())) for c in sample)
    stamps = _stamps(sample, plain(name)) if want != "number" else 0
    if stamps:
        cells = [None if absent(c) else datetime.fromtimestamp(int(c) / stamps, UTC).replace(tzinfo=None, microsecond=0) if text_of(c).isdigit() else c for c in cells]
        here = [c for c in cells if not absent(c)]
        sample = here if len(here) <= 3000 else here[:: len(here) // 3000 + 1]
    years = want in (None, "date") and _years(here, plain(name))
    if years:
        cells = [None if absent(c) else date(int(float(c)), 12, 31) for c in cells]
        sample = [c for c in cells if c]
    if len(here) > 1 and not want and all(isinstance(c, str) and (m := _Y_M.match(c.strip())) and int(m[2]) == (int(m[1]) + 1) % 100 for c in sample):
        want = "text"  # 2010-11, 2011-12: the years of an accounting period, not months
    as_date = sum(a_date(c, dates, serial) is not None for c in sample) / len(sample)
    as_num = sum(number(c, nums) is not None for c in sample) / len(sample)
    # a code with leading zeros is a name, not an amount
    code = sum(isinstance(c, str) and bool(re.fullmatch(r"0\d+", c.strip())) for c in sample) > 0.1 * len(sample) or bool(re.search(r"\b(?:cusip|isin|sedol|figi|lei|cik|zip|phone|postal|account|code|id)\b", name, re.I) and as_num < 1)
    kind = want or ("date" if as_date >= 0.8 and (as_num < 0.8 or named or as_date > as_num) else "number" if as_num >= 0.8 and not code else "text")
    out = Column(j, name, kind, [], 0)
    if kind == "text":
        out.values = [None if absent(c) else text_of(c) for c in cells]
    elif kind == "date":
        out.day_first, out.sure = dates.day_first, dates.sure
        out.values = [None if absent(c) else a_date(c, dates, serial) for c in cells]
        if any(isinstance(c, str) and _DMY.match(c.strip()) for c in sample):
            out.note = f"read as {'day/month/year' if dates.day_first else 'month/day/year'}" + ("" if dates.sure else ", which this column does not settle")
        clocks = [None if v is None else _clock(c) for v, c in zip(out.values, cells, strict=True)]
        days = [v for v in out.values if v]
        # the same time on every day, or two of them around the change to summer time, belongs to the source and not to the data
        if len(set(clocks) - {None}) > 1 and (len(set(days)) < len(days) or len(set(clocks) - {None}) > 2):
            out.moments = [f"{v}T{k}" if v else None for v, k in zip(out.values, clocks, strict=True)]
            out.note = (out.note + "; " if out.note else "") + ("times in UTC" if stamps else "times as the file states them")
        elif years:
            out.note = "years, shown by their last day"
    else:
        out.comma_decimal, out.sure, out.percent = nums.comma_decimal, nums.sure, nums.percent
        out.values = [None if absent(c) else number(c, nums) for c in cells]
        if any(isinstance(c, str) and "," in c for c in sample) or nums.comma_decimal:
            out.note = "decimal comma" if nums.comma_decimal else "decimal point"
            out.note += "" if nums.sure else ", which this column does not settle"
        if nums.percent:
            out.note = (out.note + "; " if out.note else "") + "percentages"
        if nums.remarks:
            out.note = (out.note + "; " if out.note else "") + f"letters behind figures ({nums.remarks}) taken as remarks"
    out.filled = sum(v is not None for v in out.values)
    out.bad = [(lines[i], text_of(c)) for i, c in enumerate(cells) if out.values[i] is None and not absent(c)]
    return out


def _years(cells: list[Cell], name: str) -> bool:
    """A column of years that runs in one direction is the time axis of its table."""
    if len(cells) < 3 or not re.fullmatch(r"(?:fiscal |calendar )?(?:year|years|yr|annee|jahr|ano|anno|jaar|date|period|time)", name):
        return False
    v = [int(float(text_of(c))) if re.fullmatch(r"\d{4}(?:\.0)?", text_of(c)) else 0 for c in cells]
    return min(v) >= 1500 and max(v) <= 2200 and (all(a < b for a, b in zip(v, v[1:], strict=False)) or all(a > b for a, b in zip(v, v[1:], strict=False)))


# ---------------------------------------------------------------------------------------------- what a column stands for
# Header words in English, French, German, Spanish, Italian, Portuguese and Dutch, without accents: names are compared that way.
ROLES: dict[str, tuple[str, str, bool, str]] = {  # role: (label, type, required, pattern)
    "company": ("Company or borrower", "text", True, r"^(?:portfolio )?(?:company|borrower|issuer|obligor|counterparty|client|customer|debtor)(?: name)?$|(?:company|borrower|issuer|obligor|counterparty|investee|debtor)(?: legal)? ?name|^name of (?:company|borrower|issuer)|^security name$|^holding(?:s)?(?: name)?$|^name$|^security$|^investment$|^asset(?: name)?$|^description$|^position$|^fund$|^entity|"
                r"^(?:nom (?:de |du |de l')?)?(?:l )?(?:emprunteur|societe|entreprise|emetteur|contrepartie|debiteur)|^nom$|^(?:name des )?(?:kreditnehmer|schuldner|emittent|unternehmen|gesellschaft|firma|kunde|gegenpartei)|^(?:nombre (?:del? )?(?:la )?)?(?:prestatario|deudor|emisor|empresa|compania|sociedad|contraparte)|^nombre$|"
                r"^(?:nome (?:del? |do |da )?)?(?:emittente|debitore|societa|azienda|controparte|mutuatario|devedor|emitente|emissor|tomador)|^nome$|^(?:naam (?:van de )?)?(?:kredietnemer|leningnemer|debiteur|bedrijf|tegenpartij|vennootschap|uitgevende)|^naam$"),
    "value": ("Value", "number", True, r"fair ?value|^fv$|market ?value|^mv$|^value$|carrying|current value|book value|^exposure$|outstanding|balance|^amount$|notional value|position value|total value|base mv|valuation|^nav$|"
              r"valeur|encours|^montant|^solde|capital restant|(?:markt|zeit|kurs|buch|bilanz|verkehrs) ?wert|^(?:aktueller |beizulegender )?wert\b|restschuld|^betrag|^saldo|valor|^importe|valore|controvalore|^importo|waarde|^bedrag|uitstaand"),
    "cost": ("Cost", "number", False, r"(?:amorti[sz]ed |book |total |purchase |original |acquisition )?cost(?: basis| value)?|^cost$|invested (?:capital|amount)|purchase price|"
             r"\bcout|prix (?:de revient|d.? ?achat|d.? ?acquisition)|valeur d.? ?(?:acquisition|achat)|anschaffungs|einstand|kaufpreis|einkaufs|\bkosten|\bcoste\b|\bcosto\b|precio de (?:compra|adquisicion)|prezzo di (?:acquisto|carico)|\bcusto\b|preco de (?:compra|aquisicao)|kostprijs|aankoop(?:prijs|waarde)"),
    "principal": ("Principal or face amount", "number", False, r"principal|par(?: value| amount)?$|^par\b|face(?: value| amount)?|notional|commitment|quantity|nominal|funded amount|nennwert|nennbetrag|darlehensbetrag|kreditbetrag|hauptsumme|montant (?:initial|du pret|nominal)|capitale|hoofdsom|nominaal|nominale"),
    "shares": ("Shares or units", "number", False, r"^(?:number of |no\.? of )?(?:shares|units|contracts)(?: held| owned)?$|shares held|quantity|qty|^nombre d|quantite|\banzahl|stuck(?:zahl)?|^menge$|\bacciones|cantidad|titulos|quantita|\bazioni|quantidade|\bacoes|\baantal|\bstuks"),
    "instrument": ("Type of instrument", "text", False, r"instrument|(?:security|investment|asset|loan|facility|debt|product) ?(?:type|class|kind|category)|^type$|^class$|tranche|seniority|^lien|^facility$|^loan$|asset class|^rang$|"
                   r"type (?:de |d.? ?)(?:pret|actif|titre|instrument|produit)|classe d.? ?actif|^nature$|(?:produkt|kredit|darlehens|wertpapier|anlage)art|gattung|tipo de (?:instrumento|activo|prestamo|ativo)|tipo (?:di )?(?:strumento|titolo|finanziamento)|strumento|soort"),
    "industry": ("Industry", "text", False, r"industry|sector|^gics|^naics|^sic\b|business description|secteur|branche|activite|sektor|wirtschaftszweig|settore|setor|industria|actividad|atividade|bedrijfstak"),
    "region": ("Country or region", "text", False, r"country|region|geograph|domicile|jurisdiction|^state$|location|^pays|^land$|^sitz(?:land)?$|^pais|^paese"),
    "maturity": ("Maturity", "date", False, r"maturity|matures|due date|^due$|expir|end date|final date|echeance|maturite|date de fin|fallig|laufzeitende|laufzeit bis|enddatum|vencim|scadenza|vervaldatum|einddatum|looptijd"),
    "acquired": ("Acquired on", "date", False, r"acqui(?:red|sition)|purchase date|trade date|settle|invest(?:ed|ment) date|origination|closing date|start date|initial date|date d.? ?(?:achat|octroi|entree)|date de debut|(?:kauf|erwerbs|anschaffungs|auszahlungs|start)datum|fecha de (?:compra|inicio|adquisicion)|data (?:di |d )?(?:acquisto|inizio)|data de (?:compra|aquisicao|inicio)|(?:aankoop|begin)datum"),
    "rate": ("Interest rate", "number", False, r"(?:all.?in |interest |current |total |cash )*(?:rate|coupon|yield)$|^(?:interest|coupon|yield)$|interest rate|coupon rate|all.?in|^taux|\bzins(?:satz|en)?$|^kupon$|^tasa|tipo de interes|^cupon$|^tasso|^cedola$|^taxa|^juros?$|^rente(?:voet)?$"),
    "spread": ("Spread", "number", False, r"spread|margin|basis points|^bps$|\bmarge\b|\bmargen|\bmargem|aufschlag|diferencial|opslag"),
    "floor": ("Rate floor", "number", False, r"floor|plancher|untergrenze|\bsuelo\b"),
    "pik_rate": ("Interest paid in kind", "number", False, r"\bpik\b|paid.?in.?kind|capitalises?$"),
    "base_rate": ("Reference rate", "text", False, r"(?:reference|base|benchmark|index|underlying) ?(?:rate|index)?$|^index$|^benchmark|taux de reference|referenzzins|tasa de referencia|tasso di riferimento|indexador|referentierente"),
    "currency": ("Currency", "text", False, r"currency|^ccy$|^cur\.?$|^curr\.?$|local currency|devise|monnaie|wahrung|moneda|divisa|^valuta$|moeda|^munt"),
    "as_of": ("Balance date", "date", False, r"as.?of|reporting date|report date|period(?: end)?|balance date|valuation date|position date|^date$|^quarter$|snapshot|stichtag|^datum$|berichtsdatum|date d.? ?(?:arrete|evaluation|inventaire)|date de (?:cloture|valorisation|reference)|^fecha$|fecha de (?:corte|referencia|valoracion)|^data$|data (?:di riferimento|base|de referencia)|peildatum"),
    "identifier": ("Line identifier", "text", False, r"identifier|cusip|isin|sedol|figi|\bwkn\b|^id$|loan (?:id|number|no)|loanx|reference|^ticker$|^symbol$|deal|contract|identifiant|kennung|(?:vertrags|kredit|darlehens)(?:nummer|nr)|numero|referencia|riferimento|contrat"),
}
_WORTH = re.compile(r"fair|market|\bfv\b|\bmv\b|marche|juste|markt|zeitwert|kurswert|mercado|razonable|mercato|equo|justo|reele")
_BUSINESS = re.compile(r"company|borrower|issuer|obligor|debtor|counterparty|emprunteur|societe|entreprise|emetteur|contrepartie|debiteur|kreditnehmer|schuldner|emittent|unternehmen|gesellschaft|gegenpartei|prestatario|deudor|emisor|empresa|compania|sociedad|contraparte|debitore|societa|azienda|controparte|mutuatario|devedor|emissor|emitente|tomador|nemer\b|bedrijf|tegenpartij|vennootschap")
_ROLE = {k: re.compile(v[3], re.I) for k, v in ROLES.items()}
ORDER = ("company", "value", "cost", "maturity", "pik_rate", "floor", "spread", "rate", "industry", "currency", "as_of", "principal", "instrument", "acquired", "region", "base_rate", "shares", "identifier")


def plain(s: str) -> str:
    """Lower case and without accents: "Échéance" and "ECHEANCE" are the same word."""
    return "".join(c for c in unicodedata.normalize("NFKD", s.replace("ß", "ss").replace("’", "'").lower()) if not unicodedata.combining(c))


def normal(name: str) -> str:
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", name)
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    return plain(re.sub(r"\s+", " ", re.sub(r"[_\-/.:]+", " ", s)).strip() or name)


def suggest(columns: list[Column]) -> dict[str, int]:
    """Which column plays which part, by its name and its type. One column plays one part."""
    out: dict[str, int] = {}
    for role in ORDER:
        want = ROLES[role][1]
        best, score = None, 0.0
        for c in columns:
            if c.index in out.values() or not c.filled:
                continue
            n = normal(c.name)
            m = _ROLE[role].search(n)
            if not m:
                continue
            if want == "text" and c.type != "text" and role != "identifier":
                continue
            if want != "text" and c.type != want:
                continue
            s = 1 + (m.end() - m.start()) / max(len(n), 1) + 0.5 * c.filled / max(len(c.values), 1)
            if role in ("value", "cost") and re.search(r"%|percent|pct|of net assets|change|prior|previous|pourcent|prozent|anteil|vorjahr|variation|veranderung|precedent|porcentaje|anterior|variazione|quota", n + c.name, re.I):
                s -= 1.2
            if role == "value" and _WORTH.search(n):
                s += 0.8
            if role == "company" and _BUSINESS.search(n):
                s += 0.8
            if s > score + 1e-9:
                best, score = c.index, s
        if best is not None and score > 0.6:
            out[role] = best
    if "company" not in out:  # the first text column with many different entries, when there is a value to go with it
        texts = [c for c in columns if c.type == "text" and c.index not in out.values() and c.filled >= 0.5 * len(c.values) and len({v for v in c.values if v}) > max(1 if len(c.values) > 1 else 0, 0.3 * c.filled)]
        if texts and "value" in out:
            out["company"] = texts[0].index
    return out


def suggest_scale(sh: Shaped, value: int | None) -> float:
    """1,000 or 1,000,000 when the header or the text above says amounts are stated in thousands or millions."""
    said = " ".join([*sh.above, *[c.name for c in sh.columns if value is None or c.index == value]]).lower()
    if re.search(r"in thousands|\(000.?s?\)|\$ ?000|’000|'000|\((?:\$|€|£)? ?k\)|\bthousands\b|000 omitted|\bin tausend|\btsd\b|\bteur\b|\bt€|\bkeur\b|\bk€|en milliers|en miles|in migliaia|em milhares|in duizenden", said):
        return 1e3
    return 1e6 if re.search(r"in millions|\((?:\$|€|£)? ?(?:m|mm|mn|mio)\)|\$ ?(?:m|mm|mn)\b|\bmillions\b|in mio|\bmio\b|\bmeur\b|\bm€|in millionen|en millones|in milioni|em milhoes|in miljoenen", plain(said)) else 1.0


def destination(sh: Shaped, roles: dict[str, int]) -> str:
    """Where the table belongs: a portfolio of positions, a series over time, or a table to look through."""
    by = {c.index: c for c in sh.columns}
    dates = [c for c in sh.columns if c.type == "date" and c.filled >= 0.9 * len(sh.lines)]
    nums = [c for c in sh.columns if c.type == "number"]
    credit = {"cost", "maturity", "spread", "rate", "principal", "instrument"} & set(roles)
    if "company" in roles and "value" in roles and credit:
        return "portfolio"
    for d in dates:
        distinct = len(set(d.moments or d.values))
        if nums and distinct >= 3 and (distinct >= 0.9 * len(sh.lines) or not roles.get("company")) and len(sh.lines) >= 3 and distinct > 0.5 * len(sh.lines):
            return "series"
    if "company" in roles and "value" in roles and by[roles["company"]].name and (_BUSINESS.search(n := normal(by[roles["company"]].name)) or re.search(r"holding|security", n)):
        return "portfolio"
    return "table"
