"""Importing files and working with the tables they become."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field

from ..config import Settings
from ..credit import service
from ..files import importer
from ..files.read import Unreadable
from .deps import from_the_app, settings_dep

router = APIRouter(prefix="/api", tags=["files"])
act = [Depends(from_the_app)]


def _do(fn, *a, **k):
    try:
        return fn(*a, **k)
    except Unreadable as e:
        raise HTTPException(422, str(e)) from e
    except service.Unknown as e:
        raise HTTPException(404, str(e)) from e


@router.post("/files", dependencies=act)
def upload(file: UploadFile, settings: Settings = Depends(settings_dep)):
    limit = settings.max_upload_mb * 1_000_000
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"The file is larger than {settings.max_upload_mb} MB, the limit of this installation (UC_MAX_UPLOAD_MB).")
    out = _do(importer.keep, settings, file.filename or "file", data)
    importer.remember(settings, out["file"], out["name"])
    return out


class LinkBody(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


@router.post("/files/link", dependencies=act)
def link(body: LinkBody, settings: Settings = Depends(settings_dep)):
    name, data = _do(importer.fetch, settings, body.url.strip())
    out = _do(importer.keep, settings, name, data, body.url.strip())
    importer.remember(settings, out["file"], out["name"])
    return out


class Reading(BaseModel):
    """How a table is to be read. Everything left out is worked out from the table itself."""

    header: int | None | Literal["auto"] = "auto"
    types: dict[int, Literal["number", "date", "text"]] = Field(default_factory=dict)
    day_first: bool | None = None
    comma_decimal: bool | None = None


class LookBody(BaseModel):
    file: str = Field(pattern=r"^[0-9a-f]{64}$")
    sheet: int = Field(default=0, ge=0)
    reading: Reading = Field(default_factory=Reading)


@router.post("/files/look")
def look(body: LookBody, settings: Settings = Depends(settings_dep)):
    return _do(importer.look, settings, body.file, body.sheet, body.reading.model_dump())


class CommitBody(LookBody):
    destination: Literal["portfolio", "series", "table"]
    name: str = Field(default="", max_length=200)
    url: str = Field(default="", max_length=2000)
    roles: dict[str, int | None] = Field(default_factory=dict)
    scale: float = Field(default=1, gt=0, le=1e9)
    currency: str = Field(default="", max_length=3)
    as_of: str | None = None
    net_assets: float | None = None
    stated_total: float | None = None
    into: str | None = Field(default=None, max_length=40)


@router.post("/files/commit", dependencies=act, status_code=201)
def commit(body: CommitBody, settings: Settings = Depends(settings_dep)):
    o = {**body.model_dump(exclude={"file", "sheet", "reading"}), **body.reading.model_dump()}
    return _do(importer.commit_portfolio if body.destination == "portfolio" else importer.commit_table, settings, body.file, body.sheet, o)


# ---------------------------------------------------------------------------------------------- tables
@router.get("/tables")
def tables(settings: Settings = Depends(settings_dep)):
    return dict(tables=importer.tables(settings))


@router.get("/tables/{tid}")
def table(tid: str, settings: Settings = Depends(settings_dep)):
    return _do(importer.table, settings, tid)


class Filter(BaseModel):
    column: str = Field(max_length=12)
    op: Literal["eq", "ne", "gt", "ge", "lt", "le", "has", "empty"] = "has"
    value: str = Field(default="", max_length=200)


class RowsBody(BaseModel):
    filters: list[Filter] = Field(default_factory=list, max_length=12)
    sort: str = Field(default="", max_length=12)
    down: bool = False
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=1000)


@router.post("/tables/{tid}/rows")
def rows(tid: str, body: RowsBody, settings: Settings = Depends(settings_dep)):
    return _do(importer.rows, settings, tid, [f.model_dump() for f in body.filters], body.sort, body.down, body.offset, body.limit)


class GroupBody(BaseModel):
    by: str = Field(max_length=12)
    value: str | None = Field(default=None, max_length=12)
    how: Literal["sum", "avg", "min", "max", "count"] = "sum"
    step: Literal["day", "month", "year"] = "day"
    filters: list[Filter] = Field(default_factory=list, max_length=12)
    limit: int = Field(default=40, ge=1, le=400)


@router.post("/tables/{tid}/group")
def group(tid: str, body: GroupBody, settings: Settings = Depends(settings_dep)):
    return _do(importer.group, settings, tid, body.by, body.value, body.how, [f.model_dump() for f in body.filters], body.step, body.limit)


class SeriesBody(BaseModel):
    date: str = Field(max_length=12)
    values: list[str] = Field(min_length=1, max_length=8)


@router.post("/tables/{tid}/series")
def series(tid: str, body: SeriesBody, settings: Settings = Depends(settings_dep)):
    return _do(importer.series, settings, tid, body.date, body.values)


@router.post("/tables/{tid}/refresh", dependencies=act)
def again(tid: str, settings: Settings = Depends(settings_dep)):
    return _do(importer.again, settings, tid)


@router.delete("/tables/{tid}", dependencies=act)
def drop(tid: str, settings: Settings = Depends(settings_dep)):
    _do(importer.drop_table, settings, tid)
    return dict(removed=tid)
