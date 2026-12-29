"""Portfolios: opening them, adding lenders, reading earlier reports, looking for new ones.

``bundled/whitehorse.zip`` holds the complete history of one lender whose schedules were studied line by line;
``bundled/lenders.zip`` holds the latest report of every other lender (see ``library``). Both are genuine source lines, so
the application works offline. Reading from the SEC adds to them; a failed reading changes nothing.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import tempfile
import threading
import time
import zipfile
from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path

import httpx
from sqlalchemy import func, select, text

from .. import workspace as ws
from ..config import Settings, get_settings
from . import WHITEHORSE, ingest, library
from .ingest import Extract, Member
from .sec import NotDeclared, NotPublished, SecClient, SourceError, _tls, order
from .store import (
    Artifact,
    Candidate,
    Check,
    Coverage,
    Filer,
    Filing,
    Issuer,
    Position,
    RawRow,
    Refresh,
    Store,
)

log = logging.getLogger("undercurrent.credit")
SNAPSHOT = Path(__file__).parent / "bundled" / "whitehorse.zip"
Progress = Callable[[str, int, int], None]
_stores: dict[Path, Store] = {}
_opening = threading.RLock()


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def _quiet(step: str, done: int = 0, of: int = 0) -> None:
    pass


class Unknown(Exception):
    """There is no such portfolio."""


def _path(settings: Settings, pid: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", pid):
        raise Unknown("No such portfolio")
    return settings.data_dir / "portfolios" / f"{pid}.db"


def _store(path: Path) -> Store:
    with _opening:
        store = _stores.get(path)
        if store is None or not path.exists():
            store = _stores[path] = Store(path)
        return store


def open_store(pid: str, settings: Settings | None = None) -> Store:
    path = _path(settings or get_settings(), pid)
    if not path.exists():
        raise Unknown("No such portfolio")
    return _store(path)


def close_stores() -> None:
    with _opening:
        for s in _stores.values():
            s.close()
        _stores.clear()


def start(settings: Settings | None = None) -> None:
    """Prepare the workspace. On first use it opens with one real portfolio, read from the lines that ship with the application."""
    settings = settings or get_settings()
    w = ws.open_workspace(settings)
    library.use(settings.data_dir / "lenders.zip")
    with _opening:
        if not w.get("started") and SNAPSHOT.exists():
            t0 = time.perf_counter()
            add_lender(settings, WHITEHORSE)
            w.set("started", now().isoformat())
            log.info("Loaded the first portfolio in %.1f s", time.perf_counter() - t0)


# ---------------------------------------------------------------------------------------------- portfolios
def add_lender(settings: Settings, cik: str) -> dict:
    """Open a lender that ships with the application. Adding one that is there already changes nothing."""
    if not re.fullmatch(r"\d{1,10}", cik):
        raise Unknown("A lender is named by its CIK, a number")
    cik = str(int(cik))
    path = _path(settings, cik)
    with _opening:
        if path.exists():
            return register(settings, cik, "sec")
        if cik != WHITEHORSE and library.entry(cik) is None:
            raise Unknown("This lender is not in the library")
        store = _store(path)
        try:
            with store.lock, store.session() as s:
                if cik == WHITEHORSE:
                    load_snapshot(s, SNAPSHOT.read_bytes())
                else:
                    x, facts, url = library.extract(cik)
                    read_lender(s, cik, x, facts, url)
        except BaseException:
            _discard(path)
            raise
        return register(settings, cik, "sec")


def read_lender(s, cik: str, x: Extract, facts: dict, url: str) -> dict:
    ingest.record(s, x)
    s.flush()
    ingest._filings(s, cik)
    s.flush()
    if facts["facts"]["us-gaap"]:
        ingest.record_facts(s, facts, url, x.retrieved_at, x.origin)
        s.flush()
    return ingest.derive(s, cik)


def summary(s) -> dict:
    """The few figures a list of portfolios shows, from the newest report."""
    from .views import Reader
    r = Reader(s)
    rep = r.report()
    c = r._reconciled(rep.filing.accession)
    return dict(name=r.filer.name, short=r.profile.short, period=rep.filing.period, form=rep.filing.form, periods=len(r.periods()), first=r.periods()[0], investments=sum(p.fair_value or 0 for p in rep.own), net_assets=rep.nav,
                positions=len(rep.own), companies=len(rep.issuers()), reconciled=c, currency=(r.filer.detail or {}).get("currency", "USD"))


def register(settings: Settings, pid: str, kind: str, cik: str | None = None) -> dict:
    """Enter a portfolio in the workspace's list, or bring its entry up to date."""
    w = ws.open_workspace(settings)
    with open_store(pid, settings).session() as s:
        info = summary(s)
    with w.lock, w.session() as s:
        p, fresh = s.get(ws.Portfolio, pid), False
        if p is None:
            p, fresh = ws.Portfolio(id=pid, kind=kind, cik=cik or (pid if kind == "sec" else None), created=now(), name="", updated=now(), summary={}), True
            s.add(p)
        p.name, p.summary, p.updated = info["name"], info, now()
        out = view(p)
    if fresh:
        w.log("added", f"Opened {info['short']}, {info['positions']} positions at {info['period']}")
    return out


