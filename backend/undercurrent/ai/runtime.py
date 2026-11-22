"""Which AI (if any) is active right now, and why.

Order of precedence:
1. The in-app setting ``ai`` (Settings page, admin only): ``none`` or ``ollama`` with a local URL and model.
2. Environment configuration (``AI_PROVIDER`` = anthropic | openai | ollama | none).

Ollama status is cached for a few seconds so the UI can show live connection state without
probing the service on every request. If the selected provider is unavailable, the platform
falls back to deterministic composition and says so.
"""

from __future__ import annotations

import threading
import time

from sqlalchemy import select

from .. import db
from ..config import Settings
from . import ollama as ol
from .providers import get_provider, provider_status

_cache: dict = {}
_lock = threading.Lock()
TTL = 15.0


def ai_setting() -> dict:
    try:
        with db.session_scope() as s:
            row = s.execute(select(db.AppSetting).where(db.AppSetting.key == "ai")).scalar_one_or_none()
            return dict(row.value) if row else {}
    except Exception:  # noqa: BLE001 - settings table may not exist on a fresh database
        return {}


def effective_config(settings: Settings) -> dict:
    cfg = ai_setting()
    if cfg.get("provider") in ("none", "ollama"):
        return dict(provider=cfg["provider"], ollama_url=cfg.get("ollama_url") or settings.ollama_url,
                    ollama_model=cfg.get("ollama_model") or settings.ollama_model, source="app settings")
    return dict(provider=settings.ai_provider, ollama_url=settings.ollama_url, ollama_model=settings.ollama_model, source="environment")


def ollama_status(url: str, model: str | None, allow_remote: bool, refresh: bool = False) -> dict:
    key = (url, model)
    with _lock:
        hit = _cache.get(key)
        if hit and not refresh and time.time() - hit[0] < TTL:
            return hit[1]
    st = ol.status(url, model, allow_remote=allow_remote)
    with _lock:
        _cache[key] = (time.time(), st)
    return st


def resolve(settings: Settings, refresh: bool = False):
    """Returns (provider or None, status dict)."""
    cfg = effective_config(settings)
    if cfg["provider"] == "ollama":
        st = ollama_status(cfg["ollama_url"], cfg["ollama_model"], settings.allow_remote_ai, refresh=refresh)
        base = dict(provider="ollama", model=cfg["ollama_model"], configured=True, local=st.get("local"), source=cfg["source"],
                    ollama=dict(running=st["running"], version=st["version"], selected_available=st["selected_available"],
                                capabilities=st.get("capabilities", []), error=st.get("error")))
        if st["running"] and st["selected_available"]:
            try:
                prov = ol.OllamaProvider(cfg["ollama_url"], cfg["ollama_model"], timeout=settings.ollama_timeout_seconds,
                                         allow_remote=settings.allow_remote_ai)
                return prov, dict(base, mode="llm", note=f"Local model via Ollama {st['version']}. Data stays on this machine.")
            except Exception as exc:  # noqa: BLE001
                return None, dict(base, mode="deterministic", note=f"Ollama provider failed to start ({exc}); deterministic mode.")
        reason = st.get("error") or (f"model '{cfg['ollama_model']}' is not installed" if st["running"] else "service not running")
        return None, dict(base, mode="deterministic", note=f"Ollama unavailable ({reason}); deterministic mode.")
    if cfg["provider"] == "none" and cfg["source"] == "app settings":
        return None, dict(mode="deterministic", provider=None, model=None, configured=False, source=cfg["source"],
                          note="AI is switched off in Settings. Memos and answers are composed deterministically from the evidence store.")
    st = provider_status(settings)
    st["source"] = "environment"
    return get_provider(settings), st
