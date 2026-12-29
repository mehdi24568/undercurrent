"""Reading published market files: slowly, one at a time for each source, and only what changed since the last reading.

A feed that fails keeps its stored values and says when they were read. Nothing is filled in, carried forward or estimated.
"""

from __future__ import annotations

import csv
import io
import logging
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import httpx
from sqlalchemy import delete, insert, select

from .. import workspace as ws
from ..config import Settings
from ..credit.sec import _tls
from ..files import xlsx
from . import catalogue as cat
from . import fx

log = logging.getLogger("undercurrent.markets")
AGENT = "undercurrent market reader"
PAUSE = 0.15  # seconds between two requests to one source
SINCE = 2018  # first year of rates that is read; funds publish their whole history in one file


class FeedError(Exception):
    """A source could not be read. The message is written for the person using the application."""


_running = threading.Lock()
Progress = Callable[[str, int, int], None]


def client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    kw = {"transport": transport} if transport else {"verify": _tls()}
    return httpx.Client(headers={"User-Agent": AGENT}, timeout=40, follow_redirects=True, **kw)


def _get(c: httpx.Client, url: str, params: dict | None = None, since: str = "") -> httpx.Response | None:
    """One file, or None when the source says it has not changed."""
    problem = ""
    for n in range(3):
        try:
            r = c.get(url, params=params, headers={"If-Modified-Since": since} if since else None)
        except httpx.HTTPError as e:
            problem = f"no answer ({type(e).__name__})"
        else:
            if r.status_code == 200:
                return r
            if r.status_code == 304:
                return None
            problem = f"the source answered {r.status_code}"
            if r.status_code < 500 and r.status_code != 429:
                break
        time.sleep(0.5 * 2 ** n)
    raise FeedError(f"{httpx.URL(url).host}: {problem}")


# ---------------------------------------------------------------------------------------------- reading each layout
def _sheet(blob: bytes) -> list[list]:
    try:
        return xlsx.workbook(blob, only_first=True)[0][1]
    except (xlsx.Odd, IndexError) as e:
        raise FeedError("The file could not be read as a workbook") from e


def _day(text) -> str:
    return text.isoformat()[:10] if isinstance(text, date) else datetime.strptime(str(text).strip(), "%d-%b-%Y").date().isoformat()


def read_nav(blob: bytes, ticker: str) -> list[tuple[str, float]]:
    """Daily net asset values of a fund, oldest first."""
    rows = _sheet(blob)
    head = next((i for i, r in enumerate(rows[:12]) if r and str(r[0]).strip() == "Date" and "NAV" in [str(c).strip() for c in r if c]), None)
    said = next((str(r[1]).strip() for r in rows[:8] if r and str(r[0]).strip().startswith("Ticker") and len(r) > 1), "")
    if head is None or re.sub(r"[^A-Z]", "", said.upper()) != ticker:
        raise FeedError(f"The file for {ticker} has a new layout and was not used")
    at = [str(c).strip() for c in rows[head]].index("NAV")
    out = {}
    for r in rows[head + 1:]:
        if r and r[0] and len(r) > at and r[at] is not None:
            try:
                out[_day(r[0])] = float(r[at])
            except ValueError:
                continue  # footnotes below the table
    if len(out) < 5:
        raise FeedError(f"The file for {ticker} holds no values")
    return sorted(out.items())


def read_holdings(blob: bytes) -> tuple[str, list[dict]]:
    """Holdings of a fund on a day. The closing price of each share follows from the file's own figures: the cash line gives
    dollars and weight, so weight × (dollars ÷ weight of cash) is a position's value, and that divided by the shares held is
    the price the fund used."""
    rows = _sheet(blob)
    stated = next((str(r[1]) for r in rows[:6] if r and str(r[0]).startswith("Holdings") and r[1]), "")
    head = next((i for i, r in enumerate(rows[:10]) if r and str(r[0]).strip() == "Name"), None)
    if head is None or not stated.startswith("As of "):
        raise FeedError("The holdings file has a new layout and was not used")
    names = [str(c).strip() for c in rows[head]]
    t, w, n = names.index("Ticker"), names.index("Weight"), names.index("Shares Held")
    out, cash = [], None
    for r in rows[head + 1:]:
        if not r or not r[0] or len(r) <= n or r[w] is None or r[n] is None:
            continue
        try:
            line = dict(name=str(r[0]).strip(), ticker=str(r[t] or "").strip(), weight=float(r[w]), shares=float(r[n]))
        except ValueError:
            continue
        if line["name"].upper() == "US DOLLAR":
            cash = line
        elif line["ticker"] and line["ticker"] != "-":
            out.append(line)
    base = cash["shares"] / cash["weight"] if cash and cash["weight"] and cash["shares"] > 0 else None
    for x in out:
        x["price"] = x["weight"] * base / x["shares"] if base and x["shares"] else None
    if len(out) < 5:
        raise FeedError("The holdings file holds no lines")
    return _day(stated.removeprefix("As of ")), out


