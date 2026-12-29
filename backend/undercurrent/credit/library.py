"""The lenders that ship with the application: the latest report of each one, from the newest months of the SEC's BDC data sets.

``bundled/lenders.zip`` holds the source lines of each lender's latest report, byte for byte, and the totals each report
states, so any of them opens without a network. It also holds an index of borrowers across lenders. The index groups lines
by the name printed in them: an equal name is a reason to look, not proof that two lenders finance the same company.

``scripts/build_library.py`` writes the file.
"""

from __future__ import annotations

import io
import json
import re
import threading
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from . import reading as rd
from .ingest import Extract, Member, _iso, short_name

LIBRARY = Path(__file__).parent / "bundled" / "lenders.zip"
_lock = threading.Lock()
_index: dict | None = None
_borrowers: list | None = None
_newer: Path | None = None  # a library this installation built from a later month


def use(path: Path | None) -> None:
    """Read a newer library from ``path`` if there is one there; otherwise the one that ships with the application."""
    global _index, _borrowers, _newer
    want = path if path and path.exists() else None
    with _lock:
        if want != _newer:
            _index, _borrowers, _newer = None, None, want


def forget() -> None:
    global _index, _borrowers
    with _lock:
        _index, _borrowers = None, None


def _file() -> Path:
    return _newer or LIBRARY


def index() -> dict:
    """What is in the library, without any lines."""
    global _index
    with _lock:
        if _index is None:
            if not _file().exists():
                return dict(dataset=None, datasets=[], lenders=[])
            with zipfile.ZipFile(_file()) as z:
                m = json.loads(z.read("manifest.json"))
            _index = dict(m, dataset=m["datasets"][0])  # the newest month; the others hold the lenders that report earlier in a quarter
        return _index


def lenders() -> list[dict]:
    return [{k: v for k, v in x.items() if k not in ("lines", "facts")} | {"short": short_name(x["name"])} for x in index()["lenders"]]


def entry(cik: str) -> dict | None:
    return next((x for x in index()["lenders"] if x["cik"] == cik), None)


def extract(cik: str) -> tuple[Extract, dict, str] | None:
    """The stored lines of one lender, and its stated totals in the form EDGAR gives them."""
    e = entry(cik)
    if e is None:
        return None
    d = next(x for x in index()["datasets"] if x["name"] == e["dataset"])
    x = Extract(d["name"], d["url"], d["last_modified"], d["size"], datetime.fromisoformat(d["retrieved_at"]), "library",
                coverage=[dict(dataset=d["name"], cik=cik, name=e["name"], period=e["period"], positions=e["positions"], tagged=e["tagged"])])
    with zipfile.ZipFile(_file()) as z:
        for name, info in d["members"].items():
            rows = z.read(f"{cik}/{name}").split(b"\n")
            numbers = [n for start, count in e["lines"][name] for n in range(start, start + count)]
            x.members.append(Member(name, info["crc32"], rows[0], list(zip(numbers, rows[1:], strict=True)), info["total"]))
    facts: dict = {}
    for concept, end, value, unit in e["facts"]:
        facts.setdefault(concept, {"units": {}})["units"].setdefault(unit, []).append(dict(accn=e["accession"], end=end, val=value))
    return x, {"cik": int(cik), "entityName": e["name"], "facts": {"us-gaap": facts}}, index()["frames"]["url"]


def borrowers() -> list:
    """Rows of [name, bare name, lender's CIK, fair value, cost, kinds, positions]."""
    global _borrowers
    with _lock:
        if _borrowers is None:
            if not _file().exists():
                return []
            with zipfile.ZipFile(_file()) as z:
                _borrowers = json.loads(z.read("borrowers.json"))
        return _borrowers


def _group(rows: list) -> dict:
    by = {x["cik"]: x for x in index()["lenders"]}
    held = []
    for name, _, cik, fv, cost, kinds, n in rows:
        e = by[cik]
        held.append(dict(cik=cik, lender=short_name(e["name"]), name=name, period=e["period"], url=e["url"], fair_value=fv, cost=cost, mark=fv / cost if cost and fv is not None else None,
                         kinds=[k for k in kinds.split(",") if k], positions=n, reconciled=e["status"] == "agrees"))
    held.sort(key=lambda h: -(h["fair_value"] or 0))
    # equity can be worth many times its cost, so the comparison of valuations rests on lenders that hold only debt
    marks = [h["mark"] for h in held if h["mark"] is not None and h["cost"] and h["cost"] > 1e5 and set(h["kinds"]) <= set(rd.DEBT)]
    return dict(key=rows[0][1], name=max((r[0] for r in rows), key=lambda n: sum(r[0] == n for r in rows)), lenders=len(held), fair_value=sum(h["fair_value"] or 0 for h in held),
                cost=sum(h["cost"] or 0 for h in held), low=min(marks) if marks else None, high=max(marks) if marks else None, compared=len(marks), held=held)


