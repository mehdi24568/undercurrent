"""Which market figures are read, where from, and what each one is.

An index level is licensed data; the value of a fund that follows the index is published every day by the fund itself. So the
fund's net asset value per share is what is shown, and it is called that. Distributions are not added back.
"""

from __future__ import annotations

SSGA = "https://www.ssga.com/library-content/products/fund-data/etfs/us"
NYFED = "https://markets.newyorkfed.org/api/rates"
TREASURY = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv"
ECB = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
KRAKEN = "https://api.kraken.com/0/public"

PROVIDERS = {
    "ssga": dict(name="State Street Global Advisors", page="https://www.ssga.com/us/en/intermediary/fund-finder", what="Net asset value of each fund per share, published once each trading day; and the holdings of the S&P 500 fund and the sector funds"),
    "nyfed": dict(name="Federal Reserve Bank of New York", page="https://www.newyorkfed.org/markets/reference-rates/sofr", what="SOFR and the effective federal funds rate, published each business day for the day before"),
    "treasury": dict(name="U.S. Department of the Treasury", page="https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve", what="Par yields of Treasury securities, published each business day"),
    "ecb": dict(name="European Central Bank", page="https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html", what="Euro reference exchange rates, published each business day around 16:00 CET"),
    "kraken": dict(name="Kraken", page="https://docs.kraken.com/api/docs/rest-api/get-ticker-information", what="Last trades on the exchange, at the moment of asking"),
    "ethereum": dict(name="Ethereum mainnet", page="https://ethereum.org", what="Supply and price contracts of tokenised Treasury funds, read at one finalized block"),
}

GROUPS = [("equities", "Share markets"), ("sectors", "S&P 500 by sector"), ("credit", "Loans and bonds"), ("rates", "Interest rates"), ("fx", "Exchange rates")]


def _fund(ticker: str, group: str, label: str, follows: str) -> dict:
    return dict(id=ticker, group=group, label=label, unit="USD", provider="ssga", ticker=ticker.upper(), follows=follows, url=f"{SSGA}/navhist-us-en-{ticker}.xlsx",
                what=f"Net asset value per share of the fund {ticker.upper()}, which follows {follows}. Not the index level; distributions are not added back.")


FUNDS = [
    _fund("spy", "equities", "S&P 500", "the S&P 500, large companies listed in the United States"),
    _fund("dia", "equities", "Dow Jones Industrial Average", "the Dow Jones Industrial Average"),
    _fund("mdy", "equities", "S&P MidCap 400", "the S&P MidCap 400"),
    _fund("spsm", "equities", "S&P SmallCap 600", "the S&P SmallCap 600"),
    _fund("spdw", "equities", "Developed markets outside the U.S.", "the S&P Developed Ex-U.S. BMI"),
    _fund("spem", "equities", "Emerging markets", "the S&P Emerging BMI"),
    _fund("fez", "equities", "Euro area, 50 largest", "the EURO STOXX 50"),
    _fund("gld", "equities", "Gold", "the price of gold bullion"),
    _fund("xlk", "sectors", "Technology", "the technology companies of the S&P 500"),
    _fund("xlf", "sectors", "Financials", "the financial companies of the S&P 500"),
    _fund("xlc", "sectors", "Communication services", "the communication companies of the S&P 500"),
    _fund("xly", "sectors", "Consumer discretionary", "the consumer discretionary companies of the S&P 500"),
    _fund("xlv", "sectors", "Health care", "the health care companies of the S&P 500"),
    _fund("xli", "sectors", "Industrials", "the industrial companies of the S&P 500"),
    _fund("xlp", "sectors", "Consumer staples", "the consumer staples companies of the S&P 500"),
    _fund("xle", "sectors", "Energy", "the energy companies of the S&P 500"),
    _fund("xlu", "sectors", "Utilities", "the utilities of the S&P 500"),
    _fund("xlb", "sectors", "Materials", "the materials companies of the S&P 500"),
    _fund("xlre", "sectors", "Real estate", "the real estate companies of the S&P 500"),
    _fund("srln", "credit", "U.S. senior loans", "first lien loans to companies, managed by Blackstone Credit"),
    _fund("jnk", "credit", "U.S. high-yield bonds", "the Bloomberg High Yield Very Liquid index"),
    _fund("spbo", "credit", "U.S. corporate bonds", "the Bloomberg U.S. Corporate index"),
    _fund("spib", "credit", "Corporate bonds, 1 to 10 years", "the Bloomberg Intermediate U.S. Corporate index"),
    _fund("spab", "credit", "U.S. aggregate bonds", "the Bloomberg U.S. Aggregate index"),
    _fund("sptl", "credit", "Long-term Treasuries", "the Bloomberg Long U.S. Treasury index"),
    _fund("bil", "credit", "Treasury bills, 1 to 3 months", "the Bloomberg 1-3 Month U.S. Treasury Bill index"),
]
SECTORS = [f for f in FUNDS if f["group"] == "sectors"]

