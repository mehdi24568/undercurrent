"""Cross-market APIs: the digital-asset book and read-only observation of public tokens."""

from __future__ import annotations

import threading
import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..config import Settings
from ..onchain.rpc import ChainError
from ..services import cross_market as cm
from .deps import CurrentUser, current_user, require, session_dep, settings_dep, state_dep
from .state import AppState

router = APIRouter(prefix="/api")
MIN_INTERVAL = 15.0  # seconds between live reads: the public node is a shared resource
_gate = threading.Lock()
_last = 0.0


@router.get("/cross-market")
def overview(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep), settings: Settings = Depends(settings_dep)):
    return cm.overview(s, state, settings)


@router.post("/cross-market/observe")
def observe(user: CurrentUser = Depends(require("observe_chain")), s: Session = Depends(session_dep), settings: Settings = Depends(settings_dep)):
    """Read the registered public contracts once, at the latest finalized block. Runs only when a user asks."""
    global _last
    if not _gate.acquire(blocking=False):
        raise HTTPException(409, "A live read is already running")
    try:
        wait = MIN_INTERVAL - (time.monotonic() - _last)
        if _last and wait > 0:
            raise HTTPException(429, f"The public node is shared. Try again in {wait:.0f} seconds")
        try:
            out = cm.refresh_live(s, settings, user.username)
            s.commit()
        except cm.CrossMarketError as e:
            raise HTTPException(409, str(e)) from e
        except ChainError as e:
            s.rollback()
            raise HTTPException(502, f"{e}. The last stored values are still shown.") from e
        _last = time.monotonic()
        return out
    finally:
        _gate.release()
