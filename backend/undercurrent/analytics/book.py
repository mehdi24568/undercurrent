"""In-memory view of the canonical store as pandas frames (the analytics working set).

Two things happen while loading, and nowhere else:

* **FX.** Facility balances with a contract currency are converted at the closing rate of their period. The USD figure
  booked by the source system is kept in ``booked_commitment`` / ``booked_drawn``; the difference is a visible
  adjustment in the exposure ledger, not a silent change.
* **Group merges.** Active analyst merges are applied to every ``group_id`` column. Stored records are not rewritten,
  so reversing a merge restores the earlier state exactly.
"""

from __future__ import annotations

from dataclasses import dataclass, field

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
    fx: pd.DataFrame = field(default_factory=pd.DataFrame)
    facility_ccy: pd.DataFrame = field(default_factory=pd.DataFrame)
    instruments: pd.DataFrame = field(default_factory=pd.DataFrame)
    positions: pd.DataFrame = field(default_factory=pd.DataFrame)
    constituents: pd.DataFrame = field(default_factory=pd.DataFrame)
    guarantees: pd.DataFrame = field(default_factory=pd.DataFrame)
    pools: pd.DataFrame = field(default_factory=pd.DataFrame)
    pool_links: pd.DataFrame = field(default_factory=pd.DataFrame)
    identifiers: pd.DataFrame = field(default_factory=pd.DataFrame)
    merges: dict[int, int] = field(default_factory=dict)  # merged group id → surviving group id

    def group_name(self, gid: int) -> str:
        return str(self.groups.at[gid, "name"]) if gid in self.groups.index else f"Group {gid}"


def _df(conn: Connection, stmt) -> pd.DataFrame:
    return pd.read_sql(stmt, conn)


def fx_rate(book: Book, currency: str, period: str) -> float | None:
    if currency == "USD":
        return 1.0
    f = book.fx
    hit = f[(f["currency"] == currency) & (f["period"] == period)] if len(f) else f
    return float(hit["usd_per_unit"].iloc[0]) if len(hit) else None


def revalue_balances(balances: pd.DataFrame, facility_ccy: pd.DataFrame, fx: pd.DataFrame) -> pd.DataFrame:
    """Convert contract-currency balances at the closing rate; keep the booked USD amounts alongside."""
    b = balances.copy()
    b["booked_commitment"], b["booked_drawn"] = b["commitment"], b["drawn"]
    b["currency"], b["booked_rate"], b["closing_rate"] = "USD", 1.0, 1.0
    if not len(facility_ccy) or not len(fx):
        return b
    c = facility_ccy[["facility_id", "period", "currency", "commitment_ccy", "drawn_ccy", "booked_rate"]].merge(
        fx[["period", "currency", "usd_per_unit"]], on=["period", "currency"], how="left").rename(columns=dict(currency="ccy", booked_rate="brate"))
    m = b.merge(c, on=["facility_id", "period"], how="left")
    m.index = b.index
    has = m["ccy"].notna() & m["usd_per_unit"].notna()
    b.loc[has, "commitment"] = (m["commitment_ccy"] * m["usd_per_unit"])[has]
    b.loc[has, "drawn"] = (m["drawn_ccy"] * m["usd_per_unit"])[has]
    b.loc[has, "currency"] = m["ccy"][has]
    b.loc[has, "booked_rate"], b.loc[has, "closing_rate"] = m["brate"][has], m["usd_per_unit"][has]
    return b


def merge_map(rows: list[tuple[int, int]]) -> dict[int, int]:
    """merged → survivor, following chains (A into B, B into C gives A → C)."""
    direct = {int(m): int(s) for m, s in rows if int(m) != int(s)}
    out = {}
    for m in direct:
        s, seen = direct[m], {m}
        while s in direct and s not in seen:
            seen.add(s)
            s = direct[s]
        if s != m:
            out[m] = s
    return out