def read_rates(payload: dict) -> list[tuple[str, float]]:
    return sorted((x["effectiveDate"], float(x["percentRate"])) for x in payload["refRates"] if x.get("percentRate") is not None)


def read_curve(text: str) -> dict[str, list[tuple[str, float]]]:
    out: dict[str, list[tuple[str, float]]] = {}
    for r in csv.DictReader(io.StringIO(text)):
        m, d, y = r["Date"].split("/")
        for tenor, sid in cat.TENORS.items():
            if v := (r.get(tenor) or "").strip():
                out.setdefault(sid, []).append((f"{y}-{m}-{d}", float(v)))
    return out


# ---------------------------------------------------------------------------------------------- storing
def _store(w: ws.Workspace, sid: str, points: list[tuple[str, float]], whole: bool = False) -> int:
    """Write points. ``whole`` means the file is the complete history, so it replaces what was stored."""
    with w.lock, w.session() as s:
        q = delete(ws.Point).where(ws.Point.series == sid)
        if not whole and points:
            q = q.where(ws.Point.at >= points[0][0], ws.Point.at <= points[-1][0])
        if points:
            s.execute(q)
            s.execute(insert(ws.Point), [dict(series=sid, at=d, value=v) for d, v in points])
    return len(points)


def _note(w: ws.Workspace, fid: str, status: str, message: str = "", **detail) -> None:
    with w.lock, w.session() as s:
        f = s.get(ws.Feed, fid) or ws.Feed(id=fid, detail={})
        f.checked, f.status, f.message = ws.now(), status, message[:300]
        if status == "ok":
            f.read = f.checked
            f.detail = {**(f.detail or {}), **{k: v for k, v in detail.items() if v}}
        s.add(f)


def _last(w: ws.Workspace, sid: str) -> str | None:
    with w.session() as s:
        return s.execute(select(ws.Point.at).where(ws.Point.series == sid).order_by(ws.Point.at.desc()).limit(1)).scalar_one_or_none()


def _seen(w: ws.Workspace, fid: str) -> str:
    with w.session() as s:
        f = s.get(ws.Feed, fid)
        return (f.detail or {}).get("modified", "") if f else ""


# ---------------------------------------------------------------------------------------------- one task for each file
def _fund(w, c, f) -> str:
    r = _get(c, f["url"], since=_seen(w, f["id"]) if _last(w, f["id"]) else "")
    if r is None:
        return ""
    pts = read_nav(r.content, f["ticker"])
    _store(w, f["id"], pts, whole=True)
    return r.headers.get("last-modified", "")


def _members(w, c) -> str:
    r = _get(c, f"{cat.SSGA}/holdings-daily-us-en-spy.xlsx", since=_seen(w, "members"))
    if r is None:
        return ""
    day, lines = read_holdings(r.content)
    if len(lines) < 450:
        raise FeedError(f"The holdings file lists {len(lines)} companies, fewer than the S&P 500 has; it was not used")
    sector = {}
    for f in cat.SECTORS:
        time.sleep(PAUSE)
        got = _get(c, f"{cat.SSGA}/holdings-daily-us-en-{f['id']}.xlsx")
        for x in read_holdings(got.content)[1]:
            sector[x["ticker"]] = f["id"]
    with w.lock, w.session() as s:
        s.execute(delete(ws.Holding).where(ws.Holding.at == day))
        s.execute(insert(ws.Holding), [dict(at=day, sector=sector.get(x["ticker"], ""), **x) for x in {x["ticker"]: x for x in lines}.values()])
        days = sorted(s.execute(select(ws.Holding.at).distinct()).scalars())
        if len(days) > 260:
            s.execute(delete(ws.Holding).where(ws.Holding.at < days[-260]))
    return r.headers.get("last-modified", "")


