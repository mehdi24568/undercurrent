"""The workspace of one installation: which portfolios and tables it holds, its settings, its market data and its log.

Every portfolio has a database file of its own (``portfolios/<id>.db``), so records of one lender can never mix with
those of another, and removing a portfolio removes exactly its file. This module keeps what is shared between them.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import JSON, DateTime, Engine, Float, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .config import Settings, get_settings


class Base(DeclarativeBase):
    pass


class Portfolio(Base):
    __tablename__ = "portfolio"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(10))  # sec: a lender's filings; file: something a person imported
    cik: Mapped[str | None] = mapped_column(String(10))
    created: Mapped[datetime] = mapped_column(DateTime)
    updated: Mapped[datetime] = mapped_column(DateTime)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)


class Table(Base):
    """An imported table that is not a portfolio. Its rows live in ``tables/<id>.db``."""

    __tablename__ = "dataset"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(10))  # table or series
    source: Mapped[dict] = mapped_column(JSON)  # file name, checksum, size, sheet, encoding, header line
    columns: Mapped[list] = mapped_column(JSON)
    rows: Mapped[int] = mapped_column(Integer)
    created: Mapped[datetime] = mapped_column(DateTime)


class Setting(Base):
    __tablename__ = "setting"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class Activity(Base):
    __tablename__ = "activity"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime)
    kind: Mapped[str] = mapped_column(String(30))
    text: Mapped[str] = mapped_column(Text)


class Feed(Base):
    """One address market data comes from, and how the last reading went."""

    __tablename__ = "feed"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    checked: Mapped[datetime | None] = mapped_column(DateTime)
    read: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(12), default="never")
    message: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class Point(Base):
    """One published value of one market series on one day."""

    __tablename__ = "point"
    series: Mapped[str] = mapped_column(String(40), primary_key=True)
    at: Mapped[str] = mapped_column(String(10), primary_key=True)
    value: Mapped[float] = mapped_column(Float)


class Holding(Base):
    """One line of the published holdings of the S&P 500 fund on one day."""

    __tablename__ = "holding"
    at: Mapped[str] = mapped_column(String(10), primary_key=True)
    ticker: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    weight: Mapped[float] = mapped_column(Float)
    shares: Mapped[float] = mapped_column(Float)
    price: Mapped[float | None] = mapped_column(Float)
    sector: Mapped[str] = mapped_column(String(12), default="")


class Workspace:
    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.engine: Engine = create_engine(f"sqlite:///{(folder / 'workspace.db').as_posix()}", connect_args={"check_same_thread": False, "timeout": 30})
        self._make = sessionmaker(self.engine, expire_on_commit=False)
        self.lock = threading.RLock()
        Base.metadata.create_all(self.engine)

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

    # ------------------------------------------------------------------ settings
    def get(self, key: str, default: str = "") -> str:
        with self.session() as s:
            x = s.get(Setting, key)
            return x.value if x else default

    def set(self, key: str, value: str) -> None:
        with self.lock, self.session() as s:
            x = s.get(Setting, key)
            if not value:
                if x:
                    s.delete(x)
            elif x:
                x.value = value
            else:
                s.add(Setting(key=key, value=value))

    def log(self, kind: str, text: str) -> None:
        with self.lock, self.session() as s:
            s.add(Activity(at=now(), kind=kind, text=text))

    def close(self) -> None:
        self.engine.dispose()


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def slug(text: str, limit: int = 24) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.lower())).strip("-")[:limit].strip("-") or "file"


_open: dict[Path, Workspace] = {}
_gate = threading.Lock()


def open_workspace(settings: Settings | None = None) -> Workspace:
    folder = (settings or get_settings()).data_dir
    with _gate:
        w = _open.get(folder)
        if w is None or not (folder / "workspace.db").exists():
            w = _open[folder] = Workspace(folder)
        return w


def close_all() -> None:
    with _gate:
        for w in _open.values():
            w.close()
        _open.clear()


def contact(settings: Settings, w: Workspace | None = None) -> str:
    """How this installation introduces itself to the SEC: from the environment, or as entered in Settings."""
    return settings.sec_user_agent.strip() or (w or open_workspace(settings)).get("sec_contact")


def portfolios(w: Workspace) -> list[Portfolio]:
    with w.session() as s:
        return list(s.execute(select(Portfolio).order_by(Portfolio.created, Portfolio.id)).scalars())