def view(p: ws.Portfolio) -> dict:
    return dict(id=p.id, kind=p.kind, cik=p.cik, name=p.name, updated=p.updated.isoformat() + "Z", **{k: v for k, v in (p.summary or {}).items() if k != "name"})


def portfolios(settings: Settings) -> list[dict]:
    return [view(p) for p in ws.portfolios(ws.open_workspace(settings))]


def remove(settings: Settings, pid: str) -> None:
    """Take a portfolio out of the workspace and delete its file. The published records it was read from are not affected."""
    path, w = _path(settings, pid), ws.open_workspace(settings)
    with _opening, w.lock:
        with w.session() as s:
            p = s.get(ws.Portfolio, pid)
            if p is None:
                raise Unknown("No such portfolio")
            name = p.name
            s.delete(p)
        _discard(path)
    w.log("removed", f"Removed {name}")


def _discard(path: Path) -> None:
    if st := _stores.pop(path, None):
        st.close()
    for f in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm"), path.with_name(path.name + "-journal")):
        f.unlink(missing_ok=True)


# ---------------------------------------------------------------------------------------------- snapshot
def load_snapshot(s, blob: bytes, cik: str = WHITEHORSE) -> dict:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        m = json.loads(z.read("manifest.json"))
        for d in m["datasets"]:
            at = datetime.fromisoformat(d["retrieved_at"])
            x = Extract(d["name"], d["url"], d["last_modified"], d["size"], at, "snapshot", coverage=[c for c in m["coverage"] if c["dataset"] == d["name"]])
            for name, info in d["members"].items():
                rows = z.read(f"{d['name']}/{name}").split(b"\n") if info["kept"] or info["total"] else [b""]
                x.members.append(Member(name, info["crc32"], rows[0], list(zip(info["line_numbers"], rows[1:], strict=True)) if info["kept"] else [], info["total"]))
            ingest.record(s, x)
        s.flush()
        ingest._filings(s, cik)
        s.flush()
        for a in m["answers"]:
            payload, at = json.loads(z.read(a["file"])), datetime.fromisoformat(a["retrieved_at"])
            if a["kind"] == "company_facts":
                ingest.record_facts(s, payload, a["url"], at, "snapshot")
            elif a["kind"] == "submissions":
                ingest.record_filer(s, cik, payload, a["url"], at, "snapshot")
        s.flush()
        report = ingest.derive(s, cik)
        s.flush()
        for a in m["answers"]:
            if a["kind"] == "gleif":
                record_identifiers(s, json.loads(z.read(a["file"])), a["url"], datetime.fromisoformat(a["retrieved_at"]), "snapshot")
        return report


