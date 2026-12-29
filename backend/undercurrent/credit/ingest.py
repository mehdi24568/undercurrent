"""Storing source lines, deriving positions from them, and checking the result against reported totals.

Two steps, kept apart. ``record`` writes files and lines as they were published; those rows are never changed again.
``derive`` rebuilds everything else from them, so a better parser can be applied to old records without fetching anything.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from . import PARSER_VERSION, WHITEHORSE, generic
from . import reading as rd
from .sec import order
from .store import (
    Artifact,
    Candidate,
    Check,
    Coverage,
    Fact,
    Filer,
    Filing,
    Issuer,
    Position,
    RawRow,
    SourceColumn,
)

EASTERN = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class Profile:
    """What has to be known about a lender to read its schedules. ``studied`` ones were established by hand, filing by
    filing; every other lender is read by the general rules in ``generic``, which are tested against its own totals."""

    cik: str
    short: str
    venture: str = ""
    venture_name: str = ""
    venture_member: str = ""
    venture_tags: tuple[str, ...] = ()
    aliases: dict[str, str] = field(default_factory=dict)
    venture_text: str = ""
    studied: bool = False
    doc: str = "filing"


PROFILES = {WHITEHORSE: Profile(
    cik=WHITEHORSE, short="WhiteHorse", venture="STRS JV", venture_name="WHF STRS Ohio Senior Loan Fund", venture_member="STRS JV [Member]", studied=True,
    venture_tags=("WHFSTRSOhioSeniorLoanFundLLCMember", "WHFSTRSOhioSeniorLoanFundMember"),
    aliases={"WHFSTRSOhioSeniorLoanFundMember": "WHFSTRSOhioSeniorLoanFundLLCMember"},
    venture_text="WHF STRS Ohio Senior Loan Fund LLC, a joint venture with the State Teachers Retirement System of Ohio. "
                 "WhiteHorse files the venture's own loan schedule inside its report.")}


_FORM = re.compile(r"[,\s]+(?:inc|llc|l\.l\.c|corp|corporation|lp|l\.p|ltd|trust|company|co)\.?$", re.I)


def short_name(name: str) -> str:
    """A lender's name for running text: ``ARES CAPITAL CORP`` → ``Ares Capital``."""
    s = re.sub(r"\s*[/\\][A-Z]{2,3}[/\\]?$", "", name.strip())
    while _FORM.search(s):
        s = _FORM.sub("", s)
    keep = {"bdc", "ii", "iii", "iv", "ix", "xi", "x", "ab", "tcw", "tcp", "slr", "agl", "aps", "cifc", "cion", "fs", "kkr", "hps", "msc", "msd", "nmf", "slf", "oha", "pgim", "pimco", "tpg", "wti", "lgam", "nc", "sl", "ul", "us", "bcp", "bip", "ccs", "scp", "hc", "dl", "jp", "bsp", "5c", "26north", "ag"}
    if s.isupper():
        s = " ".join(w if w.lower() in keep or not w.isalpha() and len(w) < 4 else w.capitalize() if w.lower() not in {"of", "and", "the"} else w.lower() for w in s.split())
    return s


def profile_of(s: Session, cik: str) -> Profile:
    if cik in PROFILES:
        return PROFILES[cik]
    f = s.get(Filer, cik)
    return Profile(cik=cik, short=short_name(f.name) if f else cik, doc=(f.detail or {}).get("doc", "filing") if f else "filing")


@dataclass
class Member:
    """Kept lines of one file of an archive, byte for byte, with their line numbers."""

    name: str
    checksum: str
    header: bytes
    lines: list[tuple[int, bytes]]
    total: int


@dataclass
class Extract:
    name: str
    url: str
    last_modified: str
    size: int
    retrieved_at: datetime
    origin: str
    members: list[Member] = field(default_factory=list)
    coverage: list[dict] = field(default_factory=list)


