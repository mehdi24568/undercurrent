"""A deliberately small JSON-RPC client: four read methods, HTTPS with verified certificates, bounded replies.

Certificates are checked against the operating system's trust store *and* the certifi bundle, so the client also works
behind a corporate or antivirus proxy that inspects TLS with a locally installed root. Verification is never disabled.
"""

from __future__ import annotations

import ipaddress
import ssl
import time
from typing import Any
from urllib.parse import urlparse

import httpx

ALLOWED_METHODS = frozenset({"eth_chainId", "eth_getBlockByNumber", "eth_call", "eth_getCode"})
MAX_REPLY_BYTES = 512_000
# function selectors: first four bytes of keccak-256 of the signature (checked in tests/test_onchain.py)
SELECTORS = {"name()": "06fdde03", "symbol()": "95d89b41", "decimals()": "313ce567", "totalSupply()": "18160ddd", "balanceOf(address)": "70a08231",
             "latestRoundData()": "feaf968c", "description()": "7284e416"}


class ChainError(RuntimeError):
    """The node could not be reached, refused the call or returned something unusable."""


def _tls() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return ctx


def check_url(url: str) -> str:
    u = urlparse(url)
    host = u.hostname or ""
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host == "localhost"
    if not host or u.username or u.password or not (u.scheme == "https" or (u.scheme == "http" and loopback)):
        raise ChainError("The node address must be an https:// URL without credentials (or a local http:// address)")
    return url


class RpcClient:
    def __init__(self, url: str, timeout: float = 15.0, transport: httpx.BaseTransport | None = None, pause: float = 1.0):
        self.url = check_url(url)
        self.host = urlparse(url).hostname or ""
        self.pause = pause
        self.calls = 0
        kw: dict[str, Any] = dict(transport=transport) if transport is not None else dict(verify=_tls())
        self._http = httpx.Client(timeout=timeout, headers={"User-Agent": "undercurrent-readonly"}, follow_redirects=False, **kw)

    def __enter__(self) -> RpcClient:
        return self

    def __exit__(self, *_exc) -> None:
        self._http.close()

    def request(self, method: str, params: list) -> Any:
        if method not in ALLOWED_METHODS:
            raise ChainError(f"Method {method} is not permitted: this client only reads")
        for attempt in range(3):
            self.calls += 1
            try:
                r = self._http.post(self.url, json=dict(jsonrpc="2.0", id=self.calls, method=method, params=params))
            except httpx.HTTPError as e:
                raise ChainError(f"{self.host} could not be reached ({type(e).__name__})") from e
            if r.status_code == 429 and attempt < 2:  # shared public endpoint: wait, never work around the limit
                time.sleep(self.pause * (attempt + 1))
                continue
            break
        if r.status_code != 200:
            raise ChainError(f"{self.host} answered HTTP {r.status_code}" + (" (rate limit reached, try again later)" if r.status_code == 429 else ""))
        if len(r.content) > MAX_REPLY_BYTES:
            raise ChainError("The reply is larger than expected")
        try:
            data = r.json()
        except ValueError as e:
            raise ChainError(f"{self.host} did not return JSON") from e
        if not isinstance(data, dict) or "error" in data or "result" not in data:
            err = data.get("error") if isinstance(data, dict) else None
            raise ChainError(f"{method} failed: {str((err or {}).get('message', 'no result'))[:160]}")
        return data["result"]

    def read(self, to: str, signature: str, block: str, argument: str = "") -> str:
        """Call a view function and return the raw hex reply."""
        out = self.request("eth_call", [dict(to=to, data=f"0x{SELECTORS[signature]}{argument}"), block])
        if not isinstance(out, str) or not out.startswith("0x"):
            raise ChainError(f"{signature} returned an unusable value")
        return out


# ------------------------------------------------------------------ ABI decoding (only the types used here)
def words(raw: str) -> list[int]:
    b = bytes.fromhex(raw[2:])
    if not b or len(b) % 32:
        raise ChainError("Reply is not a whole number of 32-byte words")
    return [int.from_bytes(b[i:i + 32], "big") for i in range(0, len(b), 32)]


def as_uint(raw: str) -> int:
    return words(raw)[0]


def as_int(v: int) -> int:
    return v - 2 ** 256 if v >= 2 ** 255 else v


def as_text(raw: str) -> str:
    b = bytes.fromhex(raw[2:])
    if len(b) < 64:
        raise ChainError("Reply is not an ABI-encoded string")
    n = int.from_bytes(b[32:64], "big")
    if n > 256 or len(b) < 64 + n:
        raise ChainError("Text reply has an implausible length")
    text = b[64:64 + n].decode("utf-8", errors="replace")
    return "".join(ch if ch.isprintable() else " " for ch in text).strip()  # contract text is untrusted


def address_word(address: str) -> str:
    return address[2:].lower().rjust(64, "0")