def _rate(w, c, f) -> str:
    last = _last(w, f["id"])
    start = (date.fromisoformat(last) - timedelta(days=10)).isoformat() if last else f"{SINCE}-04-02"
    r = _get(c, f["url"], {"startDate": start, "endDate": date.today().isoformat()})
    _store(w, f["id"], read_rates(r.json()))
    return ""


def _curve(w, c, year: int) -> str:
    r = _get(c, f"{cat.TREASURY}/{year}/all", {"type": "daily_treasury_yield_curve", "field_tdr_date_value": str(year), "page": "", "_format": "csv"})
    for sid, pts in read_curve(r.text).items():
        _store(w, sid, sorted(pts))
    return ""


def _fx(w, c, settings) -> str:
    f = fx.file(settings)
    r = _get(c, cat.ECB, since=_seen(w, "ecb") if f.exists() else "")
    if r is None:
        return ""
    t = fx.parse(r.content)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(r.content)
    for x in cat.FX:
        _store(w, x["id"], list(zip(*t[x["currency"]], strict=True)), whole=True)
    return r.headers.get("last-modified", "")


def _tasks(w: ws.Workspace, settings: Settings) -> dict[str, list[tuple[str, str, Callable]]]:
    """Work for each source: (feed, what to say, how to do it)."""
    years = range(SINCE, date.today().year + 1) if _last(w, "ust10y") is None else range(int(_last(w, "ust10y")[:4]), date.today().year + 1)
    return dict(
        ssga=[*[(f["id"], f"{f['label']}", lambda c, f=f: _fund(w, c, f)) for f in cat.FUNDS], ("members", "Companies of the S&P 500", lambda c: _members(w, c))],
        nyfed=[(f["id"], f["label"], lambda c, f=f: _rate(w, c, f)) for f in cat.RATES if f["provider"] == "nyfed"],
        treasury=[(f"ust{y}", f"Treasury yields of {y}", lambda c, y=y: _curve(w, c, y)) for y in years],
        ecb=[("ecb", "Exchange rates", lambda c: _fx(w, c, settings))])


def refresh(settings: Settings, only: set[str] | None = None, progress: Progress | None = None, transport: httpx.BaseTransport | None = None, pause: float = PAUSE) -> dict:
    """Read every source, in parallel between sources and one after the other within each."""
    if not settings.online:
        raise FeedError("This installation is set to stay offline (UC_ONLINE=false).")
    w = ws.open_workspace(settings)
    if not _running.acquire(blocking=only is not None):
        raise FeedError("The markets are being read already")
    try:
        work = {k: [t for t in v if only is None or t[0] in only] for k, v in _tasks(w, settings).items()}
        total, done, failed, gate = sum(map(len, work.values())), 0, {}, threading.Lock()

        def source(items) -> None:
            nonlocal done
            with client(transport) as c:
                for fid, label, run in items:
                    try:
                        modified = run(c)
                        _note(w, fid, "ok", modified=modified)
                    except FeedError as e:
                        failed[fid] = str(e)
                        _note(w, fid, "failed", str(e))
                    except (KeyError, ValueError, IndexError, OSError) as e:
                        log.warning("%s could not be read: %s", fid, e, exc_info=True)
                        failed[fid] = "The file has a new layout and was not used"
                        _note(w, fid, "failed", failed[fid])
                    with gate:
                        done += 1
                        if progress:
                            progress(label, done, total)
                    time.sleep(pause)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(source, [v for v in work.values() if v]))
        if only is None:
            w.set("markets_checked", ws.now().isoformat())
        return dict(read=total - len(failed), failed=failed, message=f"{total - len(failed)} of {total} sources read" + (f"; {len(failed)} could not be read and keep their earlier values" if failed else ""))
    finally:
        _running.release()


def due(settings: Settings, hours: float = 3) -> bool:
    """Whether it is time to look again. The sources publish once a day, so asking more often finds nothing new."""
    w = ws.open_workspace(settings)
    if not settings.online or w.get("markets_auto", "on") == "off":
        return False
    last = w.get("markets_checked")
    return not last or datetime.fromisoformat(last) < ws.now() - timedelta(hours=hours)