def write_snapshot(store: Store, answers: dict[str, tuple[str, dict]], cik: str = WHITEHORSE) -> bytes:
    """Pack the stored source lines of one filer. ``answers`` maps a kind to its address and content."""
    out = io.BytesIO()
    with store.session() as s, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        sets: dict[str, dict] = {}
        for a in s.execute(select(Artifact).where(Artifact.kind == "bdc_data_set").order_by(Artifact.id)).scalars():
            d = sets.setdefault(a.name, dict(name=a.name, url=a.url, last_modified=a.last_modified, size=a.size, retrieved_at=a.retrieved_at.isoformat(), members={}))
            keep = _kept[(a.name, a.member)]
            d["members"][a.member] = dict(crc32=a.checksum, total=a.lines_total, kept=len(keep.lines), line_numbers=[n for n, _ in keep.lines])
            if keep.header:
                _pack(z, f"{a.name}/{a.member}", b"\n".join([keep.header, *(b for _, b in keep.lines)]))
        manifest = dict(format=1, cik=cik, datasets=sorted(sets.values(), key=lambda d: order(d["name"])), answers=[],
                        coverage=[dict(dataset=c.dataset, cik=c.cik, name=c.name, period=c.period, positions=c.positions, tagged=c.tagged)
                                  for c in s.execute(select(Coverage).order_by(Coverage.dataset, Coverage.name)).scalars()])
        for kind, (url, payload) in answers.items():
            _pack(z, f"{kind}.json", json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode())
            manifest["answers"].append(dict(kind=kind, url=url, file=f"{kind}.json", retrieved_at=now().isoformat()))
        _pack(z, "manifest.json", json.dumps(manifest, separators=(",", ":")).encode())
    return out.getvalue()


_kept: dict[tuple[str, str], Member] = {}  # lines of the current run, byte for byte, for write_snapshot


def _pack(z: zipfile.ZipFile, name: str, data: bytes) -> None:
    z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED, 9)


# ---------------------------------------------------------------------------------------------- refresh
def fetch_set(c: SecClient, name: str, url: str, cik: str, numeric: bool = False) -> Extract:
    remote = c.describe(name, url)
    x = Extract(name, url, remote.last_modified, remote.size, now(), "network")
    crc = {k.split("/")[-1]: f"{v[1]:08x}" for k, v in remote.members.items()}
    for member in ("sub.tsv", "soi.tsv"):
        data = c.member(remote, member)
        x.members.append(ingest.split_member(member, crc[member], data, cik))
        if member == "soi.tsv":
            x.coverage = ingest.coverage_of(name, data)
    ours = {ln.cells["adsh"].encode() for ln in ingest.rd.lines(x.members[0].header, x.members[0].lines)} if x.members[0].lines else set()
    if numeric and ours:
        x.members.append(_numeric_member(c, remote, crc["num.tsv"], ours))
    for m in x.members:
        _kept[(name, m.name)] = m
    return x


def _numeric_member(c: SecClient, remote, crc: str, accessions: set[bytes]) -> Member:
    """The numeric table is over a gigabyte unpacked, so it is read as a stream and only our lines are kept."""
    header, keep, rest, no = b"", [], b"", 0
    for part in c.member_parts(remote, "num.tsv"):
        rows = (rest + part).split(b"\n")
        rest = rows.pop()
        for r in rows:
            no += 1
            if no == 1:
                header = r
            elif r[:20] in accessions:
                keep.append((no, r))
    return Member("num.tsv", crc, header, keep, no - 1)


@lru_cache(maxsize=1)
def published() -> dict:
    """Every data set known when this version was made: its address, and which lenders it holds."""
    with zipfile.ZipFile(SNAPSHOT) as z:
        m = json.loads(z.read("manifest.json"))
    holds: dict[str, set[str]] = {}
    for c in m["coverage"]:
        holds.setdefault(c["cik"], set()).add(c["dataset"])
    return dict(urls={d["name"]: d["url"] for d in m["datasets"]}, holds=holds, coverage=m["coverage"])


