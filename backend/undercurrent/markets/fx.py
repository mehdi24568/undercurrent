"""Exchange rates for bringing imported amounts to one currency: the European Central Bank's reference rates, all of them."""

from __future__ import annotations

import csv
import io
import threading
import zipfile
from bisect import bisect_right
from pathlib import Path

from ..config import Settings

_held: tuple[Path, float, dict[str, tuple[list[str], list[float]]]] | None = None
_lock = threading.Lock()


def file(settings: Settings) -> Path:
    return settings.data_dir / "markets" / "eurofxref-hist.zip"


def parse(blob: bytes) -> dict[str, tuple[list[str], list[float]]]:
    """Currency → its days, oldest first, and how many units one euro bought."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        rows = list(csv.reader(io.StringIO(z.read(z.namelist()[0]).decode("utf-8-sig"))))
    out = {}
    for j, c in enumerate(rows[0]):
        c = c.strip()
        if len(c) == 3 and c.isupper():
            got = sorted((r[0], float(r[j])) for r in rows[1:] if j < len(r) and r[j].strip() not in ("", "N/A"))
            if got:
                out[c] = ([d for d, _ in got], [v for _, v in got])
    if "USD" not in out:
        raise ValueError("the layout of the exchange-rate file has changed")
    return out


def table(settings: Settings) -> dict[str, tuple[list[str], list[float]]] | None:
    global _held
    f = file(settings)
    if not f.exists():
        return None
    with _lock:
        at = f.stat().st_mtime
        if _held is None or _held[0] != f or _held[1] != at:
            _held = (f, at, parse(f.read_bytes()))
        return _held[2]


def rate(settings: Settings, currency: str, base: str, day: str) -> tuple[float, str] | None:
    """Units of ``base`` for one unit of ``currency`` on ``day``, or on the last business day up to a week before it."""
    t = table(settings)
    if t is None and settings.online:
        from . import feeds
        feeds.refresh(settings, only={"ecb"})
        t = table(settings)
    if t is None:
        return None
    a, b = _euro(t, currency, day), _euro(t, base, day)
    return (b[0] / a[0], min(a[1], b[1])) if a and b else None


def _euro(t: dict, c: str, day: str) -> tuple[float, str] | None:
    if c == "EUR":
        return 1.0, day
    if c not in t:
        return None
    days, vals = t[c]
    i = bisect_right(days, day) - 1
    if i < 0 or (int(day[:4]) - int(days[i][:4])) * 372 + (int(day[5:7]) - int(days[i][5:7])) * 31 + int(day[8:]) - int(days[i][8:]) > 8:
        return None
    return vals[i], days[i]
