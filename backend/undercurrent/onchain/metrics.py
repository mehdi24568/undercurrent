"""Arithmetic on public token observations. Pure functions, no network, no database.

Everything here is *calculated* from *observed* values at one block. A check compares a figure with a stated convention;
it is not a rating, a forecast or a recommendation.
"""

from __future__ import annotations

from datetime import UTC, datetime

MAX_PRICE_AGE_HOURS = 96.0  # allows for a long weekend
MAX_PRICE_GAP = 0.005
MIN_REDEMPTION_COVER = 0.05
CONVENTIONS = [
    dict(key="price_age", text=f"A published price should be at most {MAX_PRICE_AGE_HOURS:.0f} hours old, which allows for a long weekend."),
    dict(key="price_gap", text=f"Two published prices for one token should agree within {MAX_PRICE_GAP:.1%}."),
    dict(key="redemption_cover", text=f"We flag a redemption contract that could pay out less than {MIN_REDEMPTION_COVER:.0%} of the tokens on this network at once."),
]


def _ts(iso: str) -> float:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def token_metrics(token: dict, obs: dict[tuple[str, str], dict], block_time: str) -> dict:
    """``obs`` maps (address, metric) to an observation taken at one block."""
    def val(addr: str, metric: str):
        o = obs.get((addr, metric))
        return o["value"] if o else None

    supply = val(token["address"], "total_supply")
    prices = []
    for p in token["prices"]:
        v, upd = val(p["address"], "price"), val(p["address"], "price_updated_at")
        if v is not None:
            prices.append(dict(key=p["key"], label=p["label"], address=p["address"], price=v, updated_at=datetime.fromtimestamp(upd, UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if upd else None,
                               age_hours=max((_ts(block_time) - upd) / 3600, 0.0) if upd else None))
    ref = prices[0]["price"] if prices else None
    implied = supply * ref if supply is not None and ref is not None else None
    gap = max(p["price"] for p in prices) / min(p["price"] for p in prices) - 1 if len(prices) > 1 else None
    liq = val(token["liquidity"]["address"], "redemption_balance") if token["liquidity"] else None
    cover = liq / implied if liq is not None and implied else None
    checks = []

    def check(key: str, title: str, value, ok: bool | None, detail: str) -> None:
        checks.append(dict(key=key, title=title, value=value, status="unknown" if ok is None else "ok" if ok else "attention", detail=detail))

    if token["prices"]:
        ages = [p["age_hours"] for p in prices if p["age_hours"] is not None]
        check("price_age", "Age of the oldest published price", max(ages) if ages else None, max(ages) <= MAX_PRICE_AGE_HOURS if ages else None, "Block time minus the time the price contract was last updated.")
    else:
        check("price_age", "Published price", None, None, "No price contract is read for this token, so its value is unknown here.")
    if len(token["prices"]) > 1:
        check("price_gap", "Difference between published prices", gap, gap <= MAX_PRICE_GAP if gap is not None else None, "Highest price divided by lowest price, minus one. Prices updated at different times differ by accrued interest.")
    if token["liquidity"]:
        check("redemption_cover", "Share payable by the redemption contract", cover, cover >= MIN_REDEMPTION_COVER if cover is not None else None,
              f"{token['liquidity']['asset_symbol']} held by the contract divided by the value of tokens on this network. Other redemptions go through the issuer.")
    return dict(supply=supply, prices=prices, reference_price=ref, implied_value=implied, price_gap=gap, redemption_balance=liq, redemption_cover=cover, checks=checks)
