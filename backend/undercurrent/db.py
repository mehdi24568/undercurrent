"""Database engine, session factory and ORM models (SQLAlchemy 2.0).

SQLite is the zero-configuration default; PostgreSQL works by setting DATABASE_URL
(see docker-compose.yml). The schema is created with ``create_all`` and versioned
through the ``schema_info`` table; ``migrate()`` applies additive changes to an existing
database in place, so user work survives an upgrade (see docs/ARCHITECTURE.md).

Time is bitemporal where it matters: ``period`` / ``period_end`` are *effective* time
(what the figure describes); ``received_date`` / ``report_date`` / ``filed_date`` are
*recorded* time (when the bank had it). The ``knowledge_date`` in ``schema_info`` is the
cut-off of the current extract.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    create_engine,
    event,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .config import get_settings

SCHEMA_VERSION = 3


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


# ----------------------------------------------------------------- reference & provenance
class SchemaInfo(Base):
    __tablename__ = "schema_info"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class SourceDocument(Base):
    __tablename__ = "source_document"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_type: Mapped[str] = mapped_column(String(48), index=True)
    path: Mapped[str] = mapped_column(String(400))
    sha256: Mapped[str] = mapped_column(String(64))
    rows: Mapped[int] = mapped_column(Integer, default=0)
    description: Mapped[str] = mapped_column(Text, default="")
    synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ObligorGroup(Base):
    __tablename__ = "obligor_group"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    top_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entity.id", use_alter=True, name="fk_group_top_entity"), nullable=True)
    sector: Mapped[str] = mapped_column(String(64), default="Unclassified", index=True)
    country: Mapped[str] = mapped_column(String(8), default="")
    sponsor_id: Mapped[int | None] = mapped_column(ForeignKey("entity.id", use_alter=True, name="fk_group_sponsor"), nullable=True)
    bank_direct: Mapped[bool] = mapped_column(Boolean, default=False)
    lookthrough: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(24), default="performing")
    default_period: Mapped[str | None] = mapped_column(String(8), nullable=True)
    obligor_ids: Mapped[list] = mapped_column(JSON, default=list)


class Entity(Base):
    __tablename__ = "entity"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ref: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    legal_form: Mapped[str] = mapped_column(String(32), default="")
    kind: Mapped[str] = mapped_column(String(24), index=True)
    country: Mapped[str] = mapped_column(String(8), default="")
    city: Mapped[str] = mapped_column(String(64), default="")
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("entity.id"), nullable=True)
    ownership_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("obligor_group.id"), nullable=True, index=True)
    is_ours: Mapped[bool] = mapped_column(Boolean, default=False)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_document.id"), nullable=True)


class Alias(Base):
    """A raw name as recorded by some source, and how it was resolved."""

    __tablename__ = "alias"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_type: Mapped[str] = mapped_column(String(48), index=True)
    raw_name: Mapped[str] = mapped_column(String(300), index=True)
    country: Mapped[str] = mapped_column(String(8), default="")
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entity.id"), nullable=True, index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    method: Mapped[str] = mapped_column(String(24), default="model")
    status: Mapped[str] = mapped_column(String(16), default="auto", index=True)
    candidates: Mapped[list] = mapped_column(JSON, default=list)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ----------------------------------------------------------------- exposures
class Facility(Base):
    __tablename__ = "facility"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_ref: Mapped[str] = mapped_column(String(48), unique=True, index=True)
    lender_entity_id: Mapped[int] = mapped_column(ForeignKey("entity.id"))
    borrower_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entity.id"), nullable=True)
    borrower_alias_id: Mapped[int | None] = mapped_column(ForeignKey("alias.id"), nullable=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("obligor_group.id"), nullable=True, index=True)
    fund_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entity.id"), nullable=True)
    facility_type: Mapped[str] = mapped_column(String(48))
    seniority: Mapped[str] = mapped_column(String(8))
    collateral: Mapped[str] = mapped_column(String(200))
    is_ours: Mapped[bool] = mapped_column(Boolean, default=True)
    rate_type: Mapped[str] = mapped_column(String(16))
    spread_bps: Mapped[float] = mapped_column(Float)
    maturity: Mapped[str] = mapped_column(String(16))
    covenants: Mapped[dict] = mapped_column(JSON, default=dict)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_document.id"), nullable=True)


class FacilityBalance(Base):
    __tablename__ = "facility_balance"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facility.id"), index=True)
    period: Mapped[str] = mapped_column(String(8), index=True)
    commitment: Mapped[float] = mapped_column(Float)
    drawn: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16))
    internal_grade: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lgd_realised: Mapped[float | None] = mapped_column(Float, nullable=True)


class Holding(Base):
    """A position in a fund look-through (borrowing-base / investor) report."""

    __tablename__ = "holding"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fund_entity_id: Mapped[int] = mapped_column(ForeignKey("entity.id"), index=True)
    borrower_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entity.id"), nullable=True, index=True)
    alias_id: Mapped[int | None] = mapped_column(ForeignKey("alias.id"), nullable=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("obligor_group.id"), nullable=True, index=True)
    period: Mapped[str] = mapped_column(String(8), index=True)
    instrument: Mapped[str] = mapped_column(String(64))
    par: Mapped[float] = mapped_column(Float)
    fair_value: Mapped[float] = mapped_column(Float)
    mark: Mapped[float] = mapped_column(Float)
    pik: Mapped[bool] = mapped_column(Boolean, default=False)
    non_accrual: Mapped[bool] = mapped_column(Boolean, default=False)
    ltm_ebitda: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_leverage: Mapped[float | None] = mapped_column(Float, nullable=True)
    interest_cover: Mapped[float | None] = mapped_column(Float, nullable=True)
    report_date: Mapped[str | None] = mapped_column(String(10), nullable=True)  # recorded time: when the fund report arrived
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_document.id"), nullable=True)


class CollateralClaim(Base):
    __tablename__ = "collateral_claim"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filing_no: Mapped[str] = mapped_column(String(32), index=True)
    debtor_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entity.id"), nullable=True)
    debtor_alias_id: Mapped[int | None] = mapped_column(ForeignKey("alias.id"), nullable=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("obligor_group.id"), nullable=True, index=True)
    secured_party_raw: Mapped[str] = mapped_column(String(200))
    secured_party_entity_id: Mapped[int | None] = mapped_column(ForeignKey("entity.id"), nullable=True)
    collateral: Mapped[str] = mapped_column(String(200))
    filed_date: Mapped[str] = mapped_column(String(16))
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_document.id"), nullable=True)


class TradeLink(Base):
    __tablename__ = "trade_link"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    supplier_group_id: Mapped[int | None] = mapped_column(ForeignKey("obligor_group.id"), nullable=True, index=True)
    customer_group_id: Mapped[int | None] = mapped_column(ForeignKey("obligor_group.id"), nullable=True, index=True)
    supplier_alias_id: Mapped[int | None] = mapped_column(ForeignKey("alias.id"), nullable=True)
    customer_alias_id: Mapped[int | None] = mapped_column(ForeignKey("alias.id"), nullable=True)
    share: Mapped[float] = mapped_column(Float)
    confidence: Mapped[str] = mapped_column(String(16))
    as_of: Mapped[str | None] = mapped_column(String(10), nullable=True)  # vendor snapshot date (validity)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_document.id"), nullable=True)


class DebtScheduleLine(Base):
    __tablename__ = "debt_schedule_line"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("obligor_group.id"), index=True)
    period: Mapped[str] = mapped_column(String(8), index=True)
    instrument: Mapped[str] = mapped_column(String(64))
    lender_or_agent: Mapped[str] = mapped_column(String(200))
    borrower_entity: Mapped[str] = mapped_column(String(200))
    outstanding: Mapped[float] = mapped_column(Float)
    received_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_document.id"), nullable=True)


# ----------------------------------------------------------------- financials & events
FIN_ITEMS = [
    "revenue", "cogs", "gross_profit", "opex", "ebitda", "ebitda_addbacks", "adjusted_ebitda", "d_and_a", "ebit",
    "interest_cash", "interest_pik", "tax", "net_income", "cash", "receivables", "inventory", "payables", "ppe",
    "intangibles", "total_assets", "total_debt", "other_liabilities", "equity", "capex", "operating_cash_flow",
]


class FinancialStatement(Base):
    __tablename__ = "financial_statement"
    __table_args__ = (Index("ix_fs_group_period", "group_id", "period", unique=True),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("obligor_group.id"))
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entity.id"), nullable=True)
    period: Mapped[str] = mapped_column(String(8))
    period_end: Mapped[str] = mapped_column(String(10))
    values: Mapped[dict] = mapped_column(JSON)
    unit_reported: Mapped[str] = mapped_column(String(12), default="USD m")
    mapping: Mapped[dict] = mapped_column(JSON, default=dict)
    quality_status: Mapped[str] = mapped_column(String(16), default="ok")
    received_date: Mapped[str | None] = mapped_column(String(10), nullable=True)  # recorded time
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_document.id"), nullable=True)
    upload_id: Mapped[int | None] = mapped_column(ForeignKey("upload.id"), nullable=True)


class DataIssue(Base):
    __tablename__ = "data_issue"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_document.id"), nullable=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("obligor_group.id"), nullable=True, index=True)
    period: Mapped[str | None] = mapped_column(String(8), nullable=True)
    severity: Mapped[str] = mapped_column(String(12))
    issue_type: Mapped[str] = mapped_column(String(48), index=True)
    item: Mapped[str | None] = mapped_column(String(48), nullable=True)
    detail: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CreditEvent(Base):
    __tablename__ = "credit_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("obligor_group.id"), nullable=True, index=True)
    alias_id: Mapped[int | None] = mapped_column(ForeignKey("alias.id"), nullable=True)
    period: Mapped[str] = mapped_column(String(8), index=True)
    event_date: Mapped[str] = mapped_column(String(10))
    event_type: Mapped[str] = mapped_column(String(32), index=True)
    description: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(48))
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_document.id"), nullable=True)


class Macro(Base):
    __tablename__ = "macro"
    period: Mapped[str] = mapped_column(String(8), primary_key=True)
    period_end: Mapped[str] = mapped_column(String(10))
    base_rate: Mapped[float] = mapped_column(Float)
    gdp_yoy: Mapped[float] = mapped_column(Float)
    hy_spread_bp: Mapped[float] = mapped_column(Float)


# ----------------------------------------------------------------- analytics outputs
class MetricRow(Base):
    __tablename__ = "metric_row"
    __table_args__ = (Index("ix_metric_group_period", "group_id", "period", unique=True),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("obligor_group.id"))
    period: Mapped[str] = mapped_column(String(8))
    values: Mapped[dict] = mapped_column(JSON)


class Score(Base):
    __tablename__ = "score"
    __table_args__ = (Index("ix_score_group_period", "group_id", "period", unique=True),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("obligor_group.id"))
    period: Mapped[str] = mapped_column(String(8))
    model_version: Mapped[str] = mapped_column(String(64))
    pd_12m: Mapped[float] = mapped_column(Float)
    pd_term: Mapped[list] = mapped_column(JSON)
    drivers: Mapped[list] = mapped_column(JSON, default=list)
    anomaly_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    anomaly_drivers: Mapped[list] = mapped_column(JSON, default=list)


class Signal(Base):
    __tablename__ = "signal"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("obligor_group.id"), index=True)
    period: Mapped[str] = mapped_column(String(8), index=True)
    code: Mapped[str] = mapped_column(String(40), index=True)
    family: Mapped[str] = mapped_column(String(24))
    severity: Mapped[str] = mapped_column(String(12), index=True)
    title: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str] = mapped_column(Text)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    observed_at: Mapped[str | None] = mapped_column(String(10), nullable=True)  # when the evidence was available to the bank
    first_seen: Mapped[str | None] = mapped_column(String(8), nullable=True)  # first period of the current uninterrupted run


# ----------------------------------------------------------------- canonical instruments, positions & relationships
class EntityIdentifier(Base):
    """Legal identifiers and registered address of an entity, one row per scheme, with validity."""

    __tablename__ = "entity_identifier"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entity.id"), index=True)
    scheme: Mapped[str] = mapped_column(String(24), index=True)  # lei | registration_no | address | predecessor
    value: Mapped[str] = mapped_column(String(240), index=True)
    valid_from: Mapped[str | None] = mapped_column(String(10), nullable=True)
    valid_to: Mapped[str | None] = mapped_column(String(10), nullable=True)
    source_document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class EntityMerge(Base):
    """A reversible decision that two obligor groups are the same party.

    Canonical records are never rewritten: active merges are applied when the working set is loaded, so reversing one
    restores the previous state exactly.
    """

    __tablename__ = "entity_merge"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    survivor_group_id: Mapped[int] = mapped_column(Integer, index=True)
    merged_group_id: Mapped[int] = mapped_column(Integer, index=True)
    survivor_name: Mapped[str] = mapped_column(String(200))
    merged_name: Mapped[str] = mapped_column(String(200))
    reason: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(12), default="active", index=True)  # active | reversed
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    reversed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class AliasDecision(Base):
    """History of analyst decisions on a name match; the ``before`` state makes each decision reversible."""

    __tablename__ = "alias_decision"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alias_id: Mapped[int] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(12))  # confirm | reject | undo
    before: Mapped[dict] = mapped_column(JSON, default=dict)
    after: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str] = mapped_column(Text, default="")
    decided_by: Mapped[str] = mapped_column(String(64))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    undone: Mapped[bool] = mapped_column(Boolean, default=False)


class FxRate(Base):
    __tablename__ = "fx_rate"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    period: Mapped[str] = mapped_column(String(8), index=True)
    currency: Mapped[str] = mapped_column(String(3), index=True)
    usd_per_unit: Mapped[float] = mapped_column(Float)
    source_document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class FacilityCurrency(Base):
    """Contract-currency amounts of a facility and the rate the source system used to book USD."""

    __tablename__ = "facility_currency"
    __table_args__ = (Index("ix_faccy_key", "facility_id", "period", unique=True),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facility.id"), index=True)
    period: Mapped[str] = mapped_column(String(8), index=True)
    currency: Mapped[str] = mapped_column(String(3))
    commitment_ccy: Mapped[float] = mapped_column(Float)
    drawn_ccy: Mapped[float] = mapped_column(Float)
    booked_rate: Mapped[float] = mapped_column(Float)
    source_document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class CollateralPool(Base):
    """A pool of assets securing one or more facilities. Its value is allocated once across all secured claims."""

    __tablename__ = "collateral_pool"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pool_ref: Mapped[str] = mapped_column(String(40), unique=True)
    group_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    collateral_type: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(Text, default="")
    value_usd: Mapped[float] = mapped_column(Float)
    haircut: Mapped[float] = mapped_column(Float)
    valuation_date: Mapped[str] = mapped_column(String(10))
    valuation_basis: Mapped[str] = mapped_column(String(80), default="")
    source_document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class CollateralLink(Base):
    __tablename__ = "collateral_link"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pool_id: Mapped[int] = mapped_column(ForeignKey("collateral_pool.id"), index=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facility.id"), index=True)
    rank: Mapped[int] = mapped_column(Integer, default=1)  # 0 = super senior


class Guarantee(Base):
    """A guarantee *received* by the bank on one of its facilities. It moves risk; it never adds exposure."""

    __tablename__ = "guarantee"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    guarantee_ref: Mapped[str] = mapped_column(String(40), unique=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facility.id"), index=True)
    guarantor_raw: Mapped[str] = mapped_column(String(200))
    guarantor_entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    guarantor_alias_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    guarantee_type: Mapped[str] = mapped_column(String(32))
    coverage_pct: Mapped[float] = mapped_column(Float)
    cap_usd: Mapped[float] = mapped_column(Float)
    valid_from: Mapped[str] = mapped_column(String(10))
    valid_to: Mapped[str] = mapped_column(String(10))
    legal_opinion: Mapped[bool] = mapped_column(Boolean, default=False)
    source_document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Instrument(Base):
    """A security, contingent facility, derivative netting set, fund interest or tokenised instrument.

    ``represents_instrument_id`` marks an instrument that is only a representation of another one (for example a token
    for a bond that also has an ISIN). The representation is never counted as a second exposure.
    """

    __tablename__ = "instrument"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ref: Mapped[str] = mapped_column(String(48), unique=True)
    external_ids: Mapped[dict] = mapped_column(JSON, default=dict)
    name: Mapped[str] = mapped_column(String(200))
    instrument_type: Mapped[str] = mapped_column(String(32), index=True)
    issuer_raw: Mapped[str] = mapped_column(String(200), default="")
    issuer_entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    issuer_alias_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    group_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    seniority: Mapped[str] = mapped_column(String(16), default="")
    maturity: Mapped[str | None] = mapped_column(String(10), nullable=True)
    coupon_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    represents_instrument_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default="active")
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    source_document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class InstrumentPosition(Base):
    """What we hold or owe under an instrument at a reporting date."""

    __tablename__ = "instrument_position"
    __table_args__ = (Index("ix_inspos_key", "instrument_id", "period", "book", unique=True),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), index=True)
    period: Mapped[str] = mapped_column(String(8), index=True)
    book: Mapped[str] = mapped_column(String(24))  # treasury | trade_finance | derivatives | digital_assets
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    nominal_ccy: Mapped[float] = mapped_column(Float)
    fx_rate: Mapped[float] = mapped_column(Float, default=1.0)
    nominal_usd: Mapped[float] = mapped_column(Float)
    carrying_usd: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), default="performing")
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    source_document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class PoolConstituent(Base):
    """Underlying loans of a fund interest we hold (used for look-through)."""

    __tablename__ = "pool_constituent"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument.id"), index=True)
    period: Mapped[str] = mapped_column(String(8), index=True)
    borrower_raw: Mapped[str] = mapped_column(String(200))
    borrower_entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    alias_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    group_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    description: Mapped[str] = mapped_column(String(120), default="")
    par_usd: Mapped[float] = mapped_column(Float)
    mark: Mapped[float] = mapped_column(Float, default=100.0)
    non_accrual: Mapped[bool] = mapped_column(Boolean, default=False)
    source_document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ChainAddress(Base):
    """An address on a ledger. An address is not a legal entity: ``entity_id`` is set only with an attribution record."""

    __tablename__ = "chain_address"
    __table_args__ = (Index("ix_chainaddr_key", "network", "address", unique=True),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    network: Mapped[str] = mapped_column(String(32), index=True)
    address: Mapped[str] = mapped_column(String(80), index=True)
    kind: Mapped[str] = mapped_column(String(24))  # token_contract | wallet | protocol
    label: Mapped[str] = mapped_column(String(200))
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    entity_label: Mapped[str] = mapped_column(String(200), default="")
    instrument_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    claim_class: Mapped[str] = mapped_column(String(32))
    attribution_method: Mapped[str] = mapped_column(String(160), default="")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    verification: Mapped[str] = mapped_column(String(24), default="unverified")
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    observed_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    source_document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ChainObservation(Base):
    """One value read from a public node, with the block it was read at and how it was obtained."""

    __tablename__ = "chain_observation"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    network: Mapped[str] = mapped_column(String(32), index=True)
    address: Mapped[str] = mapped_column(String(80), index=True)
    metric: Mapped[str] = mapped_column(String(48), index=True)
    value_raw: Mapped[str] = mapped_column(Text)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(24), default="")
    block_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    block_hash: Mapped[str | None] = mapped_column(String(80), nullable=True)
    block_time: Mapped[str | None] = mapped_column(String(32), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    endpoint: Mapped[str] = mapped_column(String(160))
    method: Mapped[str] = mapped_column(String(160), default="")
    mode: Mapped[str] = mapped_column(String(16))  # live | recorded | illustrative
    observed_by: Mapped[str] = mapped_column(String(64), default="system")


class RelationshipRecord(Base):
    """A relationship stated by a source that no other canonical table already implies (tokens, wallets, protocols...)."""

    __tablename__ = "relationship_record"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rel_type: Mapped[str] = mapped_column(String(40), index=True)
    source_kind: Mapped[str] = mapped_column(String(24))
    source_id: Mapped[str] = mapped_column(String(80), index=True)
    source_label: Mapped[str] = mapped_column(String(200))
    target_kind: Mapped[str] = mapped_column(String(24))
    target_id: Mapped[str] = mapped_column(String(80), index=True)
    target_label: Mapped[str] = mapped_column(String(200))
    claim_class: Mapped[str] = mapped_column(String(32), index=True)
    verification: Mapped[str] = mapped_column(String(24))
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    method: Mapped[str] = mapped_column(String(200), default="")
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    observed_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    valid_from: Mapped[str | None] = mapped_column(String(10), nullable=True)
    valid_to: Mapped[str | None] = mapped_column(String(10), nullable=True)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    source_document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ModelRun(Base):
    __tablename__ = "model_run"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16), default="challenger")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    artifact: Mapped[str] = mapped_column(String(400), default="")
    data_hash: Mapped[str] = mapped_column(String(64), default="")


# ----------------------------------------------------------------- workflow
class User(Base):
    __tablename__ = "app_user"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(24))  # analyst | credit_officer | admin | viewer
    title: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str | None] = mapped_column(String(300), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Case(Base):
    __tablename__ = "credit_case"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("obligor_group.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(24), default="open", index=True)
    priority: Mapped[str] = mapped_column(String(12), default="high")
    period: Mapped[str] = mapped_column(String(8))
    created_by: Mapped[str] = mapped_column(String(64))
    assigned_to: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recommendation: Mapped[str | None] = mapped_column(String(48), nullable=True)
    decision: Mapped[str | None] = mapped_column(String(48), nullable=True)
    decision_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_snapshot: Mapped[list] = mapped_column(JSON, default=list)
    investigation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Memo(Base):
    __tablename__ = "memo"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("credit_case.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict] = mapped_column(JSON)
    generator: Mapped[str] = mapped_column(String(120))
    verification: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64), index=True)
    object_type: Mapped[str] = mapped_column(String(32))
    object_id: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class Scenario(Base):
    __tablename__ = "scenario"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(48), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    params: Mapped[dict] = mapped_column(JSON)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(64), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScenarioRun(Base):
    __tablename__ = "scenario_run"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scenario_id: Mapped[int] = mapped_column(ForeignKey("scenario.id"), index=True)
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    run_by: Mapped[str] = mapped_column(String(64))
    results: Mapped[dict] = mapped_column(JSON)
    # everything needed to reproduce the run: the exact parameters, engine settings and data fingerprint
    config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    data_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Upload(Base):
    __tablename__ = "upload"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("obligor_group.id"), nullable=True)
    period: Mapped[str | None] = mapped_column(String(8), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="preview")
    mapping: Mapped[list] = mapped_column(JSON, default=list)
    issues: Mapped[list] = mapped_column(JSON, default=list)
    values: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ----------------------------------------------------------------- intelligence workflow
class SignalReview(Base):
    """Analyst triage of a signal. Keyed by (group, code, period) because signals are regenerated on re-analysis."""

    __tablename__ = "signal_review"
    __table_args__ = (Index("ix_sigrev_key", "group_id", "code", "period", unique=True),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(Integer, index=True)
    code: Mapped[str] = mapped_column(String(40))
    period: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), default="acknowledged")  # acknowledged | investigating | dismissed
    usefulness: Mapped[str | None] = mapped_column(String(16), nullable=True)  # useful | not_useful
    note: Mapped[str] = mapped_column(Text, default="")
    investigation_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_by: Mapped[str] = mapped_column(String(64))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Investigation(Base):
    __tablename__ = "investigation"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    subject_type: Mapped[str] = mapped_column(String(24))  # group | fund | portfolio | relationship
    subject_id: Mapped[str] = mapped_column(String(64))
    subject_label: Mapped[str] = mapped_column(String(200))
    purpose: Mapped[str] = mapped_column(String(32), default="monitoring")  # monitoring | due_diligence | counterparty | portfolio_review
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open | in_review | closed
    priority: Mapped[str] = mapped_column(String(12), default="high")
    owner: Mapped[str] = mapped_column(String(64))
    origin: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[str] = mapped_column(Text, default="")
    conclusion: Mapped[str] = mapped_column(Text, default="")
    risk_rating: Mapped[str | None] = mapped_column(String(16), nullable=True)  # low | moderate | elevated | severe
    risk_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendations: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str | None] = mapped_column(String(16), nullable=True)  # submitted | approved | returned
    submitted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SavedView(Base):
    """A named set of filters on a page, private to the user who saved it."""

    __tablename__ = "saved_view"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), index=True)
    page: Mapped[str] = mapped_column(String(48), index=True)
    name: Mapped[str] = mapped_column(String(120))
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Finding(Base):
    """A finding, open question or note inside an investigation; evidence refs point at source records."""

    __tablename__ = "finding"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    investigation_id: Mapped[int] = mapped_column(ForeignKey("investigation.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # finding | question | note
    title: Mapped[str] = mapped_column(String(240))
    body: Mapped[str] = mapped_column(Text, default="")
    claim_type: Mapped[str] = mapped_column(String(16), default="observed")  # observed | calculated | model | inference | hypothesis
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | supported | refuted | answered | closed
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    origin: Mapped[str | None] = mapped_column(String(24), nullable=True)  # signal | gap | analyst | assistant (drafted by the assistant, accepted by the analyst)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Task(Base):
    __tablename__ = "task"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    investigation_id: Mapped[int | None] = mapped_column(ForeignKey("investigation.id"), nullable=True, index=True)
    case_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(240))
    assignee: Mapped[str | None] = mapped_column(String(64), nullable=True)
    due: Mapped[str | None] = mapped_column(String(10), nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="open")  # open | done
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WatchItem(Base):
    """Monitoring list: obligors under closer review, usually after an approved case."""

    __tablename__ = "watch_item"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(Integer, index=True)
    reason: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(24), default="manual")  # manual | case | investigation
    source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review_by: Mapped[str | None] = mapped_column(String(10), nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="active")  # active | closed
    added_by: Mapped[str] = mapped_column(String(64))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ValueAssumption(Base):
    """Declared baselines used by value-realisation estimates (never measured values)."""

    __tablename__ = "value_assumption"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(24))
    label: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(32), default="illustrative default")  # illustrative default | organisation baseline
    updated_by: Mapped[str] = mapped_column(String(64), default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AppSetting(Base):
    """Runtime settings editable in the app (e.g. local AI provider and model). No secrets are stored here."""

    __tablename__ = "app_setting"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_by: Mapped[str] = mapped_column(String(64), default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# Tables holding user work (kept across re-analysis and upgrades; cleared by a demo reset).
WORK_TABLES = ["finding", "task", "signal_review", "watch_item", "memo", "credit_case", "investigation", "upload", "saved_view",
               "entity_merge"]


# ----------------------------------------------------------------- engine / sessions
_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine, _SessionLocal
    if _engine is None:
        settings = get_settings()
        url = settings.resolved_database_url
        kwargs: dict = {"future": True}
        if url.startswith("sqlite"):
            settings.data_dir.mkdir(parents=True, exist_ok=True)
            kwargs["connect_args"] = {"check_same_thread": False}
        _engine = create_engine(url, **kwargs)
        if url.startswith("sqlite"):
            @event.listens_for(_engine, "connect")
            def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA foreign_keys=ON")
                cur.close()
        _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def reset_engine() -> None:
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine, _SessionLocal = None, None


def init_db(drop: bool = False) -> None:
    settings = get_settings()
    url = settings.resolved_database_url
    if drop and url.startswith("sqlite:///"):
        # a rebuild of the local demo database: recreate the file (circular FKs make DROP awkward in SQLite)
        reset_engine()
        path = url.replace("sqlite:///", "", 1)
        try:
            for suffix in ("", "-wal", "-shm"):
                p = Path(path + suffix)
                if p.exists():
                    p.unlink()
            drop = False
        except PermissionError:
            # Windows: another handle still has the file open. Drop the tables in place instead.
            _drop_sqlite_tables()
            drop = False
    engine = get_engine()
    if drop:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    applied = migrate(engine)
    with session_scope() as s:
        s.merge(SchemaInfo(key="schema_version", value=str(SCHEMA_VERSION)))
        if applied:
            s.merge(SchemaInfo(key="last_migration", value=f"{utcnow().isoformat()}: {', '.join(applied)}"))


def _drop_sqlite_tables() -> None:
    from sqlalchemy import inspect, text
    engine = get_engine()
    names = inspect(engine).get_table_names()
    with engine.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        for n in names:
            conn.execute(text(f'DROP TABLE IF EXISTS "{n}"'))
        conn.execute(text("PRAGMA foreign_keys=ON"))


def migrate(engine: Engine) -> list[str]:
    """Additive, in-place schema migration for databases created by an earlier version.

    New tables are created by ``create_all``; this adds columns that later versions introduced
    (all nullable), so an upgrade never requires dropping user work. Destructive changes are not
    supported here by design: they would need an explicit, reviewed migration.
    """
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    existing = set(insp.get_table_names())
    applied: list[str] = []
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing:
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                if not col.nullable:
                    raise RuntimeError(f"Cannot add NOT NULL column {table.name}.{col.name} in place")
                ddl = col.type.compile(dialect=engine.dialect)
                conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {ddl}'))
                applied.append(f"{table.name}.{col.name}")
    return applied


def sync_sequences(session: Session) -> None:
    """After bulk inserts with explicit ids, move PostgreSQL serial sequences past the max id."""
    if session.get_bind().dialect.name != "postgresql":
        return
    from sqlalchemy import text
    for table in Base.metadata.sorted_tables:
        if "id" in table.c and isinstance(table.c.id.type, Integer):
            session.execute(text(f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                                 f"COALESCE((SELECT MAX(id) FROM {table.name}), 0) + 1, false)"))


@contextmanager
def session_scope() -> Iterator[Session]:
    get_engine()
    assert _SessionLocal is not None
    session = _SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_session() -> Iterator[Session]:
    """FastAPI dependency."""
    get_engine()
    assert _SessionLocal is not None
    session = _SessionLocal()
    try:
        yield session
    finally:
        session.close()