def earlier(cik: str, known: set[str]) -> list[str]:
    """Data sets that hold earlier reports of a lender and are not stored yet, newest first."""
    return sorted(published()["holds"].get(cik, set()) - known, key=order, reverse=True)


def refresh(store: Store, settings: Settings, client: SecClient | None = None, today: date | None = None, cik: str = WHITEHORSE, history: int = 0, progress: Progress = _quiet) -> dict:
    """Add data sets that are not stored yet: new ones, or with ``history`` that many earlier ones.

    All or nothing: an error leaves the store as it was.
    """
    if not store.lock.acquire(blocking=False):
        raise SourceError("A refresh is already running")
    own = client is None
    try:
        client = client or sec_client(settings)  # without a declared contact nothing starts, so nothing is logged
        with store.session() as s:
            entry = Refresh(started=now(), status="running")
            s.add(entry)
            s.flush()
            rid = entry.id
        try:
            with store.session() as s:
                known = set(s.execute(select(Artifact.name).where(Artifact.kind == "bdc_data_set")).scalars())
            if history:
                names = earlier(cik, known)[:history]
                found, how = {n: published()["urls"][n] for n in names}, "the list that ships with the application"
            else:
                progress("Looking for new data sets", 0, 0)
                newest = max(map(order, known), default=(0, 0))  # earlier sets are read only when asked for
                found, how = client.discover(known, today or now().date())
                found = {n: u for n, u in found.items() if order(n) > newest}
            extracts: list[Extract] = []
            for i, n in enumerate(sorted(found, key=order, reverse=True)):
                progress(f"Reading {n.replace('_', '-')} from the SEC", i, len(found) + 1)
                # the numeric table is ten times larger, so it is read only for the lender whose joint venture needs it, once
                have = any(m.name == "num.tsv" for x in extracts for m in x.members)
                extracts.insert(0, fetch_set(client, n, found[n], cik, numeric=cik in ingest.PROFILES and not have))
            url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json"
            sub = f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"
            facts = trim_facts(client.get(url).json()) if any(m.lines for x in extracts for m in x.members) else None
            subs = client.get(sub).json() if facts else None
            progress("Adding up and checking", len(found), len(found) + 1)
            with store.session() as s:
                new = sum(ingest.record(s, x) for x in extracts)
                s.flush()
                ingest._filings(s, cik)
                s.flush()
                if facts:
                    ingest.record_facts(s, facts, url, now(), "network")
                    ingest.record_filer(s, cik, subs, sub, now(), "network")
                    s.flush()
                    ingest.derive(s, cik)
            detail = dict(found=sorted(found, key=order), how=how, new_lines=new, received=client.received)
            sets = f"{len(found)} {'earlier' if history else 'new'} data set{'s' if len(found) != 1 else ''}, {new} new source lines"
            message = sets if found else "The SEC has no earlier report of this lender in this form" if history else "No newer data set has been published"
            _finish(store, rid, "completed", message, detail)
            return dict(status="completed", message=message, **detail)
        except SourceError as e:
            _finish(store, rid, "failed", str(e), {})
            raise
        except (KeyError, ValueError, httpx.HTTPError) as e:
            log.exception("Refresh failed")
            _finish(store, rid, "failed", f"The new file could not be read: {e}", {})
            raise SourceError(f"The new file could not be read: {e}") from e
    finally:
        if own and client is not None:
            client.close()
        store.lock.release()


def sec_client(settings: Settings) -> SecClient:
    if not settings.online:
        raise SourceError("This installation is set to stay offline (UC_ONLINE=false).")
    return SecClient(ws.contact(settings))


def update(settings: Settings, pid: str, history: int = 0, progress: Progress = _quiet) -> dict:
    """Refresh one lender and its entry in the list."""
    out = refresh(open_store(pid, settings), settings, cik=pid, history=history, progress=progress)
    register(settings, pid, "sec")
    if out["found"]:
        ws.open_workspace(settings).log("updated", f"{ingest.short_name(library.entry(pid)['name']) if library.entry(pid) else pid}: {out['message']}")
    return out