def split_member(name: str, checksum: str, data: bytes, cik: str) -> Member:
    """Keep the header and the lines of one filer. The CIK is a column of its own, so the match is exact."""
    rows = data.split(b"\n")
    if rows and rows[-1].strip() == b"":
        rows.pop()
    if not rows:
        return Member(name, checksum, b"", [], 0)
    names = rd.header_names(rows[0])
    if "adsh" not in names or "cik" not in names:
        raise ValueError(f"{name}: the columns adsh and cik are missing; the layout of the file has changed")
    at, want = names.index("cik"), cik.encode()
    keep = [(i, r) for i, r in enumerate(rows[1:], 2) if (c := r.split(b"\t", at + 1)) and len(c) > at and c[at].strip(b'"\r') == want]
    return Member(name, checksum, rows[0], keep, len(rows) - 1)


def coverage_of(name: str, data: bytes) -> list[dict]:
    """How many current positions each filer states in a data set, and how many name their issuer by tag."""
    rows = data.split(b"\n")
    if len(rows) < 2:
        return []
    names = rd.header_names(rows[0])
    need = {k: names.index(k) for k in ("cik", "name", "ddate", "period") if k in names}
    ident, issuer = names.index(rd.IDENTIFIER), names.index("Investment, Issuer Name" + rd.EE) if "Investment, Issuer Name" + rd.EE in names else None
    if len(need) < 4:
        return []
    seen: dict[tuple[str, str, str], tuple[set, set]] = {}
    for r in rows[1:]:
        c = r.split(b"\t")
        if len(c) != len(names) or c[need["ddate"]] != c[need["period"]] or not c[ident]:
            continue
        k = (c[need["cik"]].decode(), c[need["name"]].decode("utf-8", "replace"), c[need["period"]].decode())
        a, b = seen.setdefault(k, (set(), set()))
        a.add(c[ident])
        if issuer is not None and c[issuer].strip():
            b.add(c[ident])
    return [{"dataset": name, "cik": k[0], "name": k[1], "period": k[2], "positions": len(a), "tagged": len(b)} for k, (a, b) in seen.items()]


# ---------------------------------------------------------------------------------------------- step one: record
def _put(s: Session, table, rows: list[dict]) -> None:
    """Insert many rows. An empty list writes nothing; SQLAlchemy would write one row of defaults."""
    if rows:
        s.execute(insert(table), rows)


def artifact(s: Session, **kw) -> tuple[Artifact, bool]:
    """The stored record of a file, created if this exact content was not stored before."""
    q = select(Artifact).where(Artifact.name == kw["name"], Artifact.member == kw.get("member", ""), Artifact.checksum == kw["checksum"])
    if a := s.execute(q).scalar_one_or_none():
        return a, False
    a = Artifact(parser_version=PARSER_VERSION, **kw)
    s.add(a)
    s.flush()
    return a, True


def record(s: Session, x: Extract) -> int:
    """Write an extract. Returns the number of source lines that were new."""
    new = 0
    for m in x.members:
        a, fresh = artifact(s, provider="U.S. Securities and Exchange Commission", kind="bdc_data_set", name=x.name, member=m.name, url=x.url,
                            last_modified=x.last_modified, size=x.size, checksum=m.checksum, lines_total=m.total, lines_kept=len(m.lines),
                            retrieved_at=x.retrieved_at, origin=x.origin, note="" if m.total else "The published file is empty.")
        if not fresh or not m.header:
            continue
        rows = [dict(artifact_id=a.id, accession=ln.cells.get("adsh", ""), line_no=ln.line_no, sha256=ln.sha256, cells=ln.cells) for ln in rd.lines(m.header, m.lines)]
        if rows:
            s.connection().execute(insert(RawRow.__table__), rows)
        new += len(rows)
        if m.name == "soi.tsv":
            _columns(s, x.name, rd.header_names(m.header), Counter(k for r in rows for k in r["cells"]))
    if x.coverage:
        s.execute(delete(Coverage).where(Coverage.dataset == x.name))
        _put(s, Coverage, x.coverage)
    return new


