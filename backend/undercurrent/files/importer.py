"""Bringing a person's own file into the workspace: look at it, agree on what the columns mean, then store it.

Nothing is guessed silently. ``look`` proposes a reading and marks what the file does not settle; ``commit`` applies the
reading the person confirmed and returns a report: what was taken, what was left out and why, line by line. The file itself is
kept unchanged under its checksum, so every stored figure can be traced back to a line of it.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
import sqlite3
import threading
import time
from collections import OrderedDict
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median
from urllib.parse import urljoin, urlsplit

import httpx
from sqlalchemy import insert, select

from .. import workspace as ws
from ..config import Settings
from ..credit import generic, ingest, service
from ..credit import reading as rd
from ..credit.store import Artifact, Check, Fact, Filer, Filing, Issuer, Position, RawRow
from . import shape as sh
from .read import Sheet, Unreadable, read

_cache: OrderedDict[str, list[Sheet]] = OrderedDict()
_lock = threading.Lock()
CURRENCY = re.compile(r"^[A-Z]{3}$")
# What a file may say about its currency outside the columns. Only the form is filled in; the person confirms it.
_MONEY = (("€|(?i:\\beuros?\\b)", "EUR"), ("£", "GBP"), (r"\bC(?:A|DN)?\$|(?i:\bcanadian dollars?\b)", "CAD"), (r"\bAU?\$|(?i:\baustralian dollars?\b)", "AUD"), (r"\bHK\$", "HKD"), (r"\bNZ\$", "NZD"), (r"\bS(?:G)?\$", "SGD"), (r"\$|(?i:\bdollars?\b)", "USD"))
_CODES = ("EUR", "GBP", "USD", "CHF", "CAD", "AUD", "NZD", "JPY", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF", "RON", "SGD", "HKD", "CNY", "INR", "BRL", "MXN", "ZAR", "KRW", "TRY", "ILS")
SYMBOL = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "EURO": "EUR", "EUROS": "EUR", "DOLLAR": "USD", "DOLLARS": "USD", "¥": "JPY"}


# ---------------------------------------------------------------------------------------------- the file itself
def _folder(settings: Settings) -> Path:
    f = settings.data_dir / "files"
    f.mkdir(parents=True, exist_ok=True)
    return f


def _where(settings: Settings, sha: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise Unreadable("This file is not known here. Choose it again.")
    found = next(iter(_folder(settings).glob(sha + ".*")), None)
    if found is None:
        raise Unreadable("This file is no longer here. Choose it again.")
    return found


def keep(settings: Settings, name: str, data: bytes, url: str = "") -> dict:
    """Read a file once, store it under its checksum and describe the tables in it."""
    if len(data) > settings.max_upload_mb * 1_000_000:
        raise Unreadable(f"The file is larger than {settings.max_upload_mb} MB, the limit of this installation (UC_MAX_UPLOAD_MB).")
    name = re.sub(r"[\x00-\x1f]", "", Path(name.replace("\\", "/")).name)[:120] or "file"
    sheets = read(name, data)
    sha = hashlib.sha256(data).hexdigest()
    ext = re.sub(r"[^a-z0-9]", "", name.rsplit(".", 1)[-1].lower())[:8] if "." in name else "bin"
    if not any(_folder(settings).glob(sha + ".*")):
        (_folder(settings) / f"{sha}.{ext or 'bin'}").write_bytes(data)
    with _lock:
        _cache[sha] = sheets
        while len(_cache) > 3:
            _cache.popitem(last=False)
    out = [dict(index=i, name=s.name, rows=len(s.rows), columns=max(map(len, s.rows)), format=s.detail.get("format", "")) for i, s in enumerate(sheets)]
    best = max(range(len(sheets)), key=lambda i: _promise(sheets[i]))
    return dict(file=sha, name=name, size=len(data), url=url, sheets=out, best=best)


def _promise(s: Sheet) -> float:
    """How much a sheet looks like the one a person means: many lines, named columns, amounts."""
    x = sh.shape(Sheet(s.name, s.rows[:400], s.kind, s.detail))
    roles = sh.suggest(x.columns)
    return min(len(s.rows), 5000) / 5000 + sum(c.type != "text" for c in x.columns[:20]) / 10 + (1.5 if "company" in roles and "value" in roles else 0) + (0.5 if x.header is not None else 0)


def sheet_of(settings: Settings, sha: str, index: int) -> Sheet:
    with _lock:
        sheets = _cache.get(sha)
    if sheets is None:
        f = _where(settings, sha)
        sheets = read(f.name, f.read_bytes())
        with _lock:
            _cache[sha] = sheets
    if not 0 <= index < len(sheets):
        raise Unreadable("There is no such table in this file.")
    return sheets[index]


def forget() -> None:
    with _lock:
        _cache.clear()


def fetch(settings: Settings, url: str, transport: httpx.BaseTransport | None = None) -> tuple[str, bytes]:
    """The file behind a public web address."""
    if not settings.online:
        raise Unreadable("This installation is set to stay offline (UC_ONLINE=false).")
    limit = settings.max_upload_mb * 1_000_000
    with httpx.Client(timeout=30, verify=service._tls(), headers={"User-Agent": "undercurrent"}, transport=transport) as c:
        for _ in range(6):
            _public(url, check=transport is None)
            try:
                with c.stream("GET", url) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers.get("location", ""))
                        continue
                    if r.status_code != 200:
                        raise Unreadable(f"The address answered with status {r.status_code}." + (" It wants a sign-in or only answers browsers. Open it in yours, then save the file or copy the table and bring it here." if r.status_code in (401, 403, 406, 429) else ""))
                    data = bytearray()
                    for chunk in r.iter_bytes():
                        data += chunk
                        if len(data) > limit:
                            raise Unreadable(f"The file is larger than {settings.max_upload_mb} MB.")
                    m = re.search(r'filename="?([^";]+)', r.headers.get("content-disposition", ""))
                    return m[1] if m else Path(urlsplit(url).path).name or urlsplit(url).hostname or "file", bytes(data)
            except httpx.HTTPError as e:
                raise Unreadable("The address gave no answer that could be read. If it opens in your browser, save the file or copy the table there and bring it here.") from e
    raise Unreadable("The address keeps redirecting.")


def _public(url: str, check: bool = True) -> None:
    """Only addresses on the public web: a link must not make this computer read its own network."""
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username:
        raise Unreadable("Give a full web address that starts with https://")
    if not check:
        return
    try:
        found = {x[4][0] for x in socket.getaddrinfo(p.hostname, p.port or 443, type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError) as e:
        raise Unreadable("There is no such address, or this computer is offline.") from e
    if any(not ipaddress.ip_address(a.split("%")[0]).is_global for a in found):
        raise Unreadable("This address is inside a private network and is not read.")


# ---------------------------------------------------------------------------------------------- looking
def _options(o: dict) -> dict:
    return dict(header=o.get("header", "auto"), types={int(k): v for k, v in (o.get("types") or {}).items()}, day_first=o.get("day_first"), comma_decimal=o.get("comma_decimal"))


def _date_near(x: sh.Shaped, name: str) -> str | None:
    """A balance date printed above the table or in the file's name. Offered, never applied without the person seeing it."""
    for t in [*x.above, re.sub(r"[_]", " ", name)]:
        for rx in (r"\d{4}-\d\d-\d\d", r"(?<!\d)(?:19|20)\d{6}(?!\d)", r"\b[A-Za-z]{3,9}\.? \d{1,2},? \d{4}\b", r"\b\d{1,2}[ -][A-Za-z]{3,9}[ -]\d{4}\b", r"\b\d{1,2}[/.]\d{1,2}[/.]\d{4}\b"):
            for m in re.findall(rx, t):
                if (d := sh.a_date(m, sh.date_style([m]))) and "1950" < d[:4] <= str(date.today().year):
                    return d
    return None


