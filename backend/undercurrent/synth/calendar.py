"""Quarter calendar and the stylised synthetic macro path.

The macro series are *synthetic*: shaped after the 2018-2026 cycle (pandemic
shock, rapid rate-hiking cycle, gradual easing) but not real observations.
"""

from __future__ import annotations

PERIODS: list[str] = [f"{y}Q{q}" for y in range(2018, 2027) for q in (1, 2, 3, 4)][:35]
T = len(PERIODS)
AS_OF = PERIODS[-1]  # 2026Q3 — the latest reporting period (quarter ending 30 Sep 2026)
# The knowledge date: what the bank has *received* by this date is in the raw extracts. Borrower packages
# and fund reports arrive weeks after quarter end, so a few 2026Q3 packages are still outstanding.
KNOWLEDGE_DATE = "2026-11-20"


def add_days(iso_date: str, days: int) -> str:
    from datetime import date, timedelta
    return (date.fromisoformat(iso_date) + timedelta(days=int(days))).isoformat()

# fmt: off
BASE_RATE = [1.6, 1.9, 2.1, 2.4, 2.4, 2.4, 1.9, 1.6, 1.2, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1,
             0.4, 1.4, 2.9, 4.1, 4.7, 5.1, 5.3, 5.3, 5.3, 5.3, 5.0, 4.5, 4.3, 4.3, 4.2, 3.9,
             3.7, 3.6, 3.5]
GDP_YOY = [2.6, 2.8, 2.9, 2.5, 2.3, 2.1, 2.2, 2.3, 0.6, -8.5, -2.5, -1.2, 1.0, 11.5, 5.0, 5.5,
           3.5, 1.8, 1.7, 0.9, 1.7, 2.4, 2.9, 3.1, 2.9, 3.0, 2.7, 2.5, 2.0, 2.1, 1.9, 1.6,
           1.4, 1.2, 1.0]
HY_SPREAD_BP = [360, 350, 330, 520, 400, 410, 400, 360, 880, 640, 520, 390, 340, 300, 300, 310,
                340, 570, 520, 480, 460, 420, 400, 340, 310, 320, 300, 290, 300, 360, 310, 300,
                320, 350, 380]
# fmt: on

assert len(BASE_RATE) == len(GDP_YOY) == len(HY_SPREAD_BP) == T


def pidx(period: str) -> int:
    return PERIODS.index(period)


def period_end(period: str) -> str:
    y, q = int(period[:4]), int(period[-1])
    month = q * 3
    day = 31 if month in (3, 12) else 30
    return f"{y}-{month:02d}-{day:02d}"


def period_of_index(i: int) -> str:
    return PERIODS[i]


def shift(period: str, k: int) -> str | None:
    i = PERIODS.index(period) + k
    return PERIODS[i] if 0 <= i < T else None


def macro_factor(t: int) -> float:
    """Composite macro condition (higher = better), roughly in [-3.5, 2]."""
    if t < 0:
        t = 0
    g = max(-2.0, min(1.5, (GDP_YOY[t] - 2.2) / 2.5))
    spread = -(HY_SPREAD_BP[t] - 400) / 400
    return g + spread


def maturity_in_force(first_year: int, period: str) -> str:
    """Maturity date as the loan system shows it at a quarter end. A loan that is still outstanding when it matures is
    taken to have been extended by three years, which is what an amend-and-extend usually does."""
    year = first_year
    while f"{year}-06-30" <= period_end(period):
        year += 3
    return f"{year}-06-30"