def _columns(s: Session, dataset: str, names: list[str], filled: Counter) -> None:
    known = {c.name: c for c in s.execute(select(SourceColumn).execution_options(populate_existing=True)).scalars()}
    fresh, seen = [], []
    for n in names:
        if n in rd.HEAD:
            continue
        f = rd.FIELDS.get(n, (None,))[0] or ("placement" if n in rd.OWN_ONLY else "axis" if n in rd.AXES or n == rd.IDENTIFIER else None)
        c = known.get(n)
        if c is None:
            fresh.append(dict(name=n, field=f, first_seen=dataset, last_seen=dataset, datasets=1, values=filled[n]))
        else:
            seen.append(dict(name=n, field=f, first_seen=min(c.first_seen, dataset, key=order), last_seen=max(c.last_seen, dataset, key=order), datasets=c.datasets + 1, values=c.values + filled[n]))
    _put(s, SourceColumn, fresh)
    if seen:
        s.execute(update(SourceColumn), seen)


# company facts: concept → why it is read
CONCEPTS = ("InvestmentOwnedAtFairValue", "InvestmentOwnedAtCost", "StockholdersEquity", "AssetsNet", "Assets", "Liabilities", "LongTermDebt",
            "CashAndCashEquivalentsAtCarryingValue", "NetAssetValuePerShare", "FinancingReceivableRecordedInvestmentNonaccrualStatus")
NUMERIC = ("EquityMethodInvestmentOwnershipPercentage", "FinancingReceivablesRecordedInvestmentNonAccrualStatusFairValueDisclosure",
           "FinancingReceivableRecordedInvestmentNonaccrualStatus", "InvestmentOwnedAtFairValueNonAccrualStatus")


def record_facts(s: Session, payload: dict, url: str, retrieved_at: datetime, origin: str) -> int:
    """EDGAR's company facts: totals of each filing, from a channel that is independent of the BDC data sets."""
    text = json.dumps(payload, sort_keys=True).encode()
    a, fresh = artifact(s, provider="U.S. Securities and Exchange Commission", kind="company_facts", name="EDGAR company facts", url=url, size=len(text),
                        checksum=hashlib.sha256(text).hexdigest(), retrieved_at=retrieved_at, origin=origin,
                        note="Only the concepts used here are kept; each entry is unchanged.")
    if not fresh:
        return 0
    s.execute(delete(Fact).where(Fact.artifact_id.in_(select(Artifact.id).where(Artifact.kind == "company_facts"))))
    filings = {f.accession: f.period for f in s.execute(select(Filing)).scalars()}
    rows = []
    for concept in CONCEPTS:
        for unit, entries in payload.get("facts", {}).get("us-gaap", {}).get(concept, {}).get("units", {}).items():
            for e in entries:
                if filings.get(e["accn"]) == e["end"] and not e.get("start"):
                    rows.append(dict(accession=e["accn"], concept=concept, as_of=e["end"], dimension="", value=float(e["val"]), unit=unit, artifact_id=a.id))
    _put(s, Fact, rows)
    return len(rows)


def record_filer(s: Session, cik: str, payload: dict, url: str, retrieved_at: datetime, origin: str) -> None:
    text = json.dumps(payload, sort_keys=True).encode()
    artifact(s, provider="U.S. Securities and Exchange Commission", kind="submissions", name="EDGAR submissions", url=url, size=len(text),
             checksum=hashlib.sha256(text).hexdigest(), retrieved_at=retrieved_at, origin=origin)
    keep = {k: payload.get(k) for k in ("name", "tickers", "exchanges", "stateOfIncorporation", "lei", "formerNames", "fiscalYearEnd")}
    f = s.get(Filer, cik) or Filer(cik=cik, name=payload["name"], detail={})
    f.name, f.detail = payload["name"], {**(f.detail or {}), **keep}
    s.add(f)


# ---------------------------------------------------------------------------------------------- step two: derive
def available_at(accepted: datetime, filed: str) -> tuple[datetime, str]:
    """When the public could first read a filing. EDGAR publishes on receipt until 17:30 Eastern; a later submission gets
    the next business day's filing date and appears that morning at 06:00."""
    local = accepted.replace(tzinfo=UTC).astimezone(EASTERN)
    if local.date().isoformat() >= filed:
        return accepted, "On acceptance by EDGAR"
    y, m, d = map(int, filed.split("-"))
    at = datetime.combine(datetime(y, m, d).date(), time(6), EASTERN).astimezone(UTC).replace(tzinfo=None)
    return at, "Received after 17:30 Eastern, so published at 06:00 on the filing date"


