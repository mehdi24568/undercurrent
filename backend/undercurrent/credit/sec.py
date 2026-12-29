"""Reading published files from the SEC, slowly and openly.

The BDC data sets are ZIP archives of about 80 MB, of which this application needs two members of about 6 MB together.
The server supports byte ranges, so the archive index is read first and only those members are fetched. Each is checked
against the CRC the archive states.

The SEC asks automated clients to name themselves with a contact address. The declaration comes from Settings or
``SEC_USER_AGENT`` and is sent as given; without it nothing is requested.
"""

from __future__ import annotations

import re
import ssl
import struct
import threading
import time
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache

import httpx

HOST = "https://www.sec.gov"
CATALOGUE = f"{HOST}/data-research/sec-markets-data/bdc-data-sets"
README = f"{HOST}/files/bdc_readme.pdf"
FOLDERS = (f"{HOST}/files/datastandardsinnovation/data/business-development-company-bdc-data-sets",
           f"{HOST}/files/datastandardsinnovation/data/other/business-development-company-bdc-data-sets")
FIRST_SET = "2022q4"
MONTHLY_FROM = 2026  # until 2025 the sets are quarterly, from January 2026 monthly
MIN_INTERVAL = 0.25  # seconds between requests; the published ceiling is ten a second
_NAME = re.compile(r"(\d{4}(?:q[1-4]|_(?:0[1-9]|1[0-2])))_bdc\.zip")


class SourceError(Exception):
    """A source could not be read. The message is written for the person using the application."""


class NotDeclared(SourceError):
    def __init__(self) -> None:
        super().__init__("The SEC asks automated clients to identify themselves. Enter a contact in Settings, such as "
                         "\"Your organisation contact@example.org\". Until then the stored records stay as they are.")


class NotPublished(SourceError):
    """The address does not exist (yet)."""


@dataclass
class RemoteSet:
    name: str
    url: str
    size: int
    last_modified: str
    members: dict[str, tuple[int, int, int, int, int]] = field(default_factory=dict)  # method, crc, packed, size, offset


@lru_cache(maxsize=1)
def _tls() -> ssl.SSLContext:
    return ssl.create_default_context()  # the computer's own certificate store


