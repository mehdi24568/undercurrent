"""FastAPI dependencies: settings, state, authentication, authorisation, JSON rendering."""

from __future__ import annotations

import json
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..analytics.run import _clean
from ..config import Settings, get_settings
from ..security import allowed, decode_token
from .state import AppState, NotReady, get_state_singleton


class CleanJSONResponse(JSONResponse):
    """JSON renderer tolerant of numpy scalars and NaN (rendered as null)."""

    def render(self, content) -> bytes:
        return json.dumps(_clean(content), ensure_ascii=False, allow_nan=False, default=str, separators=(",", ":")).encode("utf-8")


@dataclass
class CurrentUser:
    username: str
    role: str
    display_name: str
    title: str


def settings_dep() -> Settings:
    return get_settings()


def state_dep(settings: Settings = Depends(settings_dep)) -> AppState:
    st = get_state_singleton(settings)
    try:
        return st.ensure()
    except NotReady as e:
        raise HTTPException(503, str(e)) from e
    except FileNotFoundError as e:
        raise HTTPException(503, "Dataset not initialised. Run the install script or `python -m undercurrent bootstrap`.") from e


def session_dep():
    yield from db.get_session()


def current_user(authorization: str | None = Header(default=None), s: Session = Depends(session_dep)) -> CurrentUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
    payload = decode_token(authorization.split(" ", 1)[1].strip())
    if payload is None:
        raise HTTPException(401, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"})
    u = s.execute(select(db.User).where(db.User.username == payload["sub"])).scalar_one_or_none()
    if u is None or not u.active:
        raise HTTPException(401, "Unknown or inactive user")
    return CurrentUser(u.username, u.role, u.display_name, u.title)


def require(permission: str):
    def dep(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if not allowed(user.role, permission):
            raise HTTPException(403, f"Role '{user.role}' may not perform '{permission}'")
        return user
    return dep
