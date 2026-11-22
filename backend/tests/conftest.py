"""Test fixtures: an isolated, smaller synthetic universe bootstrapped once per test session."""

from __future__ import annotations

import os
import warnings

import pytest

warnings.filterwarnings("ignore")


@pytest.fixture(scope="session")
def env(tmp_path_factory):
    root = tmp_path_factory.mktemp("uc")
    os.environ.update({
        "UC_DATA_DIR": str(root / "data"),
        "UC_ARTIFACT_DIR": str(root / "artifacts"),
        "UC_FRONTEND_DIST": str(root / "no-frontend"),
        "UC_N_GROUPS": "300",
        "UC_SEED": "4242",
        "UC_SECRET_KEY": "test-secret-key-not-for-production",
        "UC_AUTH_MODE": "demo",
        "AI_PROVIDER": "none",
        "DATABASE_URL": "",
        "UC_LOG_LEVEL": "WARNING",
    })
    from undercurrent import db
    from undercurrent.api import state as st
    from undercurrent.config import get_settings
    get_settings.cache_clear()
    db.reset_engine()
    st.reset_state()
    return get_settings()


@pytest.fixture(scope="session")
def bootstrapped(env):
    from undercurrent.bootstrap import bootstrap
    report = bootstrap(env, regenerate=True)
    return report


@pytest.fixture(scope="session")
def state(bootstrapped, env):
    from undercurrent.api.state import get_state_singleton
    return get_state_singleton(env).ensure()


@pytest.fixture(scope="session")
def client(bootstrapped):
    from fastapi.testclient import TestClient

    from undercurrent.api.app import create_app
    return TestClient(create_app())


def _token(client, username: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="session")
def analyst(client):
    return _token(client, "analyst")


@pytest.fixture(scope="session")
def officer(client):
    return _token(client, "officer")


@pytest.fixture(scope="session")
def viewer(client):
    return _token(client, "viewer")


@pytest.fixture(scope="session")
def admin(client):
    return _token(client, "admin")


@pytest.fixture(scope="session")
def showcase_gid(state):
    g = state.book.groups
    return int(g.index[g["name"] == "Varrow Motion Systems"][0])