def look(settings: Settings, sha: str, index: int, options: dict | None = None) -> dict:
    """A proposed reading of one table, with everything a person needs to agree or correct it."""
    s, o = sheet_of(settings, sha, index), options or {}
    x = sh.shape(s, **_options(o))
    if not x.columns or not x.lines:
        raise Unreadable("Below the chosen header line there is nothing to read.")
    roles = sh.suggest(x.columns)
    by = {c.index: c for c in x.columns}
    dest = sh.destination(x, roles)
    first = [dict(line=x.lines[i], cells=[sh.text_of(r[c.index]) if c.index < len(r) else "" for c in x.columns]) for i, r in enumerate(x.rows[:12])]
    dates = [c for c in x.columns if c.type == "date" and c.filled]
    cur = by[roles["currency"]].values if "currency" in roles else []
    said = {SYMBOL.get(str(v).upper(), str(v).upper()) for v in cur if v}
    around = " ".join([*x.above, *[c.name for c in x.columns]])
    symbol = next((code for words, code in _MONEY if re.search(words, around)), None) or next((c for c in _CODES if re.search(rf"\b[TKM]?{c}\b", around)), None)
    ask = []
    for c in x.columns:
        if not c.sure and c.type == "date":
            ask.append(dict(column=c.name, what="date", text=f"\"{c.name}\" could be day/month or month/day. Nothing in the column settles it."))
        elif not c.sure and c.type == "number":
            ask.append(dict(column=c.name, what="decimal", text=f"In \"{c.name}\" the mark between digits could separate decimals or thousands."))
    return dict(sheet=index, name=s.name, detail=s.detail, header=x.header, header_line=s.number(x.header) if x.header is not None else None,
                top=[dict(row=i, line=s.number(i), cells=[sh.text_of(c)[:60] for c in r[:12]]) for i, r in enumerate(s.rows[:15])],
                columns=[c.view() for c in x.columns], rows=len(x.lines), first=first, above=x.above[:6], beside=[*x.beside, *[t for _, t in x.below]][:6], roles=roles, destination=dest, scale=sh.suggest_scale(x, roles.get("value")),
                currency=(next(iter(said)) if len(said) == 1 else None) or symbol or "", currencies=sorted(said)[:20], as_of=_date_near(x, _name_of(settings, sha)),
                date_column=max(dates, key=lambda c: (len(set(c.moments or c.values)), -c.index)).index if dates else None, ask=ask,
                choices={k: dict(label=v[0], type=v[1], required=v[2]) for k, v in sh.ROLES.items()})


def _name_of(settings: Settings, sha: str) -> str:
    return ws.open_workspace(settings).get(f"file:{sha[:16]}")


def remember(settings: Settings, sha: str, name: str) -> None:
    ws.open_workspace(settings).set(f"file:{sha[:16]}", name)


