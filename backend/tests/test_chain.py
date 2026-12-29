"""Read-only ledger observation: the client's limits, decoding, metrics, storage and the cross-market view."""

from __future__ import annotations

import json

import httpx
import pytest

from undercurrent.chain import collector, metrics
from undercurrent.chain.registry import TOKENS
from undercurrent.chain.rpc import (
    ALLOWED_METHODS,
    SELECTORS,
    ChainError,
    RpcClient,
    as_int,
    as_text,
    as_uint,
    check_url,
    words,
)

SNAP = collector.recorded_snapshots()[0]


# ------------------------------------------------------------------ keccak-256, written out so the selectors can be checked without a dependency
def keccak256(data: bytes) -> bytes:
    mask = (1 << 64) - 1
    rc, r = [], 1
    for _ in range(24):
        c = 0
        for j in range(7):
            if r & 1:
                c |= 1 << ((1 << j) - 1)
            r = (r << 1) ^ (0x171 if r & 0x80 else 0)
        rc.append(c)

    def rot(x: int, n: int) -> int:
        n %= 64
        return ((x << n) | (x >> (64 - n))) & mask if n else x
    rate, st = 136, [[0] * 5 for _ in range(5)]
    p = bytearray(data) + b"\x01" + b"\x00" * ((-len(data) - 1) % rate)
    p[-1] |= 0x80
    for off in range(0, len(p), rate):
        for i in range(rate // 8):
            st[i % 5][i // 5] ^= int.from_bytes(p[off + 8 * i:off + 8 * i + 8], "little")
        for rnd in range(24):
            c = [st[x][0] ^ st[x][1] ^ st[x][2] ^ st[x][3] ^ st[x][4] for x in range(5)]
            d = [c[(x - 1) % 5] ^ rot(c[(x + 1) % 5], 1) for x in range(5)]
            st = [[st[x][y] ^ d[x] for y in range(5)] for x in range(5)]
            x, y, cur = 1, 0, st[1][0]
            for t in range(24):
                x, y = y, (2 * x + 3 * y) % 5
                cur, st[x][y] = st[x][y], rot(cur, (t + 1) * (t + 2) // 2)
            for y in range(5):
                row = [st[x][y] for x in range(5)]
                for x in range(5):
                    st[x][y] = row[x] ^ (~row[(x + 1) % 5] & mask & row[(x + 2) % 5])
            st[0][0] ^= rc[rnd]
    return b"".join(st[i % 5][i // 5].to_bytes(8, "little") for i in range(4))


def replay(calls: list[dict], override: dict | None = None) -> httpx.MockTransport:
    """Serve the recorded replies of the real node."""
    table = {json.dumps([c["method"], c["params"]], sort_keys=True): c["result"] for c in calls}

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        key = json.dumps([body["method"], body["params"]], sort_keys=True)
        res = (override or {}).get(key, table.get(key))
        if res is None:
            return httpx.Response(200, json=dict(jsonrpc="2.0", id=body["id"], error=dict(code=3, message="execution reverted")))
        return httpx.Response(200, json=dict(jsonrpc="2.0", id=body["id"], result=res))
    return httpx.MockTransport(handler)


def rpc(transport) -> RpcClient:
    return RpcClient("https://node.example", transport=transport, pause=0.0)


# ------------------------------------------------------------------ the client can only read
def test_keccak_known_vector_and_function_selectors():
    assert keccak256(b"").hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    for sig, sel in SELECTORS.items():
        assert keccak256(sig.encode())[:4].hex() == sel, sig


def test_addresses_have_valid_checksums():
    """Mixed-case addresses carry a checksum, so a mistyped character would be caught here."""
    checked = 0
    for t in TOKENS:
        for a in [t["address"], *(p["address"] for p in t["prices"])]:
            body = a[2:]
            assert len(body) == 40
            if body in (body.lower(), body.upper()):
                continue
            h = keccak256(body.lower().encode()).hex()
            assert all(ch == (ch.upper() if int(h[i], 16) >= 8 else ch.lower()) for i, ch in enumerate(body) if ch.isalpha()), a
            checked += 1
    assert checked >= 5


@pytest.mark.parametrize("method", ["eth_sendTransaction", "eth_sendRawTransaction", "eth_sign", "eth_signTransaction", "personal_sign", "eth_accounts", "eth_requestAccounts", "wallet_switchEthereumChain"])
def test_client_refuses_anything_that_is_not_a_read(method):
    calls = []
    c = rpc(httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(200, json=dict(result="0x1"))))
    with pytest.raises(ChainError, match="not permitted"):
        c.request(method, [])
    assert calls == [] and method not in ALLOWED_METHODS


@pytest.mark.parametrize("url", ["http://node.example", "ftp://node.example", "https://user:pw@node.example", "", "file:///etc/passwd"])
def test_node_address_must_be_https_without_credentials(url):
    with pytest.raises(ChainError):
        check_url(url)
    assert check_url("http://127.0.0.1:8545") and check_url("https://node.example")


def test_errors_are_reported_not_hidden():
    with pytest.raises(ChainError, match="rate limit"):
        rpc(httpx.MockTransport(lambda r: httpx.Response(429))).request("eth_chainId", [])
    with pytest.raises(ChainError, match="HTTP 503"):
        rpc(httpx.MockTransport(lambda r: httpx.Response(503))).request("eth_chainId", [])
    with pytest.raises(ChainError, match="larger than expected"):
        rpc(httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 600_000))).request("eth_chainId", [])
    with pytest.raises(ChainError, match="did not return JSON"):
        rpc(httpx.MockTransport(lambda r: httpx.Response(200, text="<html>"))).request("eth_chainId", [])

    def down(_r):
        raise httpx.ConnectError("no route")
    with pytest.raises(ChainError, match="could not be reached"):
        rpc(httpx.MockTransport(down)).request("eth_chainId", [])


def test_decoding():
    assert as_uint("0x" + "0" * 62 + "2a") == 42
    assert as_int(2 ** 256 - 5) == -5 and as_int(7) == 7
    text = "0x" + (32).to_bytes(32, "big").hex() + (4).to_bytes(32, "big").hex() + b"USTB".ljust(32, b"\0").hex()
    assert as_text(text) == "USTB"
    with pytest.raises(ChainError):
        words("0x")
    with pytest.raises(ChainError):
        as_text("0x" + (32).to_bytes(32, "big").hex() + (10 ** 6).to_bytes(32, "big").hex())


# ------------------------------------------------------------------ collecting, replaying a recorded real session
def test_recorded_session_replays_to_the_same_values():
    out = collector.collect(rpc(replay(SNAP["raw_calls"])))
    assert out["block"] == SNAP["block"] and out["problems"] == []
    assert out["observations"] == SNAP["observations"]
    methods = {c["method"] for c in SNAP["raw_calls"]}
    assert methods <= ALLOWED_METHODS
    tags = {c["params"][-1] for c in SNAP["raw_calls"] if c["method"] == "eth_call"}
    assert tags == {hex(SNAP["block"]["number"])}, "every value must come from the same block"


def test_wrong_network_and_wrong_contract_are_rejected():
    k = json.dumps(["eth_chainId", []])
    with pytest.raises(ChainError, match="serves chain 137"):
        collector.collect(rpc(replay(SNAP["raw_calls"], {k: "0x89"})))
    usdc = next(t for t in TOKENS if t["key"] == "USDC")
    block = hex(SNAP["block"]["number"])
    k = json.dumps(["eth_call", [dict(to=usdc["address"], data="0x313ce567"), block]], sort_keys=True)
    out = collector.collect(rpc(replay(SNAP["raw_calls"], {k: "0x" + (18).to_bytes(32, "big").hex()})))
    assert any(p["item"] == "USDC" and "supply not used" in p["error"] for p in out["problems"])
    assert not any(o["address"] == usdc["address"] and o["metric"] == "total_supply" for o in out["observations"])


# ------------------------------------------------------------------ metrics by hand
def test_token_metrics_by_hand():
    tok = dict(address="T", prices=[dict(key="a", address="P1", label="A"), dict(key="b", address="P2", label="B")], liquidity=dict(address="L", asset_symbol="USDC"))
    t0 = 1_800_000_000
    obs = {("T", "total_supply"): dict(value=1000.0), ("P1", "price"): dict(value=10.0), ("P1", "price_updated_at"): dict(value=t0 - 3600.0), ("P2", "price"): dict(value=10.2),
           ("P2", "price_updated_at"): dict(value=t0 - 200 * 3600.0), ("L", "redemption_balance"): dict(value=250.0)}
    m = metrics.token_metrics(tok, obs, "2027-01-15T08:00:00Z")
    assert m["implied_value"] == pytest.approx(10_000) and m["price_gap"] == pytest.approx(0.02) and m["redemption_cover"] == pytest.approx(0.025)
    assert [round(p["age_hours"]) for p in m["prices"]] == [1, 200]
    assert {c["key"]: c["status"] for c in m["checks"]} == dict(price_age="attention", price_gap="attention", redemption_cover="attention")


def test_missing_price_stays_unknown():
    tok = dict(address="T", prices=[], liquidity=None)
    m = metrics.token_metrics(tok, {("T", "total_supply"): dict(value=5.0)}, "2027-01-15T08:00:00Z")
    assert m["supply"] == 5.0 and m["implied_value"] is None and m["checks"][0]["status"] == "unknown"


# ------------------------------------------------------------------ through the application
def test_the_recorded_reading_is_shown_offline_and_called_recorded(web):
    d = web.get("/api/markets/onchain").json()
    assert d["recorded"] and d["block"]["number"] == collector.recorded_snapshots()[-1]["block"]["number"] and {t["symbol"] for t in d["tokens"]} == {t["symbol"] for t in TOKENS}
    assert all(t["supply"] is None or t["supply"] > 0 for t in d["tokens"])


def test_a_live_reading_is_started_by_the_person_and_replaces_the_recorded_one(web, monkeypatch):
    from undercurrent import workspace
    from undercurrent.api import deps, routes_markets
    from undercurrent.config import Settings, get_settings
    assert web.post("/api/markets/onchain").status_code == 409  # offline
    on = Settings(UC_DATA_DIR=get_settings().data_dir, UC_ONLINE=True)
    web.app.dependency_overrides[deps.settings_dep] = lambda: on
    try:
        assert web.post("/api/markets/onchain", headers={"X-Undercurrent": ""}).status_code == 403
        monkeypatch.setattr(routes_markets, "RpcClient", lambda url, timeout: rpc(httpx.MockTransport(lambda r: httpx.Response(500))))
        r = web.post("/api/markets/onchain")
        assert r.status_code == 502 and "earlier reading is kept" in r.json()["detail"] and web.get("/api/markets/onchain").json()["recorded"]
        monkeypatch.setattr(routes_markets, "RpcClient", lambda url, timeout: rpc(replay(SNAP["raw_calls"])))
        r = web.post("/api/markets/onchain")
        assert r.status_code == 200 and not r.json()["recorded"] and r.json()["block"]["number"] == SNAP["block"]["number"]
    finally:
        web.app.dependency_overrides.clear()
        workspace.open_workspace(on).set("onchain", "")


def test_the_test_suite_cannot_reach_the_internet():
    with RpcClient("https://ethereum-rpc.publicnode.com", timeout=5) as node, pytest.raises(ChainError, match="could not be reached"):
        node.request("eth_chainId", [])
