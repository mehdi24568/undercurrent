"""What every route shares: settings, the JSON format, and the guard on actions that change something."""

from __future__ import annotations

import math
from typing import Any

from fastapi import Header, HTTPException
from fastapi.responses import JSONResponse

from ..config import Settings, get_settings


def _clean(o: Any) -> Any:
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


class CleanJSONResponse(JSONResponse):
    """JSON has no infinity and no NaN; both become null."""

    def render(self, content: Any) -> bytes:
        return super().render(_clean(content))


def settings_dep() -> Settings:
    return get_settings()


def from_the_app(x_undercurrent: str | None = Header(default=None)) -> None:
    """Actions need a header that no other website can send without the browser asking this server first."""
    if not x_undercurrent:
        raise HTTPException(403, "This action can only be started from the application")
