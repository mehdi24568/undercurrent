"""From source lines to positions.

One position is spread over several lines of the data set: balances on one, terms such as the acquisition date on another.
Lines belong together when they share filing, date and the filer's own investment identifier. A cell that is empty in the
source stays empty here; nothing is filled in.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from functools import lru_cache

EE = " [Extensible Enumeration]"
IDENTIFIER = "Investment, Identifier Axis"
VENTURE_AXIS = "Investment Company, Nonconsolidated Subsidiary Axis"
HEAD = {"adsh", "cik", "name", "ddate", "qtrs", "form", "filed", "period", "inlineurl", "cstm"}

# source column → (field, type)
FIELDS: dict[str, tuple[str, str]] = {
    "Investment Owned, Fair Value": ("fair_value", "number"),
    "Investment Owned, Cost": ("cost", "number"),
    "Investment Owned, Balance, Principal Amount": ("principal", "number"),
    "Investment Owned, Balance, Shares": ("shares", "number"),
    "Investment Owned, Net Assets, Percentage": ("pct_net_assets", "number"),
    "Investment Interest Rate": ("rate", "number"),
    "Investment, Basis Spread, Variable Rate": ("spread", "number"),
    "Investment, Interest Rate, Floor": ("floor", "number"),
    "Investment, Interest Rate, Paid in Cash": ("cash_rate", "number"),
    "Investment, Interest Rate, Paid in Kind": ("pik_rate", "number"),
    "Investment, Variable Interest Rate, Type" + EE: ("base_rate", "tag"),
    "Investment Maturity Date": ("maturity", "date"),
    "Investment, Acquisition Date": ("acquired", "date"),
    "Investment, Issuer Name" + EE: ("issuer", "tag"),
    "Investment, Type" + EE: ("instrument", "tag"),
    "Investment, Industry Sector" + EE: ("industry", "tag"),
    "Investment, Issuer Geographic Region" + EE: ("region", "tag"),
    "Investment, Issuer Affiliation" + EE: ("affiliation", "tag"),
}
COLUMN = {f: (col, typ) for col, (f, typ) in FIELDS.items()}
AXES = ("Industry Sector Axis", "Investment Type Axis", "Investment, Issuer Affiliation Axis", "Investment Axis",
        "Investment, Name Axis", "Investment, Issuer Name Axis", VENTURE_AXIS)

# WhiteHorse tags these only in its own schedule; the joint venture's schedule in the same filing carries none of them.
OWN_ONLY = ("Investment Owned, Net Assets, Percentage", "Investment, Issuer Affiliation" + EE, "Investment, Non-income Producing [true false]",
            "Investment, Restriction Status [true false]", "Investment, Significant Unobservable Input [true false]")
# A schedule line always states at least one of these. A line without any repeats a position elsewhere in the filing.
SCHEDULE_TERMS = ("Investment, Industry Sector" + EE, "Investment, Issuer Geographic Region" + EE, "Investment, Acquisition Date")

KINDS = {"first_lien": "First lien loans", "second_lien": "Second lien loans", "junior": "Unsecured and subordinated debt",
         "equity": "Equity and warrants", "venture": "Joint venture", "other": "Not classified"}
DEBT = ("first_lien", "second_lien", "junior")


@dataclass
class Line:
    line_no: int
    sha256: str
    cells: dict[str, str]


def lines(header: bytes, body: Iterable[tuple[int, bytes]]) -> Iterator[Line]:
    """Source lines as dictionaries of their filled cells. Quoting follows ordinary CSV rules, as the readme states."""
    names = _split(header)
    for no, raw in body:
        text = raw.rstrip(b"\r\n")
        values = _split(text)
        if len(values) != len(names):
            raise ValueError(f"line {no} has {len(values)} cells, the header has {len(names)}")
        yield Line(no, hashlib.sha256(text).hexdigest(), {k: v for k, v in zip(names, values, strict=True) if v != ""})


def _split(raw: bytes) -> list[str]:
    return next(csv.reader(io.StringIO(raw.decode("utf-8").rstrip("\r\n"), newline=""), delimiter="\t"), [])


def header_names(header: bytes) -> list[str]:
    return _split(header)


def tag(value: str) -> str:
    """The local name of a tag: ``http://…#PanosBrandsLlcMember`` → ``PanosBrandsLlcMember``."""
    return value.rsplit("#", 1)[-1].strip()


_JOIN = {"And": "and", "Of": "of", "Or": "or", "The": "the", "For": "for"}


