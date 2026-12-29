"""A library that happens to be installed on one computer must not be needed on another."""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
NAMES = {"pydantic_settings": "pydantic-settings", "starlette": "fastapi"}  # the import, and the declared package that brings it


def declared() -> set[str]:
    listed = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    return {re.match(r"[\w-]+", d)[0].lower() for d in listed}


def test_every_library_the_code_uses_is_declared():
    used = set()
    for f in (BACKEND / "undercurrent").rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Import):
                used |= {a.name.split(".")[0] for a in n.names}
            elif isinstance(n, ast.ImportFrom) and not n.level:
                used.add(n.module.split(".")[0])
    foreign = used - set(sys.stdlib_module_names) - {"undercurrent"}
    assert len(foreign) > 5 and {NAMES.get(x, x) for x in foreign} <= declared()


def test_the_time_zones_and_the_file_uploads_come_with_the_application():
    """Neither is imported by name: Python and FastAPI look for them when they are needed."""
    assert {"tzdata", "python-multipart"} <= declared()
    locked = {line.split("==")[0].lower().replace("_", "-") for line in (BACKEND / "requirements.lock").read_text(encoding="utf-8").split()}
    assert declared() <= locked
    assert 'collect_data_files("tzdata")' in (BACKEND.parent / "desktop" / "backend" / "undercurrent-backend.spec").read_text(encoding="utf-8")