# ---------------------------------------------------------------------------------------------- a portfolio
def _rates(vals: list[float | None], percent: bool, spread: bool) -> tuple[float, str]:
    """The factor that turns a column of rates into plain ratios, and how that was decided."""
    v = [abs(x) for x in vals if x]
    if not v or percent:
        return 1.0, ""
    m = median(v)
    if spread and m >= 25:
        return 1e-4, "read as basis points"
    if m >= (0.35 if not spread else 0.25):
        return 0.01, "read as percent"
    return 1.0, "read as fractions of one"


_SUM = r"(?:(?:grand|sub|sous|sotto|zwischen|gesamt|end|eind)[ -]?)?(?:totals?|totaux|totale|totali|totaal|totalen|summe|summen|summa|suma|soma|somma|somme|sum)|gesamt|insgesamt|gesamtbetrag"
_SUMS = re.compile(rf"^(?:{_SUM})(?:[ :]+(?:{_SUM}|general|generale|geral|all|of|the|der|des|de|du|di|del|in|portfolios?|portefeuille|portafoglio|cartera|carteira|investments?|positions?|holdings|loans?|kredite|prets|debt|equity|assets|value|amount|wert|usd|eur|gbp|chf|[$€£]|\d+))*[ :]*$")
_SUM_OF = re.compile(rf"^(?:{_SUM})\b|\b(?:{_SUM})[ :]*$")


class _Totals:
    """Tells the lines that add up other lines from the companies: by their word where it leaves no doubt, otherwise by arithmetic."""

    def __init__(self, x: sh.Shaped, roles: dict):
        self.value = roles["value"].values
        self.cost = roles["cost"].values if "cost" in roles else None
        self.terms = [roles[k].values for k in ("instrument", "maturity", "identifier", "acquired") if k in roles]
        self.groups = {sh.plain(str(v)) for k in ("industry", "region", "instrument") if k in roles for v in roles[k].values if v}
        shown = [f"{v:.6f}".rstrip("0").split(".")[1] for v in self.value if v is not None]
        self.unit = 10.0 ** -max(map(len, shown), default=0)  # the last digit the amounts are printed with
        self.since: list[int] = []  # lines after the last total
        self.all: list[int] = []
        self.taken_as_company: list[tuple[int, str]] = []

    def _adds_up(self, i: int, rows: list[int], least: int) -> bool:
        if len(rows) < least or self.value[i] is None:
            return False
        for vals in (self.value, self.cost):
            if vals is not None and vals[i] is not None and abs(sum(vals[k] or 0.0 for k in rows) - vals[i]) > self.unit * (0.51 + 0.5 * len(rows) ** 0.5) + 1e-9 * abs(vals[i]):
                return False
        return True

    def is_total(self, i: int, line: int, name: str | None) -> bool:
        if name and generic.LEGAL.search(name):
            return False
        words = sh.plain(name or "")
        if _SUMS.match(words):
            return True
        if any(t[i] for t in self.terms):
            return False  # a total has no instrument and no maturity
        if name and (m := _SUM_OF.search(words)):  # "Total Software" or "Total Wine": the lines above it decide
            rest = (words[:m.start()] + words[m.end():]).strip(" :-")
            if self.value[i] is None or rest in self.groups or self._adds_up(i, self.since, 1) or self._adds_up(i, self.all, 1):
                return True
            self.taken_as_company.append((line, name))
            return False
        # a total under a word this program does not know, or under none
        return (self.value[i] or 0) >= 1000 * self.unit and self._adds_up(i, self.all, 3)

    def take(self, i: int) -> None:
        self.since.append(i)
        self.all.append(i)