def merge_trade(trade: pd.DataFrame, mapping: dict[int, int]) -> pd.DataFrame:
    """Trade dependencies after a merge, still one record per supplier-customer pair.

    ``share`` is the part of the *supplier's* revenue that comes from the customer. If two customers are one party their
    shares of the same supplier add up (capped at 100%). If two suppliers are one party the true blended share needs
    their revenues, which are not in the file, so the larger share is kept: conservative, and stated here. A link
    between the two merged parties disappears.
    """
    if not len(trade):
        return trade
    m = lambda g: mapping.get(int(g), int(g)) if pd.notna(g) else g  # noqa: E731
    t = trade.copy()
    old_supplier = t["supplier_group_id"]
    t["customer_group_id"] = t["customer_group_id"].map(m)
    linked = t["supplier_group_id"].notna() & t["customer_group_id"].notna()
    touched = linked & t.duplicated(["supplier_group_id", "customer_group_id"], keep=False)
    if touched.any():
        t.loc[touched, "share"] = t[touched].groupby([old_supplier[touched], "customer_group_id"])["share"].transform("sum").clip(upper=1.0)
        t = t[~(touched & t.duplicated(["supplier_group_id", "customer_group_id"]))]
    t["supplier_group_id"] = t["supplier_group_id"].map(m)
    linked = t["supplier_group_id"].notna() & t["customer_group_id"].notna()
    t = t[~(linked & (t["supplier_group_id"] == t["customer_group_id"]))].sort_values("share", ascending=False, kind="stable")
    linked = t["supplier_group_id"].notna() & t["customer_group_id"].notna()
    return t[~(linked & t.duplicated(["supplier_group_id", "customer_group_id"]))].sort_index()


def apply_merges(book: Book, mapping: dict[int, int]) -> Book:
    if not mapping:
        return book
    def remap(df: pd.DataFrame, col: str) -> pd.DataFrame:
        if not len(df) or col not in df.columns:
            return df
        df = df.copy()
        df[col] = df[col].map(lambda g: mapping.get(int(g), g) if pd.notna(g) else g)
        return df
    st = book.statements
    if len(st):  # one package per group and period: the survivor's own package wins
        keep = {(int(g), p) for g, p in zip(st["group_id"], st["period"], strict=True) if int(g) not in mapping}
        drop = [int(g) in mapping and (mapping[int(g)], p) in keep for g, p in zip(st["group_id"], st["period"], strict=True)]
        book.statements = remap(st[[not d for d in drop]], "group_id")
    for name in ("entities", "facilities", "holdings", "claims", "schedules", "events", "instruments", "constituents", "pools"):
        setattr(book, name, remap(getattr(book, name), "group_id"))
    book.trade = merge_trade(book.trade, mapping)
    g = book.groups.copy()
    for m, s in mapping.items():
        if m in g.index and s in g.index:
            g.at[s, "bank_direct"] = bool(g.at[s, "bank_direct"]) or bool(g.at[m, "bank_direct"])
            g.at[s, "lookthrough"] = bool(g.at[s, "lookthrough"]) or bool(g.at[m, "lookthrough"])
            if g.at[s, "status"] != "default" and g.at[m, "status"] == "default":
                g.at[s, "status"], g.at[s, "default_period"] = "default", g.at[m, "default_period"]
            if g.at[s, "sector"] == "UNC":
                g.at[s, "sector"] = g.at[m, "sector"]
    book.groups = g.drop(index=[m for m in mapping if m in g.index])
    book.merges = dict(mapping)
    return book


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
    facility_ccy = _df(conn, select(db.FacilityCurrency))
    fx = _df(conn, select(db.FxRate))
    balances = revalue_balances(_df(conn, select(db.FacilityBalance)), facility_ccy, fx)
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
    merges = merge_map([(m, s) for m, s in conn.execute(select(db.EntityMerge.merged_group_id, db.EntityMerge.survivor_group_id).where(db.EntityMerge.status == "active")).all()])
    book = Book(as_of=as_of, periods=periods_until(as_of), groups=groups, entities=entities, statements=st,
                facilities=facilities, balances=balances, holdings=holdings, claims=claims, trade=trade,
                schedules=schedules, events=events, macro=macro, funds=funds, ours_id=ours_id, tier1_capital=tier1,
                knowledge_date=kd, fx=fx, facility_ccy=facility_ccy, instruments=_df(conn, select(db.Instrument)).set_index("id"),
                positions=_df(conn, select(db.InstrumentPosition)), constituents=_df(conn, select(db.PoolConstituent)),
                guarantees=_df(conn, select(db.Guarantee)), pools=_df(conn, select(db.CollateralPool)).set_index("id"),
                pool_links=_df(conn, select(db.CollateralLink)), identifiers=_df(conn, select(db.EntityIdentifier)))
    return apply_merges(book, merges)