def _iso(d: str) -> str:
    return d if "-" in d else f"{d[:4]}-{d[4:6]}-{d[6:8]}"


def derive(s: Session, cik: str) -> dict:
    """Rebuild filings, positions, issuers and checks of one filer from the stored lines."""
    ours = select(Filing.accession).where(Filing.cik == cik)
    # a comparison with the original document needs the network, so a finished one is carried over
    verified = {c.accession: dict(status=c.status, extracted=c.extracted, reported=c.reported, unit=c.unit, against=c.against, note=c.note)
                for c in s.execute(select(Check).where(Check.accession.in_(ours), Check.code == "original", Check.status != "outstanding")).scalars()}
    for t in (Position, Check):
        s.execute(delete(t).where(t.accession.in_(ours)))
    s.execute(delete(Candidate).where(Candidate.scheme == "issuer"))
    _filings(s, cik)
    s.flush()
    filings = {f.accession: f for f in s.execute(select(Filing).where(Filing.cik == cik)).scalars()}
    profile = profile_of(s, cik)
    soi = _latest(s, "soi.tsv")
    rows: list[rd.Line] = []
    raw_id: dict[int, int] = {}
    for r in s.execute(select(RawRow.id, RawRow.line_no, RawRow.sha256, RawRow.cells, RawRow.accession).where(RawRow.artifact_id.in_(soi)).order_by(RawRow.id)):
        if r.cells.get("cik") != cik or r.accession not in filings:
            continue
        ln = rd.Line(r.line_no, r.sha256, r.cells)
        raw_id[id(ln)] = r.id
        rows.append(ln)
    choices: dict[str, generic.Choice] = {}
    if profile.studied:
        reads = rd.positions(rows)
        book = rd.IssuerBook.build(reads, profile.aliases)
    else:
        reads, book, choices = _general(s, rows, filings)
    s.execute(delete(Issuer).where(Issuer.cik == cik))
    _put(s, Issuer, [dict(key=f"{cik}:{e.member}", cik=cik, member=e.member, name=e.name, name_source=e.read_from[:300]) for e in book.entries.values()])
    out = []
    for r in reads:
        member, conflict = book.issuer(r) if r.schedule != "repeat" else (None, None)
        problems = [q for q in r.problems if r.schedule != "repeat" or not q.startswith("no ")] + ([conflict] if conflict else [])
        venture = member in profile.venture_tags
        g = {n: r.value(n) for n in ("fair_value", "cost", "principal", "shares", "pct_net_assets", "rate", "spread", "floor", "cash_rate", "pik_rate", "maturity", "acquired")}
        inst, ind, reg, aff, base = (r.value(n) for n in ("instrument", "industry", "region", "affiliation", "base_rate"))
        kind = rd.kind_of(inst, venture and r.schedule == "own")
        industry = re.sub(r"\s+(?:sector|industry)$", "", rd.words(ind)) if ind else None
        base = (rd.rate_name(base) or None) if base else None
        if not profile.studied and r.schedule != "repeat":  # what is not tagged is read from the printed line
            company, printed = generic.company_in(r.identifier)
            kind = kind if kind != "other" else generic.kind_in(r.identifier, company, bool(g["rate"] or g["spread"] or g["principal"]))
            industry, base = industry or printed, base or generic.rate_in(r.identifier)
        out.append(dict(accession=r.accession, cik=cik, as_of=r.as_of, current=r.as_of == r.period, identifier=r.identifier, schedule=r.schedule,
                        issuer_key=f"{cik}:{member}" if member else None, instrument=rd.words(inst) if inst else None, kind=kind, industry=industry, region=rd.REGIONS.get(reg, rd.words(reg)) if reg else None,
                        affiliation=rd.AFFILIATIONS.get(aff, rd.words(aff)) if aff else None, base_rate=base,
                        raw_ids=[raw_id[id(x)] for x in r.lines], problems=problems, **g))
    _put(s, Position, out)
    _put(s, Candidate, [dict(issuer_key=f"{cik}:{a}", scheme="issuer", target=f"{cik}:{b}", target_name=book.entries[b].name, basis=why, confirmed=False, detail={})
                        for a, b, why in rd.related(book)])
    _numeric(s, filings)
    checks = [{**c, **verified[c["accession"]]} if c["code"] == "original" and c["accession"] in verified else c for c in reconcile(s, profile, filings, rows, choices)]
    _put(s, Check, checks)
    return {"filings": len(filings), "positions": sum(1 for p in out if p["current"] and p["schedule"] != "repeat"), "issuers": len(book.entries),
            "source_lines": len(rows), "differences": sum(1 for c in checks if c["status"] == "difference")}