def commit_portfolio(settings: Settings, sha: str, index: int, o: dict) -> dict:
    """Store the positions of a table as a portfolio of its own, or as another date of one that exists."""
    s = sheet_of(settings, sha, index)
    x = sh.shape(s, **_options(o))
    by = {c.index: c for c in x.columns}
    roles = {k: by[int(v)] for k, v in (o.get("roles") or {}).items() if v is not None and k in sh.ROLES and int(v) in by}
    for need in ("company", "value"):
        if need not in roles:
            raise Unreadable(f"Choose the column that holds the {sh.ROLES[need][0].lower()}.")
    for role, c in roles.items():
        if sh.ROLES[role][1] != "text" and c.type != sh.ROLES[role][1]:
            raise Unreadable(f"\"{c.name}\" does not hold {'dates' if sh.ROLES[role][1] == 'date' else 'numbers'}, so it cannot be the {sh.ROLES[role][0].lower()}.")
    n = len(x.lines)
    base = str(o.get("currency") or "").upper()
    if not CURRENCY.match(base):
        raise Unreadable("Give the currency of the amounts as three letters, such as USD.")
    fixed = o.get("as_of") or None
    if "as_of" not in roles:
        fixed = sh.a_date(fixed, sh.Dates()) if fixed else None
        if not fixed:
            raise Unreadable("Give the date of this balance. A portfolio without a date cannot be compared or followed.")
    if fixed and fixed > date.today().isoformat() or any(v and v > date.today().isoformat() for v in (roles["as_of"].values if "as_of" in roles else [])):
        raise Unreadable("A balance date lies in the future.")
    scale = float(o.get("scale") or 1)

    def col(role):
        return roles[role].values if role in roles else [None] * n

    notes, factor = [], {}
    for role in ("rate", "spread", "floor", "pik_rate"):
        if role in roles:
            factor[role], how = _rates(roles[role].values, roles[role].percent, role == "spread")
            if how:
                notes.append(f"{sh.ROLES[role][0]}: {how}.")
    company, value, cost, principal, shares, instrument = (col(k) for k in ("company", "value", "cost", "principal", "shares", "instrument"))
    left: dict[str, list[int]] = {}
    totals: list[tuple[int, str, float, float | None]] = []
    above, filled, taken, sums = None, [], [], _Totals(x, roles)
    for i in range(n):
        name = company[i]
        if sums.is_total(i, x.lines[i], name):
            if value[i] is not None:
                totals.append((x.lines[i], name or "", value[i], cost[i]))
            left.setdefault("totals and subtotals", []).append(x.lines[i])
            sums.since = []
            continue
        if all(v is None for v in (value[i], cost[i], principal[i], shares[i])):
            left.setdefault("lines without any amount, such as headings", []).append(x.lines[i])
            above = name or above
            continue
        if not name:
            if above and (instrument[i] or col("maturity")[i] or col("identifier")[i]):
                name = above
                filled.append(x.lines[i])
            else:
                left.setdefault("lines with an amount but no company", []).append(x.lines[i])
                continue
        above = name
        when = col("as_of")[i] if "as_of" in roles else fixed
        if not when:
            left.setdefault("lines without a balance date", []).append(x.lines[i])
            continue
        taken.append((i, name, when))
        sums.take(i)
    if sums.taken_as_company:
        notes.append("Taken as companies although the name reads like a total, because the amount is not the sum of the lines above: " + ", ".join(f"\"{t[:60]}\" on line {k}" for k, t in sums.taken_as_company[:5]) + ".")
    if x.below:
        left["notes printed under the table"] = [k for k, _ in x.below]
    if not taken:
        raise Unreadable("No line has both a company and an amount under the chosen columns. Check the header line and the two columns.")
    taken, fx_notes = _convert(settings, x, taken, roles, base, left)
    if not taken:
        raise Unreadable("Every line is in a currency that could not be converted.")

    w = ws.open_workspace(settings)
    into = o.get("into") or None
    title = str(o.get("name") or "").strip()[:200] or s.name
    with service._opening:
        if into:
            store = service.open_store(into, settings)
            with store.session() as db:
                f = db.execute(select(Filer)).scalars().one()
                if (f.detail or {}).get("doc") != "file":
                    raise Unreadable("A file can only be added to a portfolio that was imported from files. Filings and files are kept apart.")
                if f.detail.get("currency", "USD") != base:
                    raise Unreadable(f"This portfolio is kept in {f.detail.get('currency')}. Choose that currency, or start a new portfolio.")
            pid = into
        else:
            taken_ids = {p.id for p in ws.portfolios(w)}
            stem = "f-" + ws.slug(title)
            pid = next(c for k in range(1, 1000) if (c := stem if k == 1 else f"{stem}-{k}") not in taken_ids and not service._path(settings, c).exists())
            store = service._store(service._path(settings, pid))
        try:
            with store.lock, store.session() as db:
                report = _write(db, pid, title, s, x, sha, _name_of(settings, sha) or f"{sha[:8]}", o, base, scale, factor, roles, by, taken, totals, fixed)
            entry = service.register(settings, pid, "file")
        except BaseException:
            if not into:
                service._discard(service._path(settings, pid))
            raise
    if into:
        w.log("updated", f"{entry['name']}: added {', '.join(report['dates'])} from {_name_of(settings, sha)}")
    if filled:
        notes.append(f"{len(filled)} lines without a company name were given the name above them (lines {_some(filled)}).")
    notes += fx_notes
    bad = [dict(column=c.name, count=len(c.bad), examples=[dict(line=a, text=b[:60]) for a, b in c.bad[:3]]) for c in roles.values() if c.bad]
    return dict(kind="portfolio", portfolio=entry, taken=len(taken), lines=n, left=[dict(what=k, count=len(v), lines=_some(v)) for k, v in left.items()], notes=notes, unread=bad, **report)


def _some(v: list[int]) -> str:
    return ", ".join(map(str, v[:8])) + (f" and {len(v) - 8} more" if len(v) > 8 else "")


def _convert(settings: Settings, x: sh.Shaped, taken: list, roles: dict, base: str, left: dict) -> tuple[list, list[str]]:
    """Bring every line to the portfolio's currency with the European Central Bank's rate of its date."""
    if "currency" not in roles:
        return [(i, a, d, 1.0) for i, a, d in taken], []
    from ..markets import fx
    out, notes, used = [], [], {}
    for i, a, d in taken:
        c = roles["currency"].values[i]
        c = SYMBOL.get(str(c).upper(), str(c).upper()) if c else base
        if c == base:
            out.append((i, a, d, 1.0))
            continue
        if (c, d) not in used:
            used[(c, d)] = fx.rate(settings, c, base, d)
        r = used[(c, d)]
        if r is None:
            left.setdefault(f"lines in {c[:12]}, for which there is no exchange rate", []).append(x.lines[i])
        else:
            out.append((i, a, d, r[0]))
    for (c, _), r in used.items():
        if r:
            notes.append(f"{c} converted to {base} at {r[0]:.6g}, the European Central Bank's reference rate of {r[1]}.")
    return out, notes