TENORS = {"1 Mo": "ust1m", "3 Mo": "ust3m", "6 Mo": "ust6m", "1 Yr": "ust1y", "2 Yr": "ust2y", "3 Yr": "ust3y", "5 Yr": "ust5y", "7 Yr": "ust7y", "10 Yr": "ust10y", "20 Yr": "ust20y", "30 Yr": "ust30y"}
RATES = [
    dict(id="sofr", group="rates", label="SOFR", unit="%", provider="nyfed", url=f"{NYFED}/secured/sofr/search.json", what="Secured Overnight Financing Rate: the base of most floating-rate loans in U.S. dollars."),
    dict(id="effr", group="rates", label="Federal funds rate", unit="%", provider="nyfed", url=f"{NYFED}/unsecured/effr/search.json", what="Effective federal funds rate: the volume-weighted median of overnight unsecured lending between banks."),
    *[dict(id=i, group="rates", label=f"Treasury, {t.replace('Mo', 'month').replace('Yr', 'year')}{'s' if not t.startswith('1 ') else ''}", unit="%", provider="treasury", url=TREASURY, tenor=t, what="Par yield of U.S. Treasury securities of this maturity.") for t, i in TENORS.items()],
]
CURRENCIES = {"USD": "U.S. dollar", "GBP": "Pound sterling", "JPY": "Japanese yen", "CHF": "Swiss franc", "CAD": "Canadian dollar", "AUD": "Australian dollar", "CNY": "Chinese yuan", "SEK": "Swedish krona"}
FX = [dict(id=f"eur{c.lower()}", group="fx", label=f"{n} per euro", unit=c, provider="ecb", url=ECB, currency=c, what=f"Euro reference rate: how many {c} one euro buys.") for c, n in CURRENCIES.items()]
SERIES = {x["id"]: x for x in [*FUNDS, *RATES, *FX]}

# traded now. ``class`` is the exchange's own: a tokenised share is a token backed by the share, with a price of its own
LIVE = [
    dict(pair="SPYxUSD", label="S&P 500 fund", ticker="SPY", kind="token", nav="spy"), dict(pair="QQQxUSD", label="Nasdaq-100 fund", ticker="QQQ", kind="token"), dict(pair="IWMxUSD", label="Russell 2000 fund", ticker="IWM", kind="token"),
    dict(pair="GLDxUSD", label="Gold fund", ticker="GLD", kind="token", nav="gld"), dict(pair="NVDAxUSD", label="Nvidia", ticker="NVDA", kind="token"), dict(pair="AAPLxUSD", label="Apple", ticker="AAPL", kind="token"),
    dict(pair="MSFTxUSD", label="Microsoft", ticker="MSFT", kind="token"), dict(pair="TSLAxUSD", label="Tesla", ticker="TSLA", kind="token"),
    dict(pair="XBTUSD", answer="XXBTZUSD", label="Bitcoin", ticker="BTC", kind="crypto"), dict(pair="ETHUSD", answer="XETHZUSD", label="Ether", ticker="ETH", kind="crypto"),
    dict(pair="EURUSD", answer="ZEURZUSD", label="Euro in U.S. dollars", ticker="EUR", kind="fx"), dict(pair="GBPUSD", answer="ZGBPZUSD", label="Pound in U.S. dollars", ticker="GBP", kind="fx"),
]
