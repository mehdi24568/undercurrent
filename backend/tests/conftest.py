"""Shared fixtures: a private data directory for every test process, and no network unless a test brings its own transport."""

from __future__ import annotations

import os
import shutil
import socket
import tempfile
from pathlib import Path

import pytest

ROOT = Path(tempfile.mkdtemp(prefix="undercurrent-test-"))
os.environ.update({"UC_DATA_DIR": str(ROOT / "data"), "UC_FRONTEND_DIST": str(ROOT / "no-frontend"), "UC_LOG_LEVEL": "WARNING", "UC_ONLINE": "false", "SEC_USER_AGENT": "", "UC_ACCESS_KEY": "", "UC_DESKTOP_TOKEN": "", "UC_HOST": "127.0.0.1"})


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """A test that reaches for a real address fails instead of depending on what is out there today."""
    real = socket.socket.connect

    def connect(self, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise OSError(f"tests do not use the network: {address}")
        return real(self, address)
    monkeypatch.setattr(socket.socket, "connect", connect)


@pytest.fixture(scope="session")
def web():
    """The running application, opened the way a first start opens it."""
    from fastapi.testclient import TestClient

    from undercurrent.api.app import create_app
    with TestClient(create_app(), headers={"X-Undercurrent": "1"}) as c:
        yield c


def pytest_sessionfinish(session, exitstatus):
    from undercurrent import workspace
    from undercurrent.credit import service
    service.close_stores()
    workspace.close_all()
    shutil.rmtree(ROOT, ignore_errors=True)
