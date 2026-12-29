"""What the market screens show, computed from stored points. Every figure carries its date and its source."""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select

from .. import workspace as ws
from ..config import Settings
from . import catalogue as cat


def _points(w: ws.Workspace, ids: list[str] | None = None, since: str = "") -> dict[str, list[tuple[str, float]]]:
    q = select(ws.Point.series, ws.Point.at, ws.Point.value).order_by(ws.Point.series, ws.Point.at)
    if ids is not None:
        q = q.where(ws.Point.series.in_(ids))
    if since:
        q = q.where(ws.Point.at >= since)
    out: dict[str, list[tuple[str, float]]] = defaultdict(list)
    with w.session() as s:
        for sid, at, v in s.execute(q):
            out[sid].append((at, v))
    return out


def at_or_before(pts: list[tuple[str, float]], day: str, slack: int = 8) -> tuple[str, float] | None:
    """The value of a day, or of the last published day before it. Beyond ``slack`` days the answer is that there is none."""
    i = bisect_right(pts, (day, float("inf"))) - 1
    if i < 0 or (date.fromisoformat(day) - date.fromisoformat(pts[i][0])).days > slack:
        return None
    return pts[i]


def _change(now: float, then: tuple[str, float] | None, unit: str) -> dict | None:
    """Relative change for a price; difference in percentage points for a rate."""
    if then is None:
        return None
    return dict(since=then[0], value=now - then[1] if unit == "%" else now / then[1] - 1)


def _z(d) -> str | None:
    return None if d is None else d.isoformat() + "Z"


def overview(settings: Settings) -> dict:
    w = ws.open_workspace(settings)
    today = date.today()
    pts = _points(w, since=(today - timedelta(days=800)).isoformat())
    with w.session() as s:
        feeds = {f.id: f for f in s.execute(select(ws.Feed)).scalars()}
    out = []
    for x in cat.SERIES.values():
        p = pts.get(x["id"])
        f = feeds.get(x["id"] if x["provider"] in ("ssga", "nyfed") else "ecb" if x["provider"] == "ecb" else f"ust{today.year}")
        row = dict(id=x["id"], group=x["group"], label=x["label"], unit=x["unit"], provider=x["provider"], ticker=x.get("ticker"), tenor=x.get("tenor"), what=x["what"],
                   status=f.status if f else "never", read=_z(f.read) if f else None, message=f.message if f else "")
        if p:
            day, v = p[-1]
            d = date.fromisoformat(day)
            year = (d.replace(year=d.year - 1) if (d.month, d.day) != (2, 29) else d.replace(year=d.year - 1, day=28)).isoformat()
            row.update(at=day, value=v, late=(today - d).days > 6, change=dict(
                day=_change(v, p[-2], x["unit"]) if len(p) > 1 else None, month=_change(v, at_or_before(p, (d - timedelta(days=30)).isoformat()), x["unit"]),
                ytd=_change(v, at_or_before(p, f"{d.year - 1}-12-31"), x["unit"]), year=_change(v, at_or_before(p, year), x["unit"])), spark=[v for _, v in p[-90:]])
        out.append(row)
    checked = w.get("markets_checked")
    bad = [dict(id=f.id, message=f.message, checked=_z(f.checked), read=_z(f.read)) for f in feeds.values() if f.status == "failed"]
    return dict(groups=[dict(id=g, label=n) for g, n in cat.GROUPS], series=out, checked=checked + "Z" if checked else None, failed=bad, auto=w.get("markets_auto", "on") != "off", online=settings.online,
                providers=cat.PROVIDERS, stored=sum(len(p) for p in pts.values()))


