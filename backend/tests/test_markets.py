"""Market feeds against replayed files in the layout of each source. The numbers in these files are made up for the test."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import date, timedelta
from functools import lru_cache

import httpx
import openpyxl
import pytest

from undercurrent import workspace as ws
from undercurrent.config import Settings
from undercurrent.markets import catalogue as cat
from undercurrent.markets import feeds, fx, live, views

TODAY = date.today()


def days(n):
    """The last ``n`` weekdays before today, oldest first."""
    out, d = [], TODAY
    while len(out) < n:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            out.append(d)
    return out[::-1]


def book(rows) -> bytes:
    b = openpyxl.Workbook()
    for r in rows:
        b.active.append(r)
    out = io.BytesIO()
    b.save(out)
    return out.getvalue()


@lru_cache
def nav(ticker, values, mark="") -> bytes:
    rows = [["Fund Name:", "Test fund"], ["Ticker Symbol:", ticker + mark], [], ["Date", "NAV", "Shares Outstanding", "Total Net Assets"]]
    rows += [[d.strftime("%d-%b-%Y"), v, 10.0, 10 * v] for d, v in reversed(values)]
    return book([*rows, [], ["Past performance is not a reliable indicator"]])


@lru_cache
def holdings(tickers, day, cash=2_000_000.0) -> bytes:
    """A fund of one billion: each company at 100 dollars a share."""
    w = (100 - 100 * cash / 1e9) / len(tickers)
    rows = [["Fund Name:", "Test"], ["Ticker Symbol:", "SPY"], ["Holdings:", f"As of {day:%d-%b-%Y}"], [], ["Name", "Ticker", "Identifier", "SEDOL", "Weight", "Sector", "Shares Held", "Local Currency"]]
    rows += [[f"COMPANY {t}", t, "x", "y", w, "-", w / 100 * 1e9 / 100, "USD"] for t in tickers]
    return book([*rows, ["US DOLLAR", "-", "z", "-", 100 * cash / 1e9, "-", cash, "USD"], [], ["Footnote"]])


D = days(300)
TICKERS = tuple(f"T{i}" for i in range(503))


class Net:
    """Answers like the five sources."""

    def __init__(self, **over):
        self.over, self.asked = over, []

    def __call__(self, r: httpx.Request) -> httpx.Response:
        url, path = str(r.url), r.url.path
        self.asked.append(url)
        for k, v in self.over.items():
            if k in url:
                return v(r) if callable(v) else v
        if r.headers.get("if-modified-since"):
            return httpx.Response(304)
        old = {"last-modified": "Mon, 28 Dec 2026 05:00:00 GMT"}
        if "/navhist-us-en-" in path:
            t = path.split("-")[-1].removesuffix(".xlsx")
            return httpx.Response(200, content=nav(t.upper(), tuple((d, 100 + i / 10) for i, d in enumerate(D)), "®" if t == "gld" else ""), headers=old)
        if "/holdings-daily-us-en-" in path:
            t = path.split("-")[-1].removesuffix(".xlsx")
            return httpx.Response(200, content=holdings(TICKERS if t == "spy" else TICKERS[:40] if t == "xlk" else tuple(f"{t}{i}" for i in range(6)), D[-1]), headers=old)
        if "newyorkfed" in url:
            return httpx.Response(200, json={"refRates": [{"effectiveDate": d.isoformat(), "percentRate": 4 + i / 1000} for i, d in enumerate(D) if d.isoformat() >= r.url.params["startDate"]]})
        if "treasury" in url:
            y = int(path.split("/")[-2])
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(["Date", *cat.TENORS])
            for d in reversed([d for d in D if d.year == y]):
                w.writerow([f"{d:%m/%d/%Y}", *[4 + i / 10 for i in range(len(cat.TENORS))]])
            return httpx.Response(200, text=out.getvalue())
        if "ecb.europa" in url:
            text = "Date,USD,JPY,GBP,CHF,CAD,AUD,CNY,SEK,CYP,\n" + "".join(f"{d.isoformat()},1.25,150,0.8,0.95,1.5,1.6,7.5,11,N/A,\n" for d in reversed(D))
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w") as z:
                z.writestr("eurofxref-hist.csv", text)
            return httpx.Response(200, content=out.getvalue(), headers=old)
        return httpx.Response(404)


@pytest.fixture
def home(tmp_path):
    yield Settings(UC_DATA_DIR=tmp_path, UC_ONLINE=True)
    ws.close_all()
    live.forget()


def read(home, net, **kw):
    return feeds.refresh(home, transport=httpx.MockTransport(net), pause=0, **kw)


def test_every_source_is_read_and_each_figure_has_its_day(home):
    steps = []
    r = read(home, Net(), progress=lambda s, n, of: steps.append((n, of)))
    assert r["failed"] == {} and steps[-1][0] == steps[-1][1] == r["read"]
    o = views.overview(home)
    by = {x["id"]: x for x in o["series"]}
    assert set(by) == set(cat.SERIES) and all(x["at"] == D[-1].isoformat() and x["status"] == "ok" for x in by.values())
    spy = by["spy"]
    assert spy["value"] == pytest.approx(129.9) and spy["change"]["day"] == dict(since=D[-2].isoformat(), value=pytest.approx(129.9 / 129.8 - 1)) and spy["unit"] == "USD" and len(spy["spark"]) == 90
    assert by["sofr"]["change"]["day"]["value"] == pytest.approx(0.001) and by["ust10y"]["value"] == pytest.approx(4.8) and by["eurusd"]["value"] == 1.25 and by["gld"]["value"] == spy["value"]
    c = views.curve(home)
    assert [x["label"] for x in c["curves"]] == ["Latest", "A month before", "A year before"] and c["curves"][0]["values"][0] == dict(tenor="1 Mo", value=4.0)


def test_closing_prices_follow_from_the_funds_own_figures(home):
    read(home, Net())
    m = views.members(home)
    assert len(m["rows"]) == 503 and all(x["price"] == pytest.approx(100) for x in m["rows"]) and m["before"] is None and all(x["change"] is None for x in m["rows"])
    assert {s["sector"]: s["companies"] for s in m["sectors"]} == {"Technology": 40, "Not in a sector fund": 463} and sum(s["weight"] for s in m["sectors"]) == pytest.approx(0.998)


def test_prices_are_not_made_up_without_a_cash_line():
    _, lines = feeds.read_holdings(holdings(TICKERS, D[-1], cash=0.0))
    assert len(lines) == 503 and all(x["price"] is None for x in lines)


def test_a_second_reading_asks_only_for_what_is_new(home):
    read(home, Net())
    net = Net()
    r = read(home, net)
    assert r["failed"] == {} and views.overview(home)["series"][0]["value"] == pytest.approx(129.9)
    rates = [u for u in net.asked if "newyorkfed" in u]
    assert all((D[-1] - timedelta(days=10)).isoformat() in u for u in rates) and len([u for u in net.asked if "treasury" in u]) <= 2


@pytest.mark.parametrize(("answer", "said"), [
    (httpx.Response(403), "answered 403"), (httpx.Response(200, content=b"<html>moved</html>"), "could not be read as a workbook"), (httpx.Response(200, content=nav("XYZ", tuple((d, 1.0) for d in D[:9]))), "new layout"),
    (httpx.Response(200, content=book([["Ticker Symbol:", "SPY"], ["Date", "NAV"]])), "no values")])
def test_a_source_that_fails_keeps_its_values_and_says_so(home, answer, said):
    read(home, Net())
    with ws.open_workspace(home).session() as s:
        s.get(ws.Feed, "spy").detail = {}
    r = read(home, Net(**{"navhist-us-en-spy": answer}))
    assert list(r["failed"]) == ["spy"] and said in r["failed"]["spy"]
    o = views.overview(home)
    spy = next(x for x in o["series"] if x["id"] == "spy")
    assert spy["value"] == pytest.approx(129.9) and spy["status"] == "failed" and spy["read"] and [f["id"] for f in o["failed"]] == ["spy"]


def test_nothing_is_carried_across_a_gap():
    pts = [("2026-01-02", 1.0), ("2026-01-05", 2.0), ("2026-03-02", 3.0)]
    assert views.at_or_before(pts, "2026-01-04") == ("2026-01-02", 1.0) and views.at_or_before(pts, "2026-02-20") is None and views.at_or_before(pts, "2025-12-31") is None


def test_markets_since_a_balance_date(home):
    read(home, Net())
    day = D[-60].isoformat()
    by = {x["id"]: x for x in views.since(home, day)["rows"]}
    assert set(by) == {"srln", "jnk", "spy", "sofr", "ust5y"} and by["spy"]["then"]["at"] == day and by["spy"]["change"] == pytest.approx(129.9 / 124.0 - 1) and by["sofr"]["change"] == pytest.approx(0.059)
    assert views.since(home, TODAY.isoformat())["rows"] == []


def test_exchange_rates_use_the_day_or_the_last_business_day_before(home):
    read(home, Net(), only={"ecb"})
    assert fx.rate(home, "GBP", "USD", D[-1].isoformat()) == (pytest.approx(1.5625), D[-1].isoformat()) and fx.rate(home, "EUR", "USD", D[-1].isoformat())[0] == 1.25
    saturday = next(d for d in (D[-1] - timedelta(days=i) for i in range(1, 9)) if d.weekday() == 5)
    assert fx.rate(home, "USD", "EUR", saturday.isoformat()) == (pytest.approx(0.8), (saturday - timedelta(days=1)).isoformat())
    assert fx.rate(home, "CYP", "USD", D[-1].isoformat()) is None and fx.rate(home, "USD", "EUR", "1990-01-01") is None and fx.rate(home, "USD", "EUR", (D[-1] + timedelta(days=40)).isoformat()) is None


def test_offline_means_no_request_at_all(tmp_path):
    s = Settings(UC_DATA_DIR=tmp_path, UC_ONLINE=False)
    for call in (lambda: feeds.refresh(s), lambda: live.quotes(s), lambda: live.history(s, "SPYxUSD")):
        with pytest.raises(feeds.FeedError, match="offline"):
            call()
    assert feeds.due(s) is False and fx.rate(s, "GBP", "USD", "2026-01-02") is None
    ws.close_all()


def test_reading_happens_once_in_three_hours_and_can_be_switched_off(home):
    w = ws.open_workspace(home)
    assert feeds.due(home)
    w.set("markets_checked", ws.now().isoformat())
    assert not feeds.due(home) and feeds.due(home, hours=-1)
    w.set("markets_auto", "off")
    assert not feeds.due(home, hours=-1)


# ------------------------------------------------------------------------------------ live
def kraken(r: httpx.Request) -> httpx.Response:
    p = r.url.path.rsplit("/", 1)[-1]
    if p == "AssetPairs":
        return httpx.Response(200, json={"error": [], "result": {"SPYxUSD": {}, "JPMxUSD": {"status": "online"}, "OLDxUSD": {"status": "delisted"}, "JPMSPVUSD": {}}})
    if p == "OHLC":
        return httpx.Response(200, json={"error": [], "result": {"SPYxUSD": [[1798502400, "1", "2", "1", "700.5", "1", "3", 4]], "last": 1}})
    names = {"XBTUSD": "XXBTZUSD", "ETHUSD": "XETHZUSD", "EURUSD": "ZEURZUSD", "GBPUSD": "ZGBPZUSD"}
    q = {"a": ["701", "1", "1"], "b": ["700", "1", "1"], "c": ["700.5", "0.1"], "v": ["2", "3"], "p": ["699", "698"], "t": [5, 9], "l": ["690", "680"], "h": ["710", "720"], "o": "690"}
    assert ("asset_class" in r.url.params) == ("SPYxUSD" in r.url.params["pair"])
    return httpx.Response(200, json={"error": [], "result": {names.get(k, k): q for k in r.url.params["pair"].split(",") if k != "IWMxUSD"}})


def test_live_trades_are_named_for_what_they_are(home):
    net = httpx.MockTransport(kraken)
    q = live.quotes(home, net)
    by = {x["ticker"]: x for x in q["rows"]}
    spy = by["SPY"]
    assert (spy["price"], spy["open"], spy["low"], spy["high"], spy["trades"], spy["volume"]) == (700.5, 690, 680, 720, 9, 3 * 698) and spy["change"] == pytest.approx(700.5 / 690 - 1) and spy["kind"] == "token"
    assert "IWM" not in by and by["BTC"]["kind"] == "crypto" and q["at"].endswith("Z")  # what the exchange does not answer is left out, not guessed
    assert live.choose(home, ["jpm", "JPM"], net) == ["JPM"] and any(x["ticker"] == "JPM" and x["added"] for x in live.quotes(home, net)["rows"])
    for bad in ("OLD", "NOPE"):
        with pytest.raises(feeds.FeedError, match="not traded"):
            live.choose(home, [bad], net)
    assert live.history(home, "SPYxUSD", net)["points"] == [["2026-12-29T00:00:00Z", 700.5]]
    with pytest.raises(feeds.FeedError, match="not followed"):
        live.history(home, "ABCxUSD", net)


def test_an_exchange_that_does_not_answer_is_an_error_not_an_old_price(home):
    with pytest.raises(feeds.FeedError, match="could not be reached"):
        live.quotes(home, httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(feeds.FeedError, match="Unknown asset"):
        live.quotes(home, httpx.MockTransport(lambda r: httpx.Response(200, content=json.dumps({"error": ["EQuery:Unknown asset pair"]}))))
