"""Build ``credit/bundled/lenders.zip``: the latest report of every lender in the SEC's BDC data sets, up to one month.

Usage:  SEC_USER_AGENT="Your organisation contact@example.org" python scripts/build_library.py 2026_11

It reads about 10 MB from the SEC and takes a few minutes. The application runs the same code when a person asks for a newer
month, so the file that ships and one built on a user's computer are made the same way.
"""

from __future__ import annotations

import os
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from undercurrent.credit import library, service  # noqa: E402
from undercurrent.credit.sec import SecClient, order  # noqa: E402


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 1
    last, t0 = sys.argv[1], time.time()
    client = SecClient(os.environ.get("SEC_USER_AGENT", ""))
    urls, _ = client.discover(set(), date(*order(last), 1))
    sets = {n: u for n, u in urls.items() if order(n) <= order(last)}
    if last not in sets:
        print(f"{last} is not published")
        return 1
    blob = service.make_library(client, sets, lambda step, done, of: print(f"  {time.time() - t0:5.0f} s  {step}", flush=True))
    library.LIBRARY.write_bytes(blob)
    library.forget()
    rows = library.index()["lenders"]
    print(f"{len(rows)} lenders, {sum(r['positions'] for r in rows)} positions, {len(library.borrowers())} borrower lines, {len(blob) / 1e6:.1f} MB, {time.time() - t0:.0f} s")
    print(Counter(r["status"] for r in rows), Counter(r["dataset"] for r in rows), Counter(r["period"] for r in rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
