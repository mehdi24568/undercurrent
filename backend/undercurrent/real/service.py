"""Opening the real-data store, filling it from the bundled snapshot, and refreshing it from the SEC.

The snapshot (``bundled/whitehorse.zip``) holds genuine source lines, byte for byte, with the address, date and checksum of
the file each came from. It lets the application work offline. A refresh adds to it; a failed refresh changes nothing.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import threading
import time
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
from sqlalchemy import func, select, text

from ..config import Settings, get_settings
from . import WHITEHORSE, ingest
from .ingest import Extract, Member
from .sec import NotDeclared, SecClient, SourceError, _tls, order
from .store import Artifact, Candidate, Check, Coverage, Filer, Filing, Issuer, RawRow, Refresh, Store

log = logging.getLogger("undercurrent.real")
SNAPSHOT = Path(__file__).parent / "bundled" / "whitehorse.zip"
_stores: dict[Path, Store] = {}
_opening = threading.Lock()


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def open_store(settings: Settings | None = None) -> Store:
    """The store of this installation, filled from the snapshot on first use."""
    path = (settings or get_settings()).data_dir / "real.db"
    with _opening:
        store = _stores.get(path)
        if store is None or not path.exists():
            store = _stores[path] = Store(path)
        with store.session() as s:
            empty = s.execute(select(func.count()).select_from(Filing)).scalar_one() == 0
        if empty and SNAPSHOT.exists():
            t0 = time.perf_counter()
            with store.lock, store.session() as s:
                load_snapshot(s, SNAPSHOT.read_bytes())
            log.info("Loaded the bundled SEC snapshot in %.1f s", time.perf_counter() - t0)
        return store


def close_stores() -> None:
    with _opening:
        for s in _stores.values():
            s.close()
        _stores.clear()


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
                _add(z, f"{a.name}/{a.member}", b"\n".join([keep.header, *(b for _, b in keep.lines)]))
        manifest = dict(format=1, cik=cik, datasets=sorted(sets.values(), key=lambda d: order(d["name"])), answers=[],
                        coverage=[dict(dataset=c.dataset, cik=c.cik, name=c.name, period=c.period, positions=c.positions, tagged=c.tagged)
                                  for c in s.execute(select(Coverage).order_by(Coverage.dataset, Coverage.name)).scalars()])
        for kind, (url, payload) in answers.items():
            _add(z, f"{kind}.json", json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode())
            manifest["answers"].append(dict(kind=kind, url=url, file=f"{kind}.json", retrieved_at=now().isoformat()))
        _add(z, "manifest.json", json.dumps(manifest, separators=(",", ":")).encode())
    return out.getvalue()


_kept: dict[tuple[str, str], Member] = {}  # lines of the current run, byte for byte, for write_snapshot


def _add(z: zipfile.ZipFile, name: str, data: bytes) -> None:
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


def refresh(store: Store, settings: Settings, client: SecClient | None = None, today: date | None = None, cik: str = WHITEHORSE) -> dict:
    """Look for data sets that are not stored yet and add them. All or nothing: an error leaves the store as it was."""
    if not store.lock.acquire(blocking=False):
        raise SourceError("A refresh is already running")
    own = client is None
    try:
        client = client or SecClient(settings.sec_user_agent)  # without a declared contact nothing starts, so nothing is logged
        with store.session() as s:
            entry = Refresh(started=now(), status="running")
            s.add(entry)
            s.flush()
            rid = entry.id
        try:
            with store.session() as s:
                known = set(s.execute(select(Artifact.name).where(Artifact.kind == "bdc_data_set")).scalars())
            found, how = client.discover(known, today or now().date())
            extracts: list[Extract] = []
            for n in sorted(found, key=order, reverse=True):
                # the numeric table is ten times larger, so it is read only for the newest set that holds one of our filings
                have = any(m.name == "num.tsv" for x in extracts for m in x.members)
                extracts.insert(0, fetch_set(client, n, found[n], cik, numeric=not have))
            url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json"
            sub = f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"
            facts = trim_facts(client.get(url).json()) if any(m.lines for x in extracts for m in x.members) else None
            subs = client.get(sub).json() if facts else None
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
            message = (f"{len(found)} new data set{'s' if len(found) != 1 else ''}, {new} new source lines" if found else "No newer data set has been published")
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
    client = client or SecClient(settings.sec_user_agent)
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


__all__ = ["NotDeclared", "RawRow", "SourceError", "open_store", "refresh", "verify_original"]
