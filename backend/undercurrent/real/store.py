"""Tables of the real-data workspace, kept in their own database file.

Source lines (``raw_row``) and the files they came from (``artifact``) are written once and never changed; triggers in
the database refuse an update or a delete. Everything else is derived from them and can be rebuilt.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Engine,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class Artifact(Base):
    """A published file or API answer, exactly as it was retrieved."""

    __tablename__ = "artifact"
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120), index=True)
    url: Mapped[str] = mapped_column(Text)
    member: Mapped[str] = mapped_column(String(80), default="")
    last_modified: Mapped[str] = mapped_column(String(60), default="")
    size: Mapped[int | None] = mapped_column(Integer)
    checksum: Mapped[str] = mapped_column(String(80), default="")
    lines_total: Mapped[int | None] = mapped_column(Integer)
    lines_kept: Mapped[int | None] = mapped_column(Integer)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime)
    origin: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(Text, default="")
    parser_version: Mapped[str] = mapped_column(String(20))
    __table_args__ = (UniqueConstraint("name", "member", "checksum"),)


class RawRow(Base):
    """One untouched line of a source file, by column name."""

    __tablename__ = "raw_row"
    id: Mapped[int] = mapped_column(primary_key=True)
    artifact_id: Mapped[int] = mapped_column(ForeignKey("artifact.id"), index=True)
    accession: Mapped[str] = mapped_column(String(24), index=True)
    line_no: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    cells: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("artifact_id", "line_no"),)


class Filer(Base):
    __tablename__ = "filer"
    cik: Mapped[str] = mapped_column(String(10), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class Filing(Base):
    """A periodic report. ``accepted`` is when EDGAR took it in, ``available`` when the public could first read it."""

    __tablename__ = "filing"
    accession: Mapped[str] = mapped_column(String(24), primary_key=True)
    cik: Mapped[str] = mapped_column(String(10), index=True)
    form: Mapped[str] = mapped_column(String(12))
    period: Mapped[str] = mapped_column(String(10), index=True)
    fiscal: Mapped[str] = mapped_column(String(12))
    filed: Mapped[str] = mapped_column(String(10))
    accepted: Mapped[datetime] = mapped_column(DateTime)
    available: Mapped[datetime] = mapped_column(DateTime, index=True)
    available_basis: Mapped[str] = mapped_column(String(160))
    amends: Mapped[str | None] = mapped_column(String(24))
    url: Mapped[str] = mapped_column(Text)
    artifact_id: Mapped[int] = mapped_column(ForeignKey("artifact.id"))
    source: Mapped[dict] = mapped_column(JSON)


class SourceColumn(Base):
    """Schema registry. The columns of the data set change; unknown ones are recorded, never dropped."""

    __tablename__ = "source_column"
    name: Mapped[str] = mapped_column(String(300), primary_key=True)
    field: Mapped[str | None] = mapped_column(String(40))
    first_seen: Mapped[str] = mapped_column(String(12))
    last_seen: Mapped[str] = mapped_column(String(12))
    datasets: Mapped[int] = mapped_column(Integer)
    values: Mapped[int] = mapped_column(Integer, default=0)


class Issuer(Base):
    """A portfolio company, identified by the filer's own issuer tag. The key is never derived from a name."""

    __tablename__ = "issuer"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    cik: Mapped[str] = mapped_column(String(10), index=True)
    member: Mapped[str] = mapped_column(String(180))
    name: Mapped[str] = mapped_column(String(240))
    name_source: Mapped[str] = mapped_column(String(300))


