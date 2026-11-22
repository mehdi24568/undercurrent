"""In-memory view of the canonical store as pandas frames (the analytics working set)."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from sqlalchemy import select
from sqlalchemy.engine import Connection

from .. import db

PERIODS = [f"{y}Q{q}" for y in range(2018, 2027) for q in (1, 2, 3, 4)]


def periods_until(as_of: str) -> list[str]:
    return [p for p in PERIODS if p <= as_of]


def shift_period(p: str, k: int) -> str:
    y, q = int(p[:4]), int(p[-1])
    n = y * 4 + (q - 1) + k
    return f"{n // 4}Q{n % 4 + 1}"


def period_end(p: str) -> str:
    y, q = int(p[:4]), int(p[-1])
    month = q * 3
    return f"{y}-{month:02d}-{31 if month in (3, 12) else 30}"


def add_days(iso_date: str, days: int) -> str:
    from datetime import date, timedelta
    return (date.fromisoformat(iso_date) + timedelta(days=int(days))).isoformat()


@dataclass
class Book:
    as_of: str
    periods: list[str]
    groups: pd.DataFrame
    entities: pd.DataFrame
    statements: pd.DataFrame
    facilities: pd.DataFrame
    balances: pd.DataFrame
    holdings: pd.DataFrame
    claims: pd.DataFrame
    trade: pd.DataFrame
    schedules: pd.DataFrame
    events: pd.DataFrame
    macro: pd.DataFrame
    funds: pd.DataFrame
    ours_id: int
    tier1_capital: float
    knowledge_date: str = ""  # recorded-time cut-off: latest of the extract date and any later upload

    def group_name(self, gid: int) -> str:
        return str(self.groups.at[gid, "name"]) if gid in self.groups.index else f"Group {gid}"


def _df(conn: Connection, stmt) -> pd.DataFrame:
    return pd.read_sql(stmt, conn)


def load_book(conn: Connection) -> Book:
    info = dict(conn.execute(select(db.SchemaInfo.key, db.SchemaInfo.value)).all())
    as_of = info.get("as_of", "2026Q3")
    tier1 = float(info.get("tier1_capital_usd_m", "3000"))
    groups = _df(conn, select(db.ObligorGroup)).set_index("id")
    entities = _df(conn, select(db.Entity)).set_index("id")
    st = _df(conn, select(db.FinancialStatement))
    if len(st):
        vals = pd.json_normalize(st["values"].tolist())
        vals.index = st.index
        st = pd.concat([st.drop(columns=["values", "mapping"]), vals], axis=1)
        for c in db.FIN_ITEMS:
            if c not in st.columns:
                st[c] = float("nan")
    facilities = _df(conn, select(db.Facility)).set_index("id")
    balances = _df(conn, select(db.FacilityBalance))
    holdings = _df(conn, select(db.Holding))
    claims = _df(conn, select(db.CollateralClaim))
    trade = _df(conn, select(db.TradeLink))
    schedules = _df(conn, select(db.DebtScheduleLine))
    events = _df(conn, select(db.CreditEvent))
    macro = _df(conn, select(db.Macro)).set_index("period")
    ours_id = int(entities.index[entities["is_ours"]][0])
    fund_rows = []
    bl = facilities[facilities["fund_entity_id"].notna()]
    for eid, e in entities[entities["kind"] == "fund"].iterrows():
        f = bl[bl["fund_entity_id"] == eid]
        attrs = f["attributes"].iloc[0] if len(f) else {}
        fund_rows.append(dict(entity_id=eid, name=e["name"], manager=(e["attributes"] or {}).get("manager", ""),
                              financed=bool((e["attributes"] or {}).get("financed_by_us")), bl_facility_id=int(f.index[0]) if len(f) else None,
                              advance_rate=float(attrs.get("advance_rate", 0.0)) if attrs else 0.0,
                              bank_share=float(attrs.get("bank_share_of_senior", 0.0)) if attrs else 0.0))
    funds = pd.DataFrame(fund_rows).set_index("entity_id")
    kd = info.get("knowledge_date") or period_end(as_of)
    if len(st) and "received_date" in st.columns:
        latest = st["received_date"].dropna()
        if len(latest) and str(latest.max()) > kd:
            kd = str(latest.max())
    return Book(as_of=as_of, periods=periods_until(as_of), groups=groups, entities=entities, statements=st,
                facilities=facilities, balances=balances, holdings=holdings, claims=claims, trade=trade,
                schedules=schedules, events=events, macro=macro, funds=funds, ours_id=ours_id, tier1_capital=tier1,
                knowledge_date=kd)