# ---------------------------------------------------------------------------------------------- the library of lenders
MONTHS = 5  # enough for the longest gap between two reports of a lender: November to March


def quarter_frames(periods: list[str]) -> list[str]:
    """The calendar quarters whose balance sheets the reports state, the most frequent first."""
    return list(dict.fromkeys(f"CY{p[:4]}Q{(int(p[5:7]) - 1) // 3 + 1}I" for p, _ in Counter(periods).most_common(6)))


def _member(client: SecClient, remote, name: str) -> Member:
    rows = client.member(remote, name).split(b"\n")
    while rows and not rows[-1].strip():
        rows.pop()
    crc = next(v[1] for k, v in remote.members.items() if k.split("/")[-1] == name)
    return Member(name, f"{crc:08x}", rows[0], list(enumerate(rows[1:], 2)), len(rows) - 1)


def make_library(client: SecClient, sets: dict[str, str], progress: Progress = _quiet) -> bytes:
    """Take the latest report of every lender in the newest months, read it with the code that reads a single one, and pack the result.

    The lists of filings are small and are read first; the long tables only of the months that hold a report which is needed."""
    names = sorted(sets, key=order, reverse=True)[:MONTHS]
    at, months, remotes = now(), [], {}
    for i, name in enumerate(names):
        progress(f"Reading the list of reports of {name.replace('_', '-')}", i, len(names) + 3)
        r = remotes[name] = client.describe(name, sets[name])
        months.append(library.Month(dict(name=name, url=sets[name], last_modified=r.last_modified, size=r.size, retrieved_at=at.isoformat()), _member(client, r, "sub.tsv")))
    chosen = library.newest(months)
    progress("Reading the positions", len(names), len(names) + 3)
    for m in months:
        if any(r["set"] == m.dataset["name"] for r in chosen.values()):
            m.soi = _member(client, remotes[m.dataset["name"]], "soi.tsv")
    frames: dict = {}
    base = "https://data.sec.gov/api/xbrl/frames/us-gaap"
    progress("Reading the totals each report states", len(names) + 1, len(names) + 3)
    quarters = quarter_frames([r["period"] for r in chosen.values()])
    for concept in ingest.CONCEPTS:
        unit = "USD-per-shares" if concept == "NetAssetValuePerShare" else "USD"
        for q in quarters:
            try:
                frames.setdefault((concept, unit.replace("-per-", "/")), []).extend(client.get(f"{base}/{concept}/{unit}/{q}.json").json()["data"])
            except NotPublished:
                continue
    progress("Reading every lender", len(names) + 2, len(names) + 3)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        def derive(cik, m, sub_lines, lines, facts, acc):
            return _probe(Path(tmp) / f"{cik}.db", cik, m.dataset, (m.sub.header, sub_lines, m.sub.checksum), (m.soi.header, lines, m.soi.checksum), facts, acc)
        return library.build(months, chosen, frames, base, at.isoformat(), derive)