def _write(db, pid: str, title: str, s: Sheet, x: sh.Shaped, sha: str, file_name: str, o: dict, base: str, scale: float, factor: dict, roles: dict, by: dict, taken: list, totals: list, fixed: str | None) -> dict:
    now, member = service.now(), s.name[:80]
    a, fresh = ingest.artifact(db, provider="Imported by you", kind="file", name=file_name, member=member, checksum=sha, url=o.get("url") or "", size=0, lines_total=len(x.lines), lines_kept=len(x.lines), retrieved_at=now, origin="file",
                               note=f"{s.detail.get('format', 'file')}, header on line {s.number(x.header)}" if x.header is not None else s.detail.get("format", "file"))
    names = [c.name for c in x.columns]
    filer = db.get(Filer, pid)
    if filer is None:
        filer = Filer(cik=pid, name=title, detail={})
        db.add(filer)
    filer.detail = {**(filer.detail or {}), "doc": "file", "currency": base, "mapping": {k: c.name for k, c in roles.items()}, "options": {k: o.get(k) for k in ("header", "day_first", "comma_decimal", "scale", "types")}}
    dates = sorted({d for _, _, d, _ in taken})
    if fresh:
        rows, when = [], {i: d for i, _, d, _ in taken}
        for i, r in enumerate(x.rows):
            cells = {n: t for n, c in zip(names, x.columns, strict=True) if c.index < len(r) and (t := sh.text_of(r[c.index]))}
            text = "\x1f".join(f"{k}={v}" for k, v in cells.items())
            rows.append(dict(artifact_id=a.id, accession=when.get(i, ""), line_no=x.lines[i], sha256=hashlib.sha256(text.encode()).hexdigest(), cells=cells))
        for k in range(0, len(rows), 5000):
            db.connection().execute(insert(RawRow.__table__), rows[k:k + 5000])
        db.flush()
    raw = {n: i for n, i in db.execute(select(RawRow.line_no, RawRow.id).where(RawRow.artifact_id == a.id))}  # noqa: C416 - a result is not a mapping
    keys = {i.key: i for i in db.execute(select(Issuer)).scalars()}
    accs = {}
    for d in dates:
        v = len(list(db.execute(select(Filing).where(Filing.period == d)).scalars()))
        first = datetime.fromisoformat(d) + timedelta(hours=23)
        acc = accs[d] = f"{d.replace('-', '')}-{sha[:8]}-{v + 1}"
        db.add(Filing(accession=acc, cik=pid, form="File" if not v else "File, new version", period=d, fiscal="", filed=now.date().isoformat(), accepted=now, available=now if v else min(first, now),
                      available_basis="The date of the balance; a file does not say when it became known" if not v else "When this version was imported", amends=None, url="", artifact_id=a.id, source={"file": file_name, "sheet": s.name}))
    db.flush()

    def val(role: str, i: int, k: float = 1.0):
        v = roles[role].values[i] if role in roles else None
        return v * k if v is not None and k != 1.0 else v
    out, seen = [], {}
    for i, name, d, fx in taken:
        k = scale * fx
        shown = re.sub(r"\s+", " ", name).strip()[:240]
        key = f"{pid}:name:{(rd.bare(shown) or shown.lower())[:150]}"
        if key not in keys:
            keys[key] = Issuer(key=key, cik=pid, member=key.split(":", 1)[1], name=shown, name_source=f"Column \"{roles['company'].name}\", line {x.lines[i]}")
            db.add(keys[key])
        inst = val("instrument", i)
        spread, rate = val("spread", i, factor.get("spread", 1)), val("rate", i, factor.get("rate", 1))
        terms = bool(spread or rate or val("maturity", i))
        kind = generic.kind_in(f"{shown} {inst or ''}" if inst else shown, shown if inst else "", terms)
        if kind == "other" and terms:
            kind = "first_lien" if inst and re.search(r"first|1st|senior|unitranche|term|revolv|delayed|ddtl|\btl\b", inst, re.I) else "junior" if inst and re.search(r"note|bond|mezz|sub", inst, re.I) else "other"
        if kind == "other" and not terms and roles.get("shares") and val("shares", i):
            kind = "equity"
        parts = [shown, inst, val("identifier", i), f"due {val('maturity', i)}" if val("maturity", i) else None]
        ident = ", ".join(str(p) for p in parts if p)
        seen[(d, ident)] = c = seen.get((d, ident), 0) + 1
        out.append(dict(accession=accs[d], cik=pid, as_of=d, current=True, identifier=ident if c == 1 else f"{ident} ({c})", schedule="own", issuer_key=key, instrument=(inst or None) and str(inst)[:120], kind=kind,
                        industry=(val("industry", i) or None) and str(val("industry", i))[:160], region=(val("region", i) or None) and str(val("region", i))[:80], affiliation=None,
                        fair_value=val("value", i, k), cost=val("cost", i, k), principal=val("principal", i, k), shares=val("shares", i), pct_net_assets=None, rate=rate, spread=spread, floor=val("floor", i, factor.get("floor", 1)),
                        cash_rate=None, pik_rate=val("pik_rate", i, factor.get("pik_rate", 1)), base_rate=(val("base_rate", i) or None) and str(val("base_rate", i))[:160], maturity=val("maturity", i), acquired=val("acquired", i),
                        raw_ids=[raw[x.lines[i]]] if x.lines[i] in raw else [], problems=[] if fx == 1.0 else [f"converted to {base} at {fx:.6g}"]))
    db.flush()
    ingest._put(db, Position, out)
    checks = []
    for d in dates:
        own = [p for p in out if p["as_of"] == d]
        got = {m: round(sum(p[m] for p in own if p[m] is not None), 2) for m in ("fair_value", "cost")}
        stated = _stated(o, totals, got, scale, len(dates) == 1 and all(t[3] == 1.0 for t in taken), "cost" in roles)
        for m, label in (("fair_value", "Value"), ("cost", "Cost")):
            said, against = stated[m]
            if said is not None:
                db.add(Fact(accession=accs[d], concept="InvestmentOwnedAtFairValue" if m == "fair_value" else "InvestmentOwnedAtCost", as_of=d, dimension="", value=said, unit=base, artifact_id=a.id, line_no=None))
            ok = said is not None and abs(got[m] - said) <= max(0.5, 0.0005 * scale * len(own) ** 0.5)
            checks.append(dict(accession=accs[d], code=f"own_{m}", label=f"{label}: sum of the lines", status="not_reported" if said is None else "agrees" if ok else "difference", extracted=got[m], reported=said, against=against,
                               unit="USD", note="The file gives no total to compare with. Enter one when importing to have it checked." if said is None else "" if ok else f"The lines add up to {got[m]:,.2f}, the total says {said:,.2f}: {got[m] - said:+,.2f}."))
        if o.get("net_assets") and len(dates) == 1:
            db.add(Fact(accession=accs[d], concept="StockholdersEquity", as_of=d, dimension="", value=float(o["net_assets"]) * scale, unit=base, artifact_id=a.id, line_no=None))
        blank = sum(p["fair_value"] is None for p in own)
        if blank:
            checks.append(dict(accession=accs[d], code="no_value", label="Positions without a value", status="noted", extracted=blank, reported=None, against="", unit="count", note="Shown as not stated, not as zero."))
    ingest._put(db, Check, checks)
    first = [c for c in checks if c["accession"] == accs[dates[-1]] and c["code"] in ("own_fair_value", "own_cost")]
    return dict(dates=dates, companies=len({p["issuer_key"] for p in out}), value=round(sum(p["fair_value"] or 0 for p in out if p["as_of"] == dates[-1]), 2), currency=base,
                checks=[dict(label=c["label"], status=c["status"], extracted=c["extracted"], reported=c["reported"], against=c["against"], note=c["note"]) for c in first])