def _general(s: Session, rows: list[rd.Line], filings: dict[str, Filing]) -> tuple[list[rd.Read], rd.IssuerBook, dict[str, generic.Choice]]:
    """Read a lender by the general rules: its own lines are those that add up to the totals it states."""
    facts = {(f.accession, f.concept): f.value for f in s.execute(select(Fact).where(Fact.accession.in_(filings), Fact.dimension == "")).scalars()
             if f.as_of == filings[f.accession].period}
    reads = [r for r in rd.positions(rows, lambda _: "own") if r.as_of == r.period]  # earlier dates repeated in a filing are not read
    of: dict[str, list[rd.Read]] = defaultdict(list)
    for r in reads:
        of[r.accession].append(r)
    choices = {}
    for acc, rs in of.items():
        c = choices[acc] = generic.choose(rs, facts.get((acc, "InvestmentOwnedAtFairValue")), facts.get((acc, "InvestmentOwnedAtCost")))
        for i, r in enumerate(rs):
            if i not in c.keep:
                r.schedule = "repeat"
    own = [r for r in reads if r.schedule == "own"]
    if own and sum(r.value("issuer") is not None for r in own) >= 0.9 * len(own):
        return reads, rd.IssuerBook.build(own), choices
    return reads, generic.book(own), choices


def _latest(s: Session, member: str) -> list[int]:
    """The newest stored version of each data set. An older version stays on record but is no longer read."""
    best: dict[str, Artifact] = {}
    for a in s.execute(select(Artifact).where(Artifact.kind == "bdc_data_set", Artifact.member == member).order_by(Artifact.retrieved_at, Artifact.id)).scalars():
        best[a.name] = a
    return [a.id for a in best.values()]


def _filings(s: Session, cik: str) -> None:
    seen: dict[str, tuple[RawRow, dict]] = {}
    for r in s.execute(select(RawRow).where(RawRow.artifact_id.in_(_latest(s, "sub.tsv")))).scalars():
        if r.cells.get("cik") == cik:
            seen[r.accession] = (r, r.cells)
    by_period: dict[tuple[str, str], str] = {}
    for acc, (r, c) in sorted(seen.items(), key=lambda kv: kv[1][1]["accepted"]):
        local = datetime.fromisoformat(c["accepted"].split(".")[0]).replace(tzinfo=EASTERN)
        accepted, filed, period = local.astimezone(UTC).replace(tzinfo=None), _iso(c["filed"]), _iso(c["period"])
        at, basis = available_at(accepted, filed)
        form = c["form"]
        amends = by_period.get((form.removesuffix("/A"), period)) if form.endswith("/A") else None
        by_period.setdefault((form.removesuffix("/A"), period), acc)
        f = s.get(Filing, acc) or Filing(accession=acc)
        f.cik, f.form, f.period, f.fiscal, f.filed = cik, form, period, f"{c.get('fy', '')} {c.get('fp', '')}".strip(), filed
        f.accepted, f.available, f.available_basis, f.amends = accepted, at, basis, amends
        f.url, f.artifact_id, f.source = c.get("inlineurl", "") or f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/", r.artifact_id, {"instance": c.get("instance", "")}
        s.add(f)
        if s.get(Filer, cik) is None:
            s.add(Filer(cik=cik, name=c["name"], detail={}))


