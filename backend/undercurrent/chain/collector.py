"""Read the registered contracts at one finalized block and return a self-describing snapshot.

A finalized block is used because it will not be reorganised, and one block number is used for every call so the values
belong together. Each value keeps its raw reply, the function that was called and the block it was read at.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from .registry import NETWORK, TOKENS
from .rpc import ChainError, RpcClient, address_word, as_int, as_text, as_uint, words

SNAPSHOT_DIR = Path(__file__).resolve().parent / "snapshots"


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def collect(client: RpcClient) -> dict:
    chain = client.request("eth_chainId", [])
    if int(chain, 16) != NETWORK["chain_id"]:
        raise ChainError(f"The node serves chain {int(chain, 16)}, not {NETWORK['label']}")
    head = client.request("eth_getBlockByNumber", ["finalized", False])
    number, block = head["number"], dict(number=int(head["number"], 16), hash=head["hash"], time=_iso(int(head["timestamp"], 16)))
    obs: list[dict] = []
    problems: list[dict] = []

    def add(address: str, metric: str, raw: str, value, unit: str, call: str) -> None:
        obs.append(dict(address=address, metric=metric, value_raw=raw, value=value, unit=unit, method=call))

    def attempt(what: str, fn) -> None:
        try:
            fn()
        except (ChainError, ValueError, IndexError) as e:
            problems.append(dict(item=what, error=str(e)[:200]))

    for t in TOKENS:
        a = t["address"]

        def token(t=t, a=a) -> None:
            name, symbol, dec = client.read(a, "name()", number), client.read(a, "symbol()", number), client.read(a, "decimals()", number)
            add(a, "name", as_text(name), None, "", "name()")
            add(a, "symbol", as_text(symbol), None, "", "symbol()")
            d = as_uint(dec)
            add(a, "decimals", str(d), float(d), "", "decimals()")
            if as_text(symbol) != t["symbol"] or d != t["decimals"]:
                raise ChainError(f"Contract reports {as_text(symbol)} with {d} decimals, the registry expects {t['symbol']} with {t['decimals']}: supply not used")
            sup = as_uint(client.read(a, "totalSupply()", number))
            add(a, "total_supply", str(sup), sup / 10 ** d, t["symbol"], "totalSupply()")
        attempt(t["key"], token)
        for p in t["prices"]:
            def price(p=p, t=t) -> None:
                d = as_uint(client.read(p["address"], "decimals()", number))
                w = words(client.read(p["address"], "latestRoundData()", number))
                answer, updated = as_int(w[1]), w[3]
                if answer <= 0 or d > 36 or updated <= 0:
                    raise ChainError("The price contract returned an unusable answer")
                add(p["address"], "price", str(answer), answer / 10 ** d, f"USD per {t['symbol']}", "latestRoundData()")
                add(p["address"], "price_updated_at", str(updated), float(updated), "unix time", "latestRoundData()")
            attempt(f"{t['key']} {p['label']}", price)
        if t["liquidity"]:
            def liquidity(q=t["liquidity"]) -> None:
                bal = as_uint(client.read(q["asset"], "balanceOf(address)", number, address_word(q["address"])))
                add(q["address"], "redemption_balance", str(bal), bal / 10 ** q["asset_decimals"], q["asset_symbol"], f"balanceOf({q['address']}) on {q['asset_symbol']}")
            attempt(f"{t['key']} redemption balance", liquidity)
    if not obs:
        raise ChainError("No contract could be read")
    return dict(network=NETWORK["key"], chain_id=NETWORK["chain_id"], endpoint=client.host, block=block, collected_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), calls=client.calls,
                observations=obs, problems=problems)


def recorded_snapshots() -> list[dict]:
    """Snapshots shipped with the product: real replies recorded on the stated date, for use without a network."""
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(SNAPSHOT_DIR.glob("*.json"))]