def _stated(o: dict, totals: list, got: dict, scale: float, comparable: bool, has_cost: bool) -> dict:
    """The total to check against: the one a person entered, or the file's own last total line."""
    out = {"fair_value": (None, ""), "cost": (None, "")}
    if comparable and totals:
        line, name, v, c = max(totals, key=lambda t: (abs(t[2]), t[0]))
        where = f"\"{name[:60]}\" on line {line} of the file" if name else f"the sum on line {line} of the file"
        out["fair_value"] = (v * scale, where)
        if has_cost and c is not None:
            out["cost"] = (c * scale, where)
    if o.get("stated_total"):
        out["fair_value"] = (float(o["stated_total"]) * scale, "Entered when the file was imported")
    return out


# ---------------------------------------------------------------------------------------------- any other table
def commit_table(settings: Settings, sha: str, index: int, o: dict, replace: str | None = None) -> dict:
    """Store a table with typed columns, ready to be sorted, filtered, summed and drawn."""
    s = sheet_of(settings, sha, index)
    x = sh.shape(s, **_options(o))
    if not x.columns:
        raise Unreadable("There is nothing to store in this table.")
    w = ws.open_workspace(settings)
    title = str(o.get("name") or "").strip()[:200] or s.name
    with w.lock:
        if replace:
            tid = replace
        else:
            with w.session() as db:
                have = {t for (t,) in db.execute(select(ws.Table.id))}
            stem = ws.slug(title)
            tid = next(c for k in range(1, 1000) if (c := stem if k == 1 else f"{stem}-{k}") not in have)
        path = settings.data_dir / "tables" / f"{tid}.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.unlink(missing_ok=True)
        c = sqlite3.connect(tmp)
        try:
            kinds = ["REAL" if k.type == "number" else "TEXT" for k in x.columns]
            c.execute("CREATE TABLE rows (line INTEGER, " + ", ".join(f"c{i} {k}" for i, k in enumerate(kinds)) + ")")
            c.executemany(f"INSERT INTO rows VALUES ({','.join('?' * (len(kinds) + 1))})", zip(x.lines, *[k.moments or k.values for k in x.columns], strict=True))
            c.commit()
        finally:
            c.close()
        tmp.replace(path)
        cols = [dict(id=f"c{i}", **{k: v for k, v in col.view().items() if k != "index"}) for i, col in enumerate(x.columns)]
        dates = [i for i, col in enumerate(x.columns) if col.type == "date" and col.filled]
        kind = "series" if o.get("destination") == "series" and dates and any(k.type == "number" for k in x.columns) else "table"
        source = dict(file=sha, name=_name_of(settings, sha), url=o.get("url") or "", sheet=s.name, index=index, detail=s.detail, header=s.number(x.header) if x.header is not None else None, options={k: o.get(k) for k in ("header", "day_first", "comma_decimal", "types", "destination")},
                      read=ws.now().isoformat() + "Z")
        with w.session() as db:
            t = db.get(ws.Table, tid) or ws.Table(id=tid, created=ws.now(), name=title, kind=kind, source={}, columns=[], rows=0)
            t.name, t.kind, t.source, t.columns, t.rows = t.name if replace else title, kind, source, cols, len(x.lines)
            db.add(t)
            out = view(t)
    w.log("updated" if replace else "added", f"Table {out['name']}: {len(x.lines)} lines from {_name_of(settings, sha) or s.name}")
    return dict(kind="table", table=out, taken=len(x.lines), lines=len(x.lines) + len(x.below), left=[dict(what="notes printed under the table", count=len(x.below), lines=_some([k for k, _ in x.below]))] if x.below else [], notes=[], unread=[dict(column=c.name, count=len(c.bad), examples=[dict(line=a, text=b[:60]) for a, b in c.bad[:3]]) for c in x.columns if c.bad])