def _numeric(s: Session, filings: dict[str, Filing]) -> None:
    """Facts that only the numeric table of a data set carries, such as the ownership share of the joint venture."""
    ids = _latest(s, "num.tsv")
    if not ids:
        return
    s.execute(delete(Fact).where(Fact.artifact_id.in_(ids)))
    rows = []
    for r in s.execute(select(RawRow).where(RawRow.artifact_id.in_(ids))).scalars():
        c = r.cells
        if c.get("tag") in NUMERIC and r.accession in filings and c.get("value") and c.get("qtrs", "0") == "0":
            rows.append(dict(accession=r.accession, concept=c["tag"], as_of=_iso(c["ddate"]), dimension=c.get("segments", ""), value=float(c["value"]),
                             unit=c["uom"], artifact_id=r.artifact_id, line_no=r.line_no))
    _put(s, Fact, rows)


def _label(v: str) -> str:
    """A label reduced to its letters: the filer writes ``Transaction and payment …`` in one place and ``Transaction payment …`` in another,
    ``Aerospace Sector`` for a subtotal and ``Aerospace`` for its positions."""
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\band\b|\bsector\s*$", " ", re.sub(r"\s*[\[{]member\]", "", v.lower())))


INDUSTRY, TYPE = "Industry Sector Axis", "Investment Type Axis"


def _industry_totals(rows: list[tuple[dict, dict]], venture: str) -> dict[str, dict[str, tuple[str, float]]]:
    """The filing's own subtotals by industry. WhiteHorse states its own as debt plus equity for each industry. The venture's
    carry the venture's name since June 2025; before that they carry the industry alone."""
    out: dict[str, dict[str, tuple[str, float]]] = {"own": {}, "named": {}, "alone": {}}
    for axes, c in rows:
        if INDUSTRY not in axes or "Investment Owned, Fair Value" not in c:
            continue
        rest = {k: v for k, v in axes.items() if k != INDUSTRY}
        group = "alone" if not rest else "named" if rest == {rd.VENTURE_AXIS: venture} else "own" if set(rest) == {TYPE} and rest[TYPE] in ("Debt Securities", "Equity Securities") else None
        if group:
            name = re.sub(r"\s*[\[{]member\]", "", axes[INDUSTRY], flags=re.I)
            k = _label(axes[INDUSTRY])
            out[group][k] = (name, out[group].get(k, ("", 0.0))[1] + float(c["Investment Owned, Fair Value"]))
    return {"own_industry": out["own"], "venture_industry": out["named"] or out["alone"]}


def reconcile(s: Session, profile: Profile, filings: dict[str, Filing], rows: list[rd.Line], choices: dict[str, generic.Choice] | None = None) -> list[dict]:
    """Compare what was read with what was reported. Every result is kept, whatever it says."""
    facts: dict[tuple[str, str], float] = {}
    for f in s.execute(select(Fact).where(Fact.accession.in_(filings), Fact.dimension == "")).scalars():
        if f.as_of == filings[f.accession].period:
            facts[(f.accession, f.concept)] = f.value
    pos: dict[str, list] = defaultdict(list)
    for p in s.execute(select(Position).where(Position.accession.in_(filings), Position.schedule != "repeat")).scalars():
        pos[p.accession].append(p)
    repeats = {a: (n, v) for a, n, v in s.execute(select(Position.accession, func.count(), func.sum(Position.fair_value)).where(
        Position.accession.in_(filings), Position.schedule == "repeat", Position.current).group_by(Position.accession))}
    totals: dict[str, list] = defaultdict(list)
    for axes, ln in rd.total_rows(ln for ln in rows if ln.cells["ddate"] == ln.cells["period"]):
        totals[ln.cells["adsh"]].append((axes, ln.cells))
    out: list[dict] = []
    edgar = "EDGAR company facts, stated in the same filing"
    for acc, f in filings.items():
        def add(code, label, status, extracted=None, reported=None, against="", note="", unit="USD", _a=acc):
            out.append(dict(accession=_a, code=code, label=label, status=status, extracted=extracted, reported=reported, unit=unit, against=against, note=note))

        cur = [p for p in pos[acc] if p.current]
        own, jv = [p for p in cur if p.schedule == "own"], [p for p in cur if p.schedule == "venture"]
        for code, label, group, attr, concept in (("own_fair_value", "Own schedule, fair value", own, "fair_value", "InvestmentOwnedAtFairValue"),
                                                  ("own_cost", "Own schedule, cost", own, "cost", "InvestmentOwnedAtCost")):
            got, said = _sum(group, attr), facts.get((acc, concept))
            missing = [p for p in group if getattr(p, attr) is None and (attr == "fair_value" or p.fair_value)]
            note = ""
            if said is not None and abs(got - said) > 0.5:
                gap = said - got
                exact = [p for p in missing if p.fair_value == gap]
                note = (f"The filing's total is higher by {gap:,.0f}. {len(exact)} position without a tagged {attr.replace('_', ' ')} carries exactly this fair value: "
                        f"{exact[0].identifier}. The gap is left open.") if exact else f"Unexplained difference of {gap:,.0f}, {abs(gap / said) if said else 0:.2%} of the stated total."
            _compare(add, code, label, got, said, edgar, note, choices[acc].tolerance if choices and acc in choices else 0.5)
        if choices and acc in choices:
            c = choices[acc]
            add("reading", "How the lines were read", "noted", len(c.keep), None, "", f"{c.how}. " + ("This reading adds up to the stated total." if c.exact else "No reading tried adds up to the stated total; this one comes closest."
                if (acc, "InvestmentOwnedAtFairValue") in facts else "The filing tags no total to test it with."), unit="count")
            for i, (what, n, value) in enumerate(c.left):
                add(f"left_{i}", "Lines not counted as the lender's own", "noted", n, None, "", f"{n} {'line' if n == 1 else 'lines'}: {what}, {value:,.0f} of fair value. Kept as source records and left out of every total.", unit="count")
        v = [(c.get("Investment Owned, Fair Value"), c.get("Investment Owned, Cost")) for axes, c in totals[acc] if axes == {rd.VENTURE_AXIS: profile.venture_member}] if profile.studied else []
        for i, (code, label, attr) in enumerate((("venture_fair_value", "Joint venture schedule, fair value", "fair_value"), ("venture_cost", "Joint venture schedule, cost", "cost")) if profile.studied else ()):
            said = next((float(x[i]) for x in v if x[i]), None)
            _compare(add, code, label, _sum(jv, attr), said, "The filing's own total for the venture")
        said_by = _industry_totals(totals[acc], profile.venture_member) if profile.studied else {"own_industry": {}, "venture_industry": {}}
        for code, group, title in (("own_industry", own, "Own schedule by industry"), ("venture_industry", jv, "Joint venture by industry")):
            said, got = said_by[code], Counter()
            for p in group:
                if p.industry and p.fair_value is not None:
                    got[_label(p.industry)] += p.fair_value
            if said and got:
                off = [(name, v, got.get(k)) for k, (name, v) in said.items() if abs(v - got.get(k, 0.0)) >= 0.5]
                add(code, title, "agrees" if not off else "difference", len(said) - len(off), len(said), "Subtotals by industry in the filing", unit="count",
                    note="" if not off else f"{len(off)} differ. The filer labels positions and subtotals separately: " + "; ".join(
                        f"{n}: {v:,.0f} as subtotal, " + (f"{g:,.0f} added up" if g else "no position under this label") for n, v, g in off[:4]) + (f"; and {len(off) - 4} more" if len(off) > 4 else "") + ".")
        equity, tagged = facts.get((acc, "StockholdersEquity")), facts.get((acc, "AssetsNet"))
        balance = facts[(acc, "Assets")] - facts[(acc, "Liabilities")] if (acc, "Assets") in facts and (acc, "Liabilities") in facts else None
        _compare(add, "net_assets", "Net assets: total assets less liabilities", balance, equity, "StockholdersEquity in EDGAR company facts")
        if tagged is not None and equity is not None and abs(tagged - equity) > 0.5:
            add("net_assets_tag", "Net assets as tagged a second time", "difference", equity, tagged, "AssetsNet in EDGAR company facts",
                "The filer tagged this figure 1,000 times too small. The balance sheet figure is used." if abs(tagged * 1000 - equity) < 1000 else "The two tags disagree; the balance sheet figure is used.")
        if equity:
            shares = [p for p in own if p.pct_net_assets is not None and p.fair_value is not None]
            ok = sum(abs(p.fair_value / equity - p.pct_net_assets) <= 0.00101 for p in shares)
            if shares:
                add("pct_net_assets", "Share of net assets, position by position", "agrees" if ok == len(shares) else "difference", ok, len(shares), "The percentage stated next to each position",
                    f"{ok} of {len(shares)} stated percentages match fair value over net assets, within rounding.", unit="count")
        if acc in repeats and profile.studied:
            n, value = repeats[acc]
            add("repeats", "Lines that repeat a position", "noted", n, None, "", f"{n} lines restate positions listed elsewhere in the filing, for {value or 0:,.0f} of fair value. They are kept as source records and left out of every total.", unit="count")
        conflicts = [p for p in cur if any("grouped by the printed name" in q for q in p.problems)]
        if conflicts:
            add("issuer_tags", "Issuer tags that contradict the line", "noted", len(conflicts), None, "", "; ".join(f"{p.identifier[:60]}: {next(q for q in p.problems if 'printed name' in q)}" for p in conflicts[:3])
                + (f"; and {len(conflicts) - 3} more" if len(conflicts) > 3 else ""), unit="count")
        blank = [p for p in own if p.fair_value is None]
        if blank:
            add("no_value", "Own positions without a fair value", "noted", len(blank), None, "", "Mostly undrawn commitments and warrants. The filing's total is reached without them; they are shown as not stated, not as zero.", unit="count")
        _comparatives(add, f, [p for p in pos[acc] if not p.current], filings, pos)
        add("original", "Position by position against the original document", "outstanding", None, None, f.url,
            "The SEC gives documents from its archive only to clients that declare a contact. Enter one in Settings and run the check from Sources.")
    return out


def _sum(ps: list, attr: str) -> float:
    return round(sum(getattr(p, attr) for p in ps if getattr(p, attr) is not None), 2)


def _compare(add, code, label, got, said, against, note="", tolerance: float = 0.5) -> None:
    if said is None or got is None:
        add(code, label, "not_reported", got, said, against, "The filing gives no figure to compare with.")
    else:
        add(code, label, "agrees" if abs(got - said) <= max(tolerance, 0.5) else "difference", got, said, against,
            note if abs(got - said) > max(tolerance, 0.5) else "" if abs(got - said) <= 1 else f"Within the rounding of the filing, which states amounts in round thousands: {abs(got - said):,.0f}.")


def _comparatives(add, f: Filing, earlier: list, filings: dict[str, Filing], pos: dict[str, list]) -> None:
    """A quarterly report repeats the last year-end schedule. If it does not match the schedule first filed, something was revised."""
    by_date: dict[str, list] = defaultdict(list)
    for p in earlier:
        by_date[p.as_of].append(p)
    for d, ps in sorted(by_date.items()):
        first = [x for x in filings.values() if x.period == d and x.available < f.available]
        if not first or len(ps) < 20:
            continue
        src = max(first, key=lambda x: x.available)
        then = [p for p in pos[src.accession] if p.current]
        for sched, title in (("own", "own schedule"), ("venture", "joint venture schedule")):
            a, b = _sum([p for p in ps if p.schedule == sched], "fair_value"), _sum([p for p in then if p.schedule == sched], "fair_value")
            if a and b:
                add(f"comparative_{sched}", f"{d} restated here, {title}", "agrees" if abs(a - b) <= 0.5 else "difference", a, b, f"As first filed in {src.accession}",
                    "" if abs(a - b) <= 0.5 else "The later filing gives a different total for the same date. Both versions are kept.")


def stale_after(period: str) -> str:
    """The date by which the next quarterly report is normally due: 45 days after the next quarter ends (90 for a year end)."""
    y, m, _ = map(int, period.split("-"))
    m2, y2 = (m + 3, y) if m < 12 else (3, y + 1)
    nxt = (datetime(y2 + (m2 == 12), m2 % 12 + 1, 1) - timedelta(days=1)).date()
    return (nxt + timedelta(days=90 if m2 == 12 else 45)).isoformat()