def series(settings: Settings, ids: list[str], since: str = "") -> dict:
    """Full history of up to six series, thinned to what a screen can show."""
    ids = [i for i in ids if i in cat.SERIES][:6]
    pts = _points(ws.open_workspace(settings), ids, since)
    out = []
    for i in ids:
        p = pts.get(i, [])
        step = max(1, -(-len(p) // 2600))
        thin = p[::step] + ([p[-1]] if p and (len(p) - 1) % step else [])
        x = cat.SERIES[i]
        out.append(dict(id=i, label=x["label"], unit=x["unit"], what=x["what"], provider=x["provider"], url=x["url"], ticker=x.get("ticker"), count=len(p), points=thin))
    return dict(series=out)


def curve(settings: Settings) -> dict:
    """The Treasury yield curve on the last day, a month before and a year before."""
    pts = _points(ws.open_workspace(settings), list(cat.TENORS.values()), (date.today() - timedelta(days=420)).isoformat())
    if not pts.get("ust10y"):
        return dict(tenors=list(cat.TENORS), curves=[])
    last = pts["ust10y"][-1][0]
    d, out = date.fromisoformat(last), []
    for label, day in (("Latest", d), ("A month before", d - timedelta(days=30)), ("A year before", d - timedelta(days=365))):
        ref = at_or_before(pts["ust10y"], day.isoformat())
        if ref:
            out.append(dict(label=label, at=ref[0], values=[dict(tenor=t, value=dict(pts.get(i, [])).get(ref[0])) for t, i in cat.TENORS.items()]))
    return dict(tenors=list(cat.TENORS), curves=out)


def members(settings: Settings) -> dict:
    """The companies of the S&P 500 as the fund that follows it holds them."""
    w = ws.open_workspace(settings)
    with w.session() as s:
        days = sorted(s.execute(select(ws.Holding.at).distinct()).scalars())
        if not days:
            return dict(at=None, rows=[], sectors=[])
        now = list(s.execute(select(ws.Holding).where(ws.Holding.at == days[-1]).order_by(ws.Holding.weight.desc())).scalars())
        then = {h.ticker: h.price for h in s.execute(select(ws.Holding).where(ws.Holding.at == days[-2])).scalars()} if len(days) > 1 else {}
        f = s.get(ws.Feed, "members")
    names = {x["id"]: x["label"] for x in cat.SECTORS}
    rows = [dict(ticker=h.ticker, name=h.name, weight=h.weight / 100, price=h.price, sector=names.get(h.sector, ""), change=h.price / then[h.ticker] - 1 if h.price and then.get(h.ticker) else None) for h in now]
    sec: dict[str, list[float]] = defaultdict(lambda: [0.0, 0])
    for r in rows:
        k = r["sector"] or "Not in a sector fund"
        sec[k][0] += r["weight"]
        sec[k][1] += 1
    return dict(at=days[-1], before=days[-2] if len(days) > 1 else None, rows=rows, sectors=[dict(sector=k, weight=v[0], companies=int(v[1])) for k, v in sorted(sec.items(), key=lambda kv: -kv[1][0])],
                top10=sum(r["weight"] for r in rows[:10]), read=_z(f.read) if f else None, url=f"{cat.SSGA}/holdings-daily-us-en-spy.xlsx",
                method="The fund publishes the weight and the number of shares of each company, and its cash in dollars with the weight of that cash. Dollars divided by weight gives the value of the whole fund; "
                       "a company's weight times that value, divided by the shares held, is the closing price the fund used.")


SINCE = (("srln", "Senior loan fund"), ("jnk", "High-yield bond fund"), ("spy", "S&P 500 fund"), ("sofr", "SOFR"), ("ust5y", "Treasury, 5 years"))


def since(settings: Settings, day: str) -> dict:
    """How markets moved from a balance date until now: what a report of that date cannot contain."""
    lo = (date.fromisoformat(day) - timedelta(days=12)).isoformat()
    pts = _points(ws.open_workspace(settings), [i for i, _ in SINCE], lo)
    out = []
    for i, label in SINCE:
        p = pts.get(i, [])
        then = at_or_before(p, day) if p else None
        if then and p[-1][0] > then[0]:
            x = cat.SERIES[i]
            out.append(dict(id=i, label=label, unit=x["unit"], then=dict(at=then[0], value=then[1]), now=dict(at=p[-1][0], value=p[-1][1]), change=_change(p[-1][1], then, x["unit"])["value"], what=x["what"]))
    return dict(since=day, rows=out)