class SecClient:
    def __init__(self, user_agent: str, transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep,
                 attempts: int = 4):
        agent = (user_agent or "").strip()
        if not agent:
            raise NotDeclared
        kw = {"transport": transport} if transport else {"verify": _tls()}
        self.http = httpx.Client(headers={"User-Agent": agent, "Accept-Encoding": "gzip, deflate"}, timeout=60, follow_redirects=False, **kw)
        self.sleep, self.attempts, self.received = sleep, attempts, 0
        self._last, self._gate = 0.0, threading.Lock()

    def close(self) -> None:
        self.http.close()

    def get(self, url: str, headers: dict | None = None) -> httpx.Response:
        """One request, spaced from the previous one, repeated with growing pauses when the server is busy."""
        if not url.startswith(("https://www.sec.gov/", "https://data.sec.gov/")):
            raise SourceError(f"Refusing to read {url}: not an SEC address")
        problem = ""
        for n in range(self.attempts):
            with self._gate:
                wait = MIN_INTERVAL - (time.monotonic() - self._last)
                if wait > 0:
                    self.sleep(wait)
                self._last = time.monotonic()
            try:
                r = self.http.get(url, headers=headers)
            except httpx.HTTPError as e:
                problem = f"no answer from {httpx.URL(url).host} ({type(e).__name__})"
            else:
                self.received += len(r.content)
                if r.status_code in (200, 206):
                    return r
                if r.status_code == 404:
                    raise NotPublished(f"{url} does not exist")
                if r.status_code == 403:
                    raise SourceError("The SEC refused this request. It does so when a client does not name a contact: check the contact in Settings.")
                if r.status_code != 429 and r.status_code < 500:
                    raise SourceError(f"The SEC answered {r.status_code} for {url}")
                problem = f"the SEC answered {r.status_code}"
                pause = r.headers.get("retry-after", "")
                if pause.isdigit():
                    self.sleep(min(int(pause), 60))
            if n + 1 < self.attempts:
                self.sleep(2.0 ** n)
        raise SourceError(f"Could not read {url} after {self.attempts} attempts: {problem}")

    # ------------------------------------------------------------------ data sets
    def describe(self, name: str, url: str) -> RemoteSet:
        """Size, date and index of an archive, from its last bytes."""
        r = self.get(url, {"Range": "bytes=-65536"})
        if r.status_code == 206:
            size, tail = int(r.headers["content-range"].split("/")[1]), r.content
        else:  # the server ignored the range and sent the whole archive
            size, tail = len(r.content), r.content
        return RemoteSet(name, url, size, r.headers.get("last-modified", ""), _index(tail, size))

    def member(self, remote: RemoteSet, name: str) -> bytes:
        """One file of the archive, checked against its stated checksum."""
        return b"".join(self.member_parts(remote, name))

    def member_parts(self, remote: RemoteSet, name: str) -> Iterator[bytes]:
        entry = next((v for k, v in remote.members.items() if k.split("/")[-1] == name), None)
        if entry is None:
            raise SourceError(f"{remote.name}: the archive has no {name}")
        method, crc, packed, size, offset = entry
        if method not in (0, 8):
            raise SourceError(f"{remote.name}: {name} uses an unknown compression method ({method})")
        r = self.get(remote.url, {"Range": f"bytes={offset}-{min(offset + 30 + 1024 + packed, remote.size) - 1}"})
        body = r.content if r.status_code == 206 else r.content[offset:]
        if body[:4] != b"PK\x03\x04":
            raise SourceError(f"{remote.name}: the archive index does not match its contents")
        n, e = struct.unpack("<HH", body[26:30])
        packed_bytes = memoryview(body)[30 + n + e:30 + n + e + packed]
        unpack = zlib.decompressobj(-15) if method == 8 else None
        total, check = 0, 0
        for i in range(0, max(len(packed_bytes), 1), 1 << 20):
            chunk = bytes(packed_bytes[i:i + (1 << 20)])
            out = unpack.decompress(chunk) if unpack else chunk
            total, check = total + len(out), zlib.crc32(out, check)
            yield out
        if unpack and (out := unpack.flush()):
            total, check = total + len(out), zlib.crc32(out, check)
            yield out
        if (total, check) != (size, crc):
            raise SourceError(f"{remote.name}: {name} arrived damaged (checksum differs)")

    def catalogue(self) -> dict[str, str]:
        """Names and addresses listed on the SEC's own page."""
        page = self.get(CATALOGUE).text
        found = {}
        for href in re.findall(r'href="([^"]+_bdc\.zip)"', page):
            if m := _NAME.search(href):
                found[m.group(1)] = str(httpx.URL(CATALOGUE).join(href))
        if not found:
            raise SourceError("The SEC's data-set page lists no archives; its layout may have changed")
        return found

    def discover(self, known: set[str], today: date) -> tuple[dict[str, str], str]:
        """Every published set that is not known yet, and how it was found.

        The SEC's page is authoritative. When it cannot be read, later names are derived from the naming pattern and
        looked up one by one, in both folders the SEC has used so far.
        """
        try:
            listed = self.catalogue()
            return {n: u for n, u in listed.items() if n not in known}, "the SEC's data-set page"
        except SourceError as e:
            reason = str(e)
        found: dict[str, str] = {}
        latest = max(known, key=order) if known else None
        for name in expected(today):
            if name in known or (latest and order(name) <= order(latest)):
                continue
            for folder in FOLDERS:
                url = f"{folder}/{name}_bdc.zip"
                try:
                    self.describe(name, url)
                except NotPublished:
                    continue
                found[name] = url
                break
        return found, f"the naming pattern of earlier sets ({reason})"


def _index(tail: bytes, size: int) -> dict[str, tuple[int, int, int, int, int]]:
    end = tail.rfind(b"PK\x05\x06")
    if end < 0:
        raise SourceError("The archive has no readable index")
    count, length, start = struct.unpack("<HII", tail[end + 10:end + 20])
    p = start - (size - len(tail))
    if p < 0:
        raise SourceError("The archive index is larger than expected")
    out = {}
    for _ in range(count):
        if tail[p:p + 4] != b"PK\x01\x02":
            raise SourceError("The archive index is damaged")
        method, _, _, crc, packed, full, n, e, c = struct.unpack("<HHHIIIHHH", tail[p + 10:p + 34])
        offset = struct.unpack("<I", tail[p + 42:p + 46])[0]
        out[tail[p + 46:p + 46 + n].decode("utf-8")] = (method, crc, packed, full, offset)
        p += 46 + n + e + c
    return out


def order(name: str) -> tuple[int, int]:
    """Position of a set in time: the last month it covers."""
    y = int(name[:4])
    return (y, int(name[5:]) * 3) if name[4] == "q" else (y, int(name[5:]))


def expected(today: date) -> list[str]:
    """Names the SEC's pattern would give to every set up to today."""
    first, last = order(FIRST_SET), (today.year, today.month)
    names = [f"{y}q{q}" for y in range(first[0], MONTHLY_FROM) for q in range(1, 5)]
    names += [f"{y}_{m:02d}" for y in range(MONTHLY_FROM, today.year + 1) for m in range(1, 13)]
    return [n for n in names if first <= order(n) <= last]


def covers(name: str) -> str:
    y, m = order(name)
    if name[4] == "q":
        return f"filings received in quarter {name[5]} of {y}"
    return f"filings received in {date(y, m, 1):%B %Y}"
