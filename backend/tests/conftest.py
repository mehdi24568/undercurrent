"""Test fixtures: an isolated, smaller synthetic universe.

Building the world takes about a minute, so it is built once in a separate process and cached in the temp directory with
a manifest of every ``undercurrent`` source file that took part. Any change to one of those files rebuilds it. Each
pytest process works on its own private copy. ``UC_TEST_CACHE=0`` disables the cache.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path

import pytest

warnings.filterwarnings("ignore")

N_GROUPS, SEED = "300", "4242"
PKG = Path(__file__).resolve().parents[1] / "undercurrent"
BUILD = """
import hashlib, json, sys, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
from undercurrent.bootstrap import bootstrap
from undercurrent.config import get_settings
from undercurrent import db
rep = bootstrap(get_settings(), regenerate=True)
db.reset_engine()
pkg, out = Path(sys.argv[1]), Path(sys.argv[2])
files = sorted({Path(m.__file__).resolve() for n, m in list(sys.modules.items()) if n.split(".")[0] == "undercurrent" and getattr(m, "__file__", None)})
man = {f.relative_to(pkg).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
(out / "manifest.json").write_text(json.dumps(man))
(out / "report.json").write_text(json.dumps(rep, default=str))
"""


def _environment(root: Path) -> dict[str, str]:
    return {
        "UC_DATA_DIR": str(root / "data"), "UC_ARTIFACT_DIR": str(root / "artifacts"), "UC_FRONTEND_DIST": str(root / "no-frontend"),
        "UC_N_GROUPS": N_GROUPS, "UC_SEED": SEED, "UC_SECRET_KEY": "test-secret-key-not-for-production", "UC_AUTH_MODE": "demo",
        "AI_PROVIDER": "none", "DATABASE_URL": "", "UC_LOG_LEVEL": "WARNING",
    }


def _build(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, **_environment(root), "PYTHONPATH": str(PKG.parent)}
    r = subprocess.run([sys.executable, "-W", "ignore", "-c", BUILD, str(PKG), str(root)], env=env, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"Building the test world failed:\\n{r.stdout[-2000:]}\\n{r.stderr[-6000:]}")


def _valid(root: Path) -> bool:
    try:
        man = json.loads((root / "manifest.json").read_text())
    except (OSError, ValueError):
        return False
    return (root / "report.json").exists() and all((PKG / f).exists() and hashlib.sha256((PKG / f).read_bytes()).hexdigest() == h for f, h in man.items())


def _world() -> Path:
    """The cached world; built by whichever process gets the lock first, while the others wait."""
    base = Path(tempfile.gettempdir()) / "undercurrent-tests"
    base.mkdir(exist_ok=True)
    root, lock = base / f"py{sys.version_info[0]}{sys.version_info[1]}-{N_GROUPS}-{SEED}", base / "lock"
    deadline = time.time() + 900
    while True:
        try:
            lock.mkdir()
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 600:  # left behind by a killed run
                    lock.rmdir()
            except OSError:
                pass
            if time.time() > deadline:
                raise RuntimeError(f"Timed out waiting for {lock}") from None
            time.sleep(0.5)
    try:
        if not _valid(root):
            shutil.rmtree(root, ignore_errors=True)
            _build(root)
        return root
    finally:
        lock.rmdir()


@pytest.fixture(scope="session", autouse=True)
def no_internet():
    """Tests may only reach this computer. Otherwise a result could depend on somebody else's server."""
    local = {"127.0.0.1", "::1", "localhost", "", None}
    connect, lookup = socket.socket.connect, socket.getaddrinfo

    def guarded_connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in local:
            raise OSError(f"Tests must not use the network: {address[0]}")
        return connect(self, address)

    def guarded_lookup(host, *args, **kw):
        if (host.decode() if isinstance(host, bytes) else host) not in local:
            raise OSError(f"Tests must not use the network: {host}")
        return lookup(host, *args, **kw)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(socket.socket, "connect", guarded_connect)
        mp.setattr(socket, "getaddrinfo", guarded_lookup)
        yield


@pytest.fixture(scope="session")
def env(tmp_path_factory):
    root = tmp_path_factory.mktemp("uc")
    os.environ.update(_environment(root))
    from undercurrent import db
    from undercurrent.api import state as st
    from undercurrent.config import get_settings
    get_settings.cache_clear()
    db.reset_engine()
    st.reset_state()
    return get_settings()


@pytest.fixture(scope="session")
def bootstrapped(env):
    target = Path(env.data_dir).parent
    if os.environ.get("UC_TEST_CACHE", "1") == "0":
        _build(target)
        return json.loads((target / "report.json").read_text())
    src = _world()
    for d in ("data", "artifacts"):
        shutil.copytree(src / d, target / d, dirs_exist_ok=True)
    return json.loads((src / "report.json").read_text())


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


@pytest.fixture
def settings(env):
    """The settings the application reads now. Some tests replace the cached object, so it is looked up each time."""
    from undercurrent.config import get_settings
    return get_settings()


class _As:
    """The test client with one user's session attached."""

    def __init__(self, client, headers: dict):
        self._client, self._headers = client, headers

    def request(self, method: str, url: str, **kw):
        return self._client.request(method, url, headers=self._headers, **kw)

    def get(self, url: str, **kw):
        return self.request("GET", url, **kw)

    def post(self, url: str, **kw):
        return self.request("POST", url, **kw)

    def patch(self, url: str, **kw):
        return self.request("PATCH", url, **kw)

    def put(self, url: str, **kw):
        return self.request("PUT", url, **kw)

    def delete(self, url: str, **kw):
        return self.request("DELETE", url, **kw)


@pytest.fixture(scope="session")
def client_as(client):
    return lambda username: _As(client, _token(client, username))


@pytest.fixture(scope="session")
def showcase_gid(state):
    g = state.book.groups
    return int(g.index[g["name"] == "Varrow Motion Systems"][0])