def view(t: ws.Table) -> dict:
    return dict(id=t.id, name=t.name, kind=t.kind, rows=t.rows, columns=t.columns, source=t.source, created=t.created.isoformat() + "Z")


def tables(settings: Settings) -> list[dict]:
    with ws.open_workspace(settings).session() as db:
        return [{**view(t), "columns": len(t.columns)} for t in db.execute(select(ws.Table).order_by(ws.Table.created.desc(), ws.Table.id)).scalars()]


def table(settings: Settings, tid: str) -> dict:
    with ws.open_workspace(settings).session() as db:
        t = db.get(ws.Table, tid)
        if t is None:
            raise service.Unknown("No such table")
        return view(t)


def again(settings: Settings, tid: str) -> dict:
    """Read a table's web address again with the same reading of its columns."""
    t = table(settings, tid)
    src = t["source"]
    if not src.get("url"):
        raise Unreadable("This table came from a file on a computer, not from an address. Import the newer file instead.")
    name, data = fetch(settings, src["url"])
    got = keep(settings, name, data, src["url"])
    remember(settings, got["file"], got["name"])
    if got["file"] == src["file"]:
        return dict(message="The address still gives the same file", changed=False, table=t)
    index = next((s["index"] for s in got["sheets"] if s["name"] == src["sheet"]), min(src["index"], len(got["sheets"]) - 1))
    out = commit_table(settings, got["file"], index, {**src["options"], "url": src["url"], "name": t["name"]}, replace=tid)
    return dict(message=f"{out['taken']} lines read; there were {t['rows']}", changed=True, table=out["table"])


def drop_table(settings: Settings, tid: str) -> None:
    w = ws.open_workspace(settings)
    with w.lock:
        with w.session() as db:
            t = db.get(ws.Table, tid)
            if t is None:
                raise service.Unknown("No such table")
            name, sha = t.name, t.source.get("file", "")
            db.delete(t)
        (settings.data_dir / "tables" / f"{tid}.db").unlink(missing_ok=True)
        _release(settings, {sha})
    w.log("removed", f"Removed the table {name}")


def drop_portfolio(settings: Settings, pid: str) -> None:
    """Remove a portfolio and, if it was imported, the stored copies of its files that nothing else uses."""
    p = next((x for x in ws.portfolios(ws.open_workspace(settings)) if x.id == pid), None)
    files = _files_of(settings, pid) if p and p.kind == "file" else set()
    service.remove(settings, pid)
    _release(settings, files)


def _files_of(settings: Settings, pid: str) -> set[str]:
    with service.open_store(pid, settings).session() as db:
        return set(db.execute(select(Artifact.checksum)).scalars())


def _release(settings: Settings, files: set[str]) -> None:
    """Delete stored copies that no table and no portfolio was read from."""
    w = ws.open_workspace(settings)
    with w.session() as db:
        used = {x.source.get("file") for x in db.execute(select(ws.Table)).scalars()}
    for p in ws.portfolios(w):
        if p.kind == "file":
            used |= _files_of(settings, p.id)
    for sha in files - used - {""}:
        for f in _folder(settings).glob(sha + ".*"):
            f.unlink(missing_ok=True)
        w.set(f"file:{sha[:16]}", "")


def sweep(settings: Settings, hours: float = 1) -> None:
    """Files that were looked at and never imported do not stay. Run when the application starts."""
    old = time.time() - hours * 3600
    _release(settings, {f.stem for f in _folder(settings).iterdir() if re.fullmatch(r"[0-9a-f]{64}", f.stem) and f.stat().st_mtime < old})


OPS = {"eq": "=", "ne": "<>", "gt": ">", "ge": ">=", "lt": "<", "le": "<="}
SUMS = {"sum": "SUM", "avg": "AVG", "min": "MIN", "max": "MAX", "count": "COUNT"}
STEPS = {"day": "substr({0},1,10)", "month": "substr({0},1,7)", "year": "substr({0},1,4)"}