@lru_cache(maxsize=4096)
def words(member: str) -> str:
    """A tag as readable words: ``PackagedFoodsAndMeatsMember`` → ``Packaged foods and meats``."""
    s = re.sub(r"(Member|Domain|Axis)$", "", member)
    s = s.replace("ClassALLCInterests", "Class A LLC Interests").replace("LLCInterests", "LLC Interests").replace("ITConsulting", "IT Consulting").replace("LIBOR", " LIBOR").replace("SofrOvernight", " SOFR overnight")
    parts = re.findall(r"[A-Z]+(?=[A-Z][a-z]|\b|_|$)|[A-Z]?[a-z]+|[A-Z]|\d+", s)
    out = []
    for i, p in enumerate(parts):
        out.append(p if (p.isupper() and len(p) > 1) or (i == 0) else _JOIN.get(p, p.lower() if len(p) > 1 else p))
    return " ".join(out).replace("Multi utilities", "Multi-utilities")


REGIONS = {"NorthAmericaMember": "North America", "CA": "Canada", "KY": "Cayman Islands"}
AFFILIATIONS = {"InvestmentUnaffiliatedIssuerMember": "Unaffiliated", "InvestmentAffiliatedIssuerNoncontrolledMember": "Affiliated, not controlled",
                "InvestmentAffiliatedIssuerControlledMember": "Controlled", "InvestmentAffiliatedIssuerMember": "Affiliated"}


def rate_name(member: str) -> str:
    """The reference rate, or nothing when the filer put a tag of another kind in this column."""
    m = member.lower()
    if "sofr" in m or "securedovernight" in m:
        term = next((f"{n}-month " for n, w in (("1", "onemonth"), ("3", "threemonth"), ("6", "sixmonth")) if w in m), "")
        return "Overnight SOFR" if "indexswap" in m else f"{term}SOFR"
    for key, label in (("londoninterbank", "LIBOR"), ("canadianovernight", "CORRA"), ("canadiandollaroffered", "CDOR"), ("canadaprime", "Canada prime"),
                       ("primerate", "Prime"), ("baserate", "Base rate"), ("euro", "EURIBOR"), ("sterling", "SONIA"), ("sonia", "SONIA")):
        if key in m:
            return label
    return ""


FOREIGN = {"CORRA", "CDOR", "Canada prime", "EURIBOR", "SONIA"}


def kind_of(instrument: str | None, venture: bool) -> str:
    if venture:
        return "venture"
    if not instrument:
        return "other"
    m = instrument.lower()
    if "secondlien" in m:
        return "second_lien"
    if "unsecured" in m or "subordinated" in m:
        return "junior"
    if "firstlien" in m or "superpriority" in m or "loan" in m:
        return "first_lien"
    if re.search(r"stock|unit|share|interest|warrant|equit|common|preferred", m):
        return "equity"
    return "other"