def find(q: str = "", limit: int = 60, sort: str = "lenders") -> dict:
    """Borrowers by name, or the ones most lenders finance."""
    words = re.findall(r"[a-z0-9&]+", q.lower())
    groups: dict[str, list] = {}
    for r in borrowers():
        if all(w in r[0].lower() for w in words):
            groups.setdefault(r[1], []).append(r)
    full = [_group(g) for g in groups.values() if words or len(g) > 1]
    key = {"lenders": lambda g: (-g["lenders"], -g["fair_value"]), "spread": lambda g: (-(g["high"] - g["low"]) if g["compared"] > 1 else 1, -g["fair_value"]),
           "value": lambda g: -g["fair_value"], "low": lambda g: (g["low"] if g["low"] is not None else 9, -g["fair_value"])}[sort]
    full.sort(key=key)
    return dict(total=len(full), rows=[{k: v for k, v in g.items() if k != "held"} for g in full[:limit]])


def borrower(key: str) -> dict | None:
    rows = [r for r in borrowers() if r[1] == key]
    return _group(rows) if rows else None


@dataclass
class Month:
    """One published set: where it is, its list of filings and its lines."""
    dataset: dict
    sub: Member
    soi: Member | None = None


def newest(months: list[Month]) -> dict[str, dict]:
    """Which report stands for each lender, by CIK: its latest one, as long as it belongs to the quarter most lenders have
    reported on, or to a later one. A lender that has stopped reporting drops out one quarter later."""
    best: dict[str, dict] = {}
    for m in months:  # from the newest month to the oldest
        for (no, raw), ln in zip(m.sub.lines, rd.lines(m.sub.header, m.sub.lines), strict=True):
            r = dict(set=m.dataset["name"], line=no, raw=raw, cells=ln.cells, period=_iso(ln.cells["period"]))
            old = best.get(ln.cells["cik"])
            if old is None or (r["period"], r["cells"].get("filed", "")) > (old["period"], old["cells"].get("filed", "")):
                best[ln.cells["cik"]] = r
    if not best:
        return {}
    usual = Counter(r["period"] for r in best.values()).most_common(1)[0][0]
    after = (date.fromisoformat(usual) - timedelta(days=92)).isoformat()
    return {cik: r for cik, r in best.items() if r["period"] > after}


def build(months: list[Month], chosen: dict[str, dict], frames: dict, frames_url: str, retrieved_at: str, derive) -> bytes:
    """Pack the chosen report of every lender. ``derive`` reads one lender with the same code the application uses and returns its check and borrowers."""
    out, index_rows, borrower_rows = io.BytesIO(), [], []
    stated: dict[tuple[str, str], list] = {}
    for (concept, unit), es in frames.items():
        for e in es:
            stated.setdefault((str(e["cik"]), e["accn"]), []).append([concept, e["end"], e["val"], unit])
    used = [m for m in months if m.soi]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_LZMA) as z:
        for m in used:
            names = rd.header_names(m.soi.header)
            at, acc_at, dd, per = (names.index(x) for x in ("cik", "adsh", "ddate", "period"))
            by: dict[str, list[tuple[int, bytes]]] = {}
            for no, raw in m.soi.lines:
                c = raw.split(b"\t")
                cik = c[at].decode()
                r = chosen.get(cik)
                if r and r["set"] == m.dataset["name"] and c[acc_at].decode() == r["cells"]["adsh"] and c[dd] == c[per]:  # the report's own date; earlier dates it repeats are left out
                    by.setdefault(cik, []).append((no, raw))
            for cik in sorted(by, key=int):
                r, lines = chosen[cik], by[cik]
                acc, sub_line = r["cells"]["adsh"], (r["line"], r["raw"])
                facts = [f for f in stated.get((cik, acc), []) if f[1] == r["period"]]
                entry_ = dict(cik=cik, name=r["cells"]["name"], form=r["cells"]["form"], period=r["period"], accession=acc, dataset=m.dataset["name"],
                              url=r["cells"].get("inlineurl", "") or f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/", facts=facts,
                              lines={"sub.tsv": _ranges([r["line"]]), "soi.tsv": _ranges([n for n, _ in lines])})
                d = derive(cik, m, [sub_line], lines, facts, acc)
                if not d["positions"]:
                    continue
                entry_.update({k: d[k] for k in ("positions", "tagged", "issuers", "fair_value", "cost", "net_assets", "stated", "status", "gap")})
                borrower_rows += [[n, b, cik, fv, cost, kinds, k] for n, b, fv, cost, kinds, k in d["borrowers"]]
                index_rows.append(entry_)
                _put(z, f"{cik}/sub.tsv", b"\n".join([m.sub.header, r["raw"]]))
                _put(z, f"{cik}/soi.tsv", b"\n".join([m.soi.header, *(b for _, b in lines)]))
        index_rows.sort(key=lambda e: int(e["cik"]))
        manifest = dict(format=3, datasets=[dict(m.dataset, members={x.name: dict(crc32=x.checksum, total=x.total) for x in (m.sub, m.soi)}) for m in used],
                        frames=dict(url=frames_url, retrieved_at=retrieved_at), lenders=index_rows)
        _put(z, "manifest.json", json.dumps(manifest, separators=(",", ":")).encode())
        _put(z, "borrowers.json", json.dumps(borrower_rows, separators=(",", ":"), ensure_ascii=False).encode())
    return out.getvalue()


def _put(z: zipfile.ZipFile, name: str, data: bytes) -> None:
    i = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
    i.compress_type = zipfile.ZIP_LZMA
    z.writestr(i, data)


def _ranges(ns: list[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for n in ns:
        if out and out[-1][0] + out[-1][1] == n:
            out[-1][1] += 1
        else:
            out.append([n, 1])
    return out