def _probe(path: Path, cik: str, dataset: dict, sub: tuple, soi: tuple, facts: list, acc: str) -> dict:
    """Read one lender into a throwaway store and report what came out."""
    payload: dict = {}
    for concept, end, value, unit in facts:
        payload.setdefault(concept, {"units": {}})["units"].setdefault(unit, []).append(dict(accn=acc, end=end, val=value))
    x = Extract(dataset["name"], dataset["url"], dataset["last_modified"], dataset["size"], datetime.fromisoformat(dataset["retrieved_at"]), "library",
                members=[Member("sub.tsv", sub[2], sub[0], sub[1], 0), Member("soi.tsv", soi[2], soi[0], soi[1], 0)])
    st = Store(path)
    try:
        with st.session() as s:
            read_lender(s, cik, x, {"facts": {"us-gaap": payload}}, "")
            s.flush()
            from .views import Reader
            r = Reader(s).report()
            c = s.execute(select(Check).where(Check.code == "own_fair_value")).scalar_one_or_none()
            own = [p for p in r.own if p.kind != "venture"]
            by: dict[str, list] = {}
            for p in own:
                if p.issuer_key:
                    by.setdefault(p.issuer_key, []).append(p)
            rows = [(r.name(k), ingest.rd.bare(r.name(k)), _add(ps, "fair_value"), _add(ps, "cost"), ",".join(sorted({p.kind for p in ps})), len(ps)) for k, ps in by.items()]
            raw = list(s.execute(select(RawRow.cells).join(Artifact).where(Artifact.member == "soi.tsv")).scalars())
            tag = "Investment, Issuer Name" + ingest.rd.EE
            return dict(positions=len(own), tagged=sum(tag in x for x in raw), issuers=len(by), fair_value=_add(own, "fair_value"), cost=_add(own, "cost"), net_assets=r.nav,
                        stated=c.reported if c else None, status=c.status if c else "not_reported", gap=c.extracted - c.reported if c and c.reported is not None else None,
                        borrowers=[x for x in rows if x[1] and not ingest.generic.CASH.search(x[0])])
    finally:
        st.close()
        path.unlink(missing_ok=True)


def _add(ps: list[Position], attr: str) -> float | None:
    vs = [getattr(p, attr) for p in ps if getattr(p, attr) is not None]
    return round(sum(vs), 2) if vs else None


def update_library(settings: Settings, progress: Progress = _quiet) -> dict:
    """Replace the library by the newest month the SEC has published, if there is a later one."""
    client = sec_client(settings)
    try:
        have = library.index()["dataset"]["name"]
        found, _ = client.discover(set(published()["urls"]) | {have}, now().date())
        later = [n for n in found if order(n) > order(have)]
        if not later:
            return dict(message="No newer month has been published", dataset=have)
        name = max(later, key=order)
        urls = {**published()["urls"], **{d["name"]: d["url"] for d in library.index()["datasets"]}, **found}
        blob = make_library(client, {n: u for n, u in urls.items() if order(n) <= order(name)}, progress)
    finally:
        client.close()
    target = settings.data_dir / "lenders.zip"
    tmp = target.with_suffix(".part")
    tmp.write_bytes(blob)
    tmp.replace(target)
    library.use(target)
    library.forget()
    w = ws.open_workspace(settings)
    w.log("updated", f"Library of lenders: {len(library.index()['lenders'])} lenders up to {name.replace('_', '-')}")
    return dict(message=f"{len(library.index()['lenders'])} lenders, with reports up to {name.replace('_', '-')}", dataset=name)


def _finish(store: Store, rid: int, status: str, message: str, detail: dict) -> None:
    with store.session() as s:
        r = s.get(Refresh, rid)
        r.finished, r.status, r.message, r.detail = now(), status, message, detail


def trim_facts(payload: dict) -> dict:
    """Company facts reduced to the concepts used here. Each remaining entry is unchanged."""
    g = payload.get("facts", {}).get("us-gaap", {})
    return {"cik": payload.get("cik"), "entityName": payload.get("entityName"), "facts": {"us-gaap": {k: g[k] for k in ingest.CONCEPTS if k in g}}}


# ---------------------------------------------------------------------------------------------- identifiers
GLEIF = "https://api.gleif.org/api/v1/lei-records"