class Position(Base):
    """One line of a schedule of investments, for one date, as stated in one filing."""

    __tablename__ = "position"
    id: Mapped[int] = mapped_column(primary_key=True)
    accession: Mapped[str] = mapped_column(ForeignKey("filing.accession"))
    cik: Mapped[str] = mapped_column(String(10))
    as_of: Mapped[str] = mapped_column(String(10))
    current: Mapped[bool] = mapped_column(Boolean)
    identifier: Mapped[str] = mapped_column(Text)
    schedule: Mapped[str] = mapped_column(String(12))
    issuer_key: Mapped[str | None] = mapped_column(String(200), index=True)
    instrument: Mapped[str | None] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(24))
    industry: Mapped[str | None] = mapped_column(String(160))
    region: Mapped[str | None] = mapped_column(String(80))
    affiliation: Mapped[str | None] = mapped_column(String(80))
    fair_value: Mapped[float | None] = mapped_column(Float)
    cost: Mapped[float | None] = mapped_column(Float)
    principal: Mapped[float | None] = mapped_column(Float)
    shares: Mapped[float | None] = mapped_column(Float)
    pct_net_assets: Mapped[float | None] = mapped_column(Float)
    rate: Mapped[float | None] = mapped_column(Float)
    spread: Mapped[float | None] = mapped_column(Float)
    floor: Mapped[float | None] = mapped_column(Float)
    cash_rate: Mapped[float | None] = mapped_column(Float)
    pik_rate: Mapped[float | None] = mapped_column(Float)
    base_rate: Mapped[str | None] = mapped_column(String(160))
    maturity: Mapped[str | None] = mapped_column(String(10))
    acquired: Mapped[str | None] = mapped_column(String(10))
    raw_ids: Mapped[list] = mapped_column(JSON)
    problems: Mapped[list] = mapped_column(JSON, default=list)
    __table_args__ = (Index("ix_position_filing", "accession", "as_of"),)


class Fact(Base):
    """A reported total or ratio for a filing: from EDGAR's company facts or from the numeric table of a data set."""

    __tablename__ = "fact"
    id: Mapped[int] = mapped_column(primary_key=True)
    accession: Mapped[str] = mapped_column(String(24), index=True)
    concept: Mapped[str] = mapped_column(String(120), index=True)
    as_of: Mapped[str] = mapped_column(String(10))
    dimension: Mapped[str] = mapped_column(Text, default="")
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20))
    artifact_id: Mapped[int] = mapped_column(ForeignKey("artifact.id"))
    line_no: Mapped[int | None] = mapped_column(Integer)


class Check(Base):
    """The result of comparing what was extracted with what was reported. Differences are kept, never corrected."""

    __tablename__ = "reconciliation"
    id: Mapped[int] = mapped_column(primary_key=True)
    accession: Mapped[str] = mapped_column(String(24), index=True)
    code: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16))
    extracted: Mapped[float | None] = mapped_column(Float)
    reported: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(12), default="USD")
    against: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(Text, default="")


class Candidate(Base):
    """A possible identity that nothing in the filing confirms. Shown for review, never used in a total."""

    __tablename__ = "candidate"
    id: Mapped[int] = mapped_column(primary_key=True)
    issuer_key: Mapped[str] = mapped_column(String(200), index=True)
    scheme: Mapped[str] = mapped_column(String(20))
    target: Mapped[str] = mapped_column(String(200))
    target_name: Mapped[str] = mapped_column(String(300))
    basis: Mapped[str] = mapped_column(Text)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    artifact_id: Mapped[int | None] = mapped_column(ForeignKey("artifact.id"))


class Coverage(Base):
    """What each data set holds for each filer: enough to choose a company, not enough to analyse it."""

    __tablename__ = "coverage"
    id: Mapped[int] = mapped_column(primary_key=True)
    dataset: Mapped[str] = mapped_column(String(12), index=True)
    cik: Mapped[str] = mapped_column(String(10), index=True)
    name: Mapped[str] = mapped_column(String(200))
    period: Mapped[str] = mapped_column(String(10))
    positions: Mapped[int] = mapped_column(Integer)
    tagged: Mapped[int] = mapped_column(Integer)


class Refresh(Base):
    __tablename__ = "refresh"
    id: Mapped[int] = mapped_column(primary_key=True)
    started: Mapped[datetime] = mapped_column(DateTime)
    finished: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16))
    message: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


IMMUTABLE = ("artifact", "raw_row")


class Store:
    """The database of one data directory."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.engine: Engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False, "timeout": 30})
        event.listen(self.engine, "connect", lambda c, _: c.execute("PRAGMA foreign_keys=ON"))
        self._make = sessionmaker(self.engine, expire_on_commit=False)
        self.lock = threading.RLock()
        Base.metadata.create_all(self.engine)
        with self.engine.begin() as c:
            for t in IMMUTABLE:
                for verb in ("UPDATE", "DELETE"):
                    c.execute(text(f"CREATE TRIGGER IF NOT EXISTS {t}_no_{verb.lower()} BEFORE {verb} ON {t} "
                                   f"BEGIN SELECT RAISE(ABORT, 'source records are never changed'); END"))

    @contextmanager
    def session(self) -> Iterator[Session]:
        s = self._make()
        try:
            yield s
            s.commit()
        except BaseException:
            s.rollback()
            raise
        finally:
            s.close()

    def close(self) -> None:
        self.engine.dispose()
