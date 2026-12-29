"""Prices traded at this moment, asked from a public exchange and kept for a few seconds only.

A tokenised share is a token backed by the share and traded around the clock on weekdays. Its price follows the share but is not
the share's price on its home exchange, so it is always named for what it is.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime

import httpx

from .. import workspace as ws
from ..config import Settings
from . import catalogue as cat
from .feeds import FeedError, client

KEEP = 4.0  # seconds an answer is reused, however many windows are open
_held: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()
_http: httpx.Client | None = None


def _ask(path: str, params: dict, keep: float, transport: httpx.BaseTransport | None = None) -> dict:
    global _http
    key = path + "?" + "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    with _lock:
        got = _held.get(key)
        if got and time.monotonic() - got[0] < keep:
            return got[1]
        if _http is None or transport:
            _http = client(transport)
        try:
            r = _http.get(f"{cat.KRAKEN}/{path}", params=params, timeout=12)
            r.raise_for_status()
            body = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise FeedError("Kraken could not be reached") from e
        if body.get("error") and not body.get("result"):
            raise FeedError("Kraken answered: " + "; ".join(map(str, body["error"]))[:160])
        _held[key] = (time.monotonic(), body["result"])
        while len(_held) > 60:
            _held.pop(next(iter(_held)))
        return body["result"]


def forget() -> None:
    global _http
    with _lock:
        _held.clear()
        _http = None


def pairs(transport=None) -> dict[str, dict]:
    """Every tokenised share the exchange lists, by ticker."""
    got = _ask("AssetPairs", {"aclass_base": "tokenized_asset"}, 6 * 3600, transport)
    out = {}
    for k, v in got.items():
        if k.endswith("xUSD") and v.get("status", "online") == "online":
            out[k[:-4]] = dict(pair=k, ticker=k[:-4], label=k[:-4], kind="token")
    return out


def chosen(settings: Settings) -> list[str]:
    return [x for x in ws.open_workspace(settings).get("watch").split(",") if x]


def choose(settings: Settings, tickers: list[str], transport=None) -> list[str]:
    known = pairs(transport)
    want = list(dict.fromkeys(t.strip().upper() for t in tickers))[:24]
    bad = [t for t in want if t not in known]
    if bad:
        raise FeedError(f"{', '.join(bad[:5])}: not traded as a token on Kraken")
    ws.open_workspace(settings).set("watch", ",".join(want))
    return want


def quotes(settings: Settings, transport=None) -> dict:
    """Last trades of the standard list and of what the person added."""
    if not settings.online:
        raise FeedError("This installation is set to stay offline (UC_ONLINE=false).")
    items = list(cat.LIVE)
    have = {x["ticker"] for x in items}
    items += [dict(pair=f"{t}xUSD", label=t, ticker=t, kind="token", added=True) for t in chosen(settings) if t not in have]
    out = []
    for token in (True, False):
        group = [x for x in items if (x["kind"] == "token") == token]
        params = {"pair": ",".join(x["pair"] for x in group)} | ({"asset_class": "tokenized_asset"} if token else {})
        got = _ask("Ticker", params, KEEP, transport)
        for x in group:
            q = got.get(x.get("answer", x["pair"]))
            if not q:
                continue
            last, start = float(q["c"][0]), float(q["o"])
            out.append(dict(id=x["pair"], ticker=x["ticker"], label=x["label"], kind=x["kind"], nav=x.get("nav"), added=x.get("added", False), price=last, open=start, change=last / start - 1 if start else None, bid=float(q["b"][0]), ask=float(q["a"][0]),
                            low=float(q["l"][1]), high=float(q["h"][1]), trades=int(q["t"][1]), volume=float(q["v"][1]) * float(q["p"][1])))
    return dict(at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), rows=out, provider=cat.PROVIDERS["kraken"], note="Change since 00:00 UTC. High, low, trades and turnover are for the last 24 hours.")


def history(settings: Settings, pair: str, transport=None) -> dict:
    """Hourly prices of the last thirty days."""
    if not settings.online:
        raise FeedError("This installation is set to stay offline (UC_ONLINE=false).")
    x = next((x for x in cat.LIVE if x["pair"] == pair), None) or (dict(pair=pair, kind="token", label=pair[:-4]) if pair.endswith("xUSD") and pair[:-4] in pairs(transport) else None)
    if x is None:
        raise FeedError("This price is not followed here")
    got = _ask("OHLC", {"pair": pair, "interval": 60} | ({"asset_class": "tokenized_asset"} if x["kind"] == "token" else {}), 60, transport)
    rows = next((v for k, v in got.items() if k != "last"), [])
    return dict(id=pair, label=x["label"], points=[[datetime.fromtimestamp(r[0], UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), float(r[4])] for r in rows])