def look_up_identifiers(names: dict[str, str], pause: float = 1.05, transport: httpx.BaseTransport | None = None) -> dict:
    """Ask the public LEI register for exact legal names. Returns the register's own records, unchanged but shortened."""
    kw = {"transport": transport} if transport else {"verify": _tls()}
    out: dict[str, list] = {}
    with httpx.Client(headers={"User-Agent": "public-data-reader/1.0", "Accept": "application/vnd.api+json"}, timeout=30, **kw) as c:
        for key, name in names.items():
            r = c.get(GLEIF, params={"filter[entity.legalName]": name, "page[size]": 10})
            if r.status_code != 200:
                raise SourceError(f"The LEI register answered {r.status_code}")
            hits = []
            for d in r.json().get("data", []):
                a = d["attributes"]
                e = a["entity"]
                if ingest.rd.bare(e["legalName"]["name"]) != ingest.rd.bare(name):
                    continue
                parent = (d.get("relationships", {}).get("direct-parent", {}).get("links", {}) or {}).get("lei-record")
                hits.append(dict(lei=a["lei"], legal_name=e["legalName"]["name"], jurisdiction=e.get("jurisdiction"), status=e.get("status"),
                                 city=(e.get("headquartersAddress") or {}).get("city"), region=(e.get("headquartersAddress") or {}).get("region"),
                                 country=(e.get("headquartersAddress") or {}).get("country"), parent=parent))
            if hits:
                out[key] = hits
            time.sleep(pause)
    return dict(asked=len(names), names=names, found=out)


def record_identifiers(s, payload: dict, url: str, retrieved_at: datetime, origin: str) -> int:
    """Store register matches as candidates. An equal name is a reason to look, not proof of identity."""
    a, _ = ingest.artifact(s, provider="Global Legal Entity Identifier Foundation", kind="lei_register", name="LEI register", url=url, size=None,
                           checksum=hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
                           retrieved_at=retrieved_at, origin=origin, note="Exact legal-name lookups only.")
    s.query(Candidate).filter(Candidate.scheme == "lei").delete()
    known, n = set(s.execute(select(Issuer.key)).scalars()), 0
    for key, hits in payload["found"].items():
        for h in hits:
            confirmed = False
            basis = "The register lists one entity with this exact legal name. The filing states no LEI, so the match is not confirmed."
            if key.startswith("filer:"):
                f = s.get(Filer, key.split(":")[1])
                if f and h["jurisdiction"] == f"US-{f.detail.get('stateOfIncorporation')}" and h["status"] == "ACTIVE":
                    confirmed, basis = True, f"Same legal name and same state of incorporation ({f.detail.get('stateOfIncorporation')}) in EDGAR and in the LEI register."
            elif key not in known:
                continue
            elif len(hits) > 1:
                basis = f"The register lists {len(hits)} entities with this legal name; nothing in the filing tells them apart."
            s.add(Candidate(issuer_key=key, scheme="lei", target=h["lei"], target_name=h["legal_name"], basis=basis, confirmed=confirmed, detail=h, artifact_id=a.id))
            n += 1
    return n


# ---------------------------------------------------------------------------------------------- checking the original
def verify_original(store: Store, settings: Settings, accession: str, client: SecClient | None = None) -> dict:
    """Compare every stored position of a filing with the facts in the original XBRL document."""
    from .original import compare, read_instance
    own = client is None
    client = client or sec_client(settings)
    try:
        with store.session() as s:
            f = s.get(Filing, accession)
            if f is None:
                raise SourceError("This filing is not stored")
            instance, cik, period = f.source.get("instance", ""), f.cik, f.period
        if not re.fullmatch(r"[\w\-.]+\.xml", instance):
            raise SourceError("The data set names no XBRL document for this filing")
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{instance}"
        facts = read_instance(client.get(url).content, period)
        with store.lock, store.session() as s:
            result = compare(s, accession, period, facts)
            c = s.execute(select(Check).where(Check.accession == accession, Check.code == "original")).scalar_one()
            c.status = "agrees" if not result["differences"] else "difference"
            c.extracted, c.reported, c.unit, c.against = result["same"], result["compared"], "count", url
            c.note = f"{result['same']} of {result['compared']} values equal the original document." + (" First differences: " + "; ".join(result["differences"][:3]) if result["differences"] else "")
        return dict(url=url, **result)
    finally:
        if own:
            client.close()


def vacuum(store: Store) -> None:
    with store.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("VACUUM"))


__all__ = ["Coverage", "NotDeclared", "RawRow", "SourceError", "add_lender", "func", "open_store", "refresh", "verify_original"]