def _where_sql(t: dict, filters: list[dict]) -> tuple[str, list]:
    """Conditions as parameters. Column names come from the table's own list, never from the request."""
    ids, parts, args = {c["id"]: c for c in t["columns"]}, [], []
    for f in filters:
        if f["column"] == "*":
            words = [c["id"] for c in t["columns"] if c["type"] == "text"] or [c["id"] for c in t["columns"]]
            parts.append("(" + " OR ".join(f"{c} LIKE ? ESCAPE '\\'" for c in words) + ")")
            args += [_like(f["value"])] * len(words)
            continue
        c = ids.get(f["column"])
        if c is None:
            raise Unreadable("There is no such column.")
        if f["op"] == "has":
            parts.append(f"{c['id']} LIKE ? ESCAPE '\\'")
            args.append(_like(f["value"]))
        elif f["op"] == "empty":
            parts.append(f"{c['id']} IS NULL")
        elif f["op"] in OPS:
            v, where = f["value"], c["id"]
            if c["type"] == "number":
                v = sh.number(str(v), sh.Numbers())
                if v is None:
                    raise Unreadable(f"\"{f['value']}\" is not a number.")
            elif c["type"] == "date":
                v = sh.a_date(str(v), sh.Dates()) or str(v)
                where = f"substr({where},1,10)"  # a day means all of its hours
            parts.append(f"{where} {OPS[f['op']]} ?")
            args.append(v)
        else:
            raise Unreadable("Unknown comparison.")
    return (" WHERE " + " AND ".join(parts) if parts else ""), args


def _like(v) -> str:
    return "%" + re.sub(r"([%_\\])", r"\\\1", str(v)) + "%"


def _db(settings: Settings, tid: str) -> sqlite3.Connection:
    p = settings.data_dir / "tables" / f"{tid}.db"
    if not p.exists():
        raise service.Unknown("The rows of this table are missing")
    return sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)


def rows(settings: Settings, tid: str, filters: list[dict], sort: str = "", down: bool = False, offset: int = 0, limit: int = 100) -> dict:
    t = table(settings, tid)
    where, args = _where_sql(t, filters)
    ids = [c["id"] for c in t["columns"]]
    order = f" ORDER BY {sort} IS NULL, {sort} {'DESC' if down else 'ASC'}, line" if sort in ids else " ORDER BY line"
    c = _db(settings, tid)
    try:
        total = c.execute("SELECT COUNT(*) FROM rows" + where, args).fetchone()[0]
        nums = [x["id"] for x in t["columns"] if x["type"] == "number"]
        sums = dict(zip(nums, c.execute("SELECT " + ", ".join(f"SUM({n})" for n in nums) + " FROM rows" + where, args).fetchone(), strict=True)) if nums else {}
        found = c.execute(f"SELECT line, {', '.join(ids)} FROM rows{where}{order} LIMIT ? OFFSET ?", [*args, min(limit, 1000), offset]).fetchall()
    finally:
        c.close()
    return dict(total=total, offset=offset, rows=[dict(line=r[0], cells=r[1:]) for r in found], sums=sums)


def group(settings: Settings, tid: str, by: str, value: str | None, how: str, filters: list[dict], step: str = "day", limit: int = 400) -> dict:
    """One figure for each value of a column: the data of every chart of a table."""
    t = table(settings, tid)
    ids = {c["id"]: c for c in t["columns"]}
    if by not in ids or how not in SUMS or (how != "count" and (value not in ids or ids[value]["type"] != "number")):
        raise Unreadable("Choose a column to group by and a column of numbers.")
    where, args = _where_sql(t, filters)
    dated = ids[by]["type"] == "date"
    key = STEPS.get(step, "{0}").format(by) if dated else by
    what = "COUNT(*)" if how == "count" else f"{SUMS[how]}({value})"
    c = _db(settings, tid)
    try:
        n = c.execute(f"SELECT COUNT(DISTINCT {key}) FROM rows{where}", args).fetchone()[0]
        got = c.execute(f"SELECT {key} AS k, {what} AS v, COUNT(*) FROM rows{where} GROUP BY k ORDER BY {'k' if dated else 'v DESC'} LIMIT ?", [*args, 6000 if dated else limit]).fetchall()
        last = None
        if dated and how != "count" and n == c.execute(f"SELECT COUNT(*) FROM rows{where}", args).fetchone()[0]:
            last = "one line for each date"
    finally:
        c.close()
    return dict(points=[dict(key=k, value=v, count=m) for k, v, m in got if k is not None], groups=n, dated=dated, single=last is not None)


def series(settings: Settings, tid: str, date_column: str, values: list[str]) -> dict:
    """Up to eight columns over time, one point for each line, in date order."""
    t = table(settings, tid)
    ids = {c["id"]: c for c in t["columns"]}
    if ids.get(date_column, {}).get("type") != "date" or not values or any(ids.get(v, {}).get("type") != "number" for v in values[:8]):
        raise Unreadable("Choose a column of dates and at least one column of numbers.")
    values = values[:8]
    c = _db(settings, tid)
    try:
        got = c.execute(f"SELECT {date_column}, {', '.join(values)} FROM rows WHERE {date_column} IS NOT NULL ORDER BY {date_column}, line LIMIT 200000").fetchall()
    finally:
        c.close()
    step = max(1, len(got) // 3000 + (len(got) % 3000 > 0) if len(got) > 3000 else 1)
    thin = got[::step] + ([got[-1]] if got and (len(got) - 1) % step else [])
    return dict(lines=[dict(id=v, name=ids[v]["name"], points=[[r[0], r[i + 1]] for r in thin if r[i + 1] is not None]) for i, v in enumerate(values)], count=len(got), shown=len(thin))