@dataclass
class Read:
    """One position as read, before it is stored."""

    accession: str
    as_of: str
    period: str
    identifier: str
    lines: list[Line] = field(default_factory=list)
    cells: dict[str, str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    schedule: str = "own"

    def value(self, name: str):
        col, typ = COLUMN[name]
        return parse(self.cells[col], typ) if col in self.cells else None


class BadCell(ValueError):
    pass


def parse(raw: str, typ: str):
    raw = raw.strip()
    if raw == "":
        return None
    if typ == "number":
        try:
            v = float(raw)
        except ValueError as e:
            raise BadCell(f"not a number: {raw[:40]!r}") from e
        if v != v or v in (float("inf"), float("-inf")):
            raise BadCell(f"not a number: {raw[:40]!r}")
        return v
    if typ == "date":
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", raw):
            raise BadCell(f"not a date: {raw[:40]!r}")
        return raw
    return tag(raw)


def positions(rows: Iterable[Line], place: Callable[[dict[str, str]], str] | None = None) -> list[Read]:
    """Group lines into positions. Two lines that state different values for the same cell are reported, not merged away."""
    found: dict[tuple[str, str, str], Read] = {}
    for ln in rows:
        c = ln.cells
        ident = c.get(IDENTIFIER, "")
        if not ident:
            continue
        k = (c["adsh"], c["ddate"], ident)
        r = found.setdefault(k, Read(c["adsh"], c["ddate"], c["period"], ident))
        r.lines.append(ln)
        for col, v in c.items():
            if col in HEAD:
                continue
            if col in r.cells and r.cells[col] != v:
                r.problems.append(f"{col}: two values in the source, {r.cells[col]} and {v}")
            else:
                r.cells[col] = v
    out = list(found.values())
    for r in out:
        r.schedule = (place or by_columns)(r.cells)
        for col, (_, typ) in FIELDS.items():
            if col in r.cells:
                try:
                    parse(r.cells[col], typ)
                except BadCell as e:
                    r.problems.append(f"{col}: {e}")
                    del r.cells[col]
        if r.schedule != "repeat":
            for name, label in (("fair_value", "no fair value tagged"), ("cost", "no cost tagged")):
                if r.value(name) is None:
                    r.problems.append(label)
            base = r.value("base_rate")
            if base and rate_name(base) in FOREIGN:
                r.problems.append("priced off a foreign reference rate; the data set does not state the currency of the principal")
    return out


def by_columns(cells: dict[str, str]) -> str:
    """WhiteHorse's own habit of tagging. Which schedule a line belongs to: the company's own, the joint venture's, or a repeat of a line stated elsewhere."""
    if any(c in cells for c in OWN_ONLY):
        return "own"
    return "venture" if any(c in cells for c in SCHEDULE_TERMS) else "repeat"


_INSTRUMENT = re.compile(
    r"[\s,\-–]+(?:(?:Super\s?-?\s?Senior|Super\s?-?\s?Priority|Superpriority|Priority|Senior(?!\s+Loan\s+Fund)|Amended|First\s+Lien|Second\s+Lien|1st\s+Lien|2nd\s+Lien|Unsecured|Subordinated|Delayed\s+Draw|"
    r"Term\s+Loan|Revolv\w+|Bridge|Loans?\b(?!\s+Fund)|Preferred|Common|Class\s+[A-Z0-9\-]+|Series|Warrants?|LLC\s+Interests?|Limited\s+Partner\w*|LP\s+Interests?|Partnership\s+Interests?|"
    r"Membership|Equity\b|Units?\b|Shares?\b|Interests?\b|Ordinary|Rollover|Investor|Holdings\s+Units).*)$", re.I)


@lru_cache(maxsize=16384)
def issuer_name(identifier: str) -> str:
    """The company part of an investment identifier: everything before the first words that name an instrument.

    ``PANOS Brands, LLC First Lien Secured Term Loan One`` → ``PANOS Brands, LLC``. Presentation only: identity rests on
    the filer's issuer tag, never on this text.
    """
    s = re.sub(r"\s+", " ", re.sub(r"(\w)amp;(\w)", r"\1&\2", identifier).replace(" amp; ", " & ")).strip()
    m = _INSTRUMENT.search(s)
    while m and m.start() < 3:
        m = _INSTRUMENT.search(s, m.start() + 1)
    name = re.sub(r"\.\.+$", ".", (s[:m.start()] if m else s).strip(" ,-–")) or s
    return re.sub(r"\b(LLC|LP|Holdings|Solutions)\.$", r"\1", name)


def best_name(identifiers: Iterable[str]) -> tuple[str, str]:
    """The name most of an issuer's identifiers agree on, with the identifier it was read from."""
    ids = list(identifiers)
    names = Counter(issuer_name(i) for i in ids)
    top = max(names, key=lambda n: (names[n], -len(n)))
    return top, next(i for i in ids if issuer_name(i) == top)


def trade_names(identifier: str) -> list[str]:
    """Names the filer itself adds in brackets: ``(d/b/a …)``, ``(f/k/a …)``."""
    return [m.strip(" .") for m in re.findall(r"\((?:d/b/a|f/k/a|dba|fka)\s+((?:[^()]|\([^()]*\))+)\)", identifier, re.I)]


def total_rows(rows: Iterable[Line]) -> list[tuple[dict[str, str], Line]]:
    """Lines without an identifier: the filer's own totals, by the axes they are broken down by."""
    out = []
    for ln in rows:
        c = ln.cells
        if IDENTIFIER in c:
            continue
        axes = {k: v for k, v in c.items() if k.endswith("Axis")}
        out.append((axes, ln))
    return out


# ---------------------------------------------------------------------------------------------- who the issuer is
@lru_cache(maxsize=16384)
def bare(name: str) -> str:
    """A printed name without brackets, case and punctuation. The legal form stays: ``X LLC`` and ``X Inc`` differ."""
    return re.sub(r"[^a-z0-9&]", "", re.sub(r"\([^()]*(?:\([^()]*\)[^()]*)*\)", "", name).lower())


@dataclass
class IssuerEntry:
    member: str
    name: str
    read_from: str
    tags: list[str]


@dataclass
class IssuerBook:
    """Who issued each position, from two things the filer states: the issuer tag and the name printed in the line.

    They nearly always agree. Where a filing tags a line with one company while the line names another company that the
    filer tags elsewhere, the printed name decides and the conflict is recorded with the position. Resemblance between
    two different names never joins them.
    """

    entries: dict[str, IssuerEntry] = field(default_factory=dict)  # by canonical tag
    canonical: dict[str, str] = field(default_factory=dict)  # tag → canonical tag
    by_name: dict[str, str] = field(default_factory=dict)  # bare printed name → canonical tag
    shared_lines: Counter = field(default_factory=Counter)  # pairs of issuers under which one line was tagged

    @classmethod
    def build(cls, reads: Iterable[Read], aliases: dict[str, str] | None = None) -> IssuerBook:
        """``aliases`` joins tags that are known, for a stated reason, to be the same entity."""
        book, aliases = cls(), aliases or {}
        ids: dict[str, list[tuple[str, str]]] = {}
        for r in reads:
            if (t := r.value("issuer")) and r.schedule != "repeat":
                ids.setdefault(t, []).append((r.period, r.identifier))
        groups: dict[str, list[str]] = {}
        named = {t: best_name(i for _, i in v) for t, v in ids.items()}
        for t in named:
            groups.setdefault(bare(named[aliases.get(t, t)][0] if aliases.get(t, t) in named else named[t][0]), []).append(t)
        for key, tags in groups.items():
            # the tag in latest use represents the issuer; earlier spellings of the tag stay listed
            top = max(tags, key=lambda t: (t not in aliases, max(p for p, _ in ids[t]), len(ids[t]), t))
            book.entries[top] = IssuerEntry(top, named[top][0], named[top][1], sorted(tags))
            book.by_name[key] = top
            for t in tags:
                book.canonical[t] = top
                book.by_name.setdefault(bare(named[t][0]), top)
        lines_of: dict[str, set[str]] = {}
        for t, v in ids.items():
            for _, i in v:
                lines_of.setdefault(i, set()).add(book.canonical[t])
        for owners in lines_of.values():
            for a in owners:
                for b in owners:
                    if a < b:
                        book.shared_lines[(a, b)] += 1
        return book

    def issuer(self, r: Read) -> tuple[str | None, str | None]:
        """The canonical tag of a position's issuer, and a sentence when tag and text disagree."""
        t = r.value("issuer")
        printed = self.by_name.get(bare(issuer_name(r.identifier)))
        if t is None:
            return printed, None if printed is None else "no issuer tagged; taken from the printed name"
        mine = self.canonical.get(t)
        if mine is None:
            return None, None
        if printed and printed != mine and bare(issuer_name(r.identifier)) != bare(self.entries[mine].name):
            return printed, f"tagged as {self.entries[mine].name}, but the line names {self.entries[printed].name}; grouped by the printed name"
        return mine, None


_GENERIC = {"the", "new", "us", "u", "s", "global", "american", "national", "first", "united", "holdings", "group", "industrial"}


def related(book: IssuerBook) -> list[tuple[str, str, str]]:
    """Pairs of issuers that may belong together, with the reason. For review only: nothing in the filing confirms them."""
    out: dict[tuple[str, str], str] = {}
    trade: dict[str, dict[str, str]] = {}
    for t, e in book.entries.items():
        for n in trade_names(e.read_from):
            trade.setdefault(bare(n), {})[t] = n
    for owners in trade.values():
        for a in owners:
            for b in owners:
                if a < b:
                    out[(a, b)] = f"The filer gives both the same other name: {owners[a]}"
    for key, owners in trade.items():
        if other := book.by_name.get(key):
            for a, n in owners.items():
                if a != other:
                    out.setdefault((min(a, other), max(a, other)), f"The filer names one of them as {n}, which is the name of the other")
    lead = {t: re.findall(r"[a-z0-9&]+", e.name.lower().split("(")[0]) for t, e in book.entries.items()}
    for owners in trade.values():
        for a, n in owners.items():
            other_name = re.findall(r"[a-z0-9&]+", n.lower())
            for b in lead:
                if b != a and len(other_name) > 1 and not set(other_name[:2]) <= _GENERIC and lead[b][:len(other_name)] == other_name:
                    out.setdefault((min(a, b), max(a, b)), f"The filer names one of them as {n}; the name of the other begins the same way")
    for (a, b), n in book.shared_lines.items():
        common = (set(lead[a]) & set(lead[b])) - _GENERIC - {"llc", "inc", "lp", "corp", "co", "corporation", "acquisition", "parent", "company"}
        if common:
            out.setdefault((min(a, b), max(a, b)), f"The filer has tagged the same investment line under both names in {'one filing or more' if n < 2 else f'{n} lines'}")
    tags = sorted(lead)
    for i, a in enumerate(tags):
        for b in tags[i + 1:]:
            x, y = lead[a][:2], lead[b][:2]
            if len(x) == 2 and x == y and not set(x) <= _GENERIC | {"acquisition"}:
                out.setdefault((a, b), f"Both names begin with \"{' '.join(book.entries[a].name.split()[:2])}\"")
    return [(a, b, why) for (a, b), why in sorted(out.items())]
