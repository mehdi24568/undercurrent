"""Check the documentation against the repository.

* every relative link and image points at a file that exists, and every ``#anchor`` at a heading that exists;
* every API route in the code is listed in docs/API.md with the right method and permission, and nothing else is;
* every database table, of the sandbox and of the real-data store, is described in docs/DATA_DICTIONARY.md;
* the version named in the changelog matches the code.

Usage:  python scripts/check_docs.py        (exit code 1 if something is out of step)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "backend" / "undercurrent" / "api"
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")
HTML_LINK = re.compile(r"(?:href|src)=\"([^\"]+)\"")
FENCE = re.compile(r"^```.*?^```", re.M | re.S)
# Who the document names for each permission in security.PERMISSIONS
AUDIENCE = {"approve_case": "credit officer", "manage_settings": "admin", "manage_value": "admin", "admin": "admin", "any": "any", "none": "public"}


def slug(heading: str) -> str:
    """GitHub's heading anchor: lower case, punctuation removed, spaces to hyphens."""
    text = re.sub(r"[`*_]|\[([^\]]*)\]\([^)]*\)", r"\1", heading).strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def anchors(path: Path) -> set[str]:
    body = FENCE.sub("", path.read_text(encoding="utf-8"))
    return {slug(h) for h in re.findall(r"^#{1,6}\s+(.+?)\s*$", body, re.M)}


def check_links(files: list[Path]) -> list[str]:
    out = []
    for f in files:
        body = FENCE.sub("", f.read_text(encoding="utf-8"))
        for target in LINK.findall(body) + HTML_LINK.findall(body):
            if re.match(r"[a-z]+:", target):
                continue
            rel, _, anchor = target.partition("#")
            dest = (f.parent / rel).resolve() if rel else f
            if not dest.exists():
                out.append(f"{f.relative_to(ROOT)}: missing file {target}")
            elif anchor and dest.suffix == ".md" and anchor not in anchors(dest):
                out.append(f"{f.relative_to(ROOT)}: missing heading {target}")
    return out


def code_routes() -> dict[str, str]:
    routes = {}
    for f in sorted(API.glob("routes_*.py")):
        src = f.read_text(encoding="utf-8")
        prefix = re.search(r"APIRouter\(prefix=\"([^\"]+)\"", src)
        for m in re.finditer(r"@router\.(get|post|put|patch|delete)\(\"([^\"]*)\".*?\)\s*\n(?:async )?def \w+\((.*?)\):\n", src, re.S):
            perm = re.search(r"require\(\"(\w+)\"\)", m[3])
            who = perm[1] if perm else "any" if "current_user" in m[3] else "none"
            real = "operator" if "operator_access" in m[3] else "reader" if "Depends(reader)" in m[3] else None  # routes_real.py
            routes[f"{m[1].upper()} {(prefix[1] if prefix else '')}{m[2]}"] = real or AUDIENCE.get(who, "analyst")
    return routes


def check_api() -> list[str]:
    documented = dict(re.findall(r"^\| `([A-Z]+ /api[^`]*)` \| ([^|]+?) \|", (ROOT / "docs" / "API.md").read_text(encoding="utf-8"), re.M))
    code = code_routes()
    out = [f"docs/API.md: {r} is not listed" for r in code if r not in documented]
    out += [f"docs/API.md: {r} does not exist" for r in documented if r not in code]
    out += [f"docs/API.md: {r} is open to '{code[r]}', the document says '{who}'" for r, who in documented.items() if r in code and code[r] != who]
    return out


def check_tables() -> list[str]:
    pkg = ROOT / "backend" / "undercurrent"
    tables = [t for f in (pkg / "db.py", pkg / "real" / "store.py") for t in re.findall(r"__tablename__ = \"(\w+)\"", f.read_text(encoding="utf-8"))]
    text = (ROOT / "docs" / "DATA_DICTIONARY.md").read_text(encoding="utf-8")
    return [f"docs/DATA_DICTIONARY.md: table {t} is not described" for t in tables if f"`{t}`" not in text]


def check_version() -> list[str]:
    version = re.search(r"__version__ = \"([^\"]+)\"", (ROOT / "backend" / "undercurrent" / "__init__.py").read_text(encoding="utf-8"))[1]
    first = re.search(r"^## \[([^\]]+)\]", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)[1]
    return [] if version == first else [f"CHANGELOG.md starts with {first}, the code is {version}"]


def main() -> int:
    files = sorted(ROOT.glob("*.md")) + sorted((ROOT / "docs").glob("*.md"))
    problems = check_links(files) + check_api() + check_tables() + check_version()
    for p in problems:
        print(p)
    print(f"{len(files)} documents, {len(code_routes())} routes: {len(problems) or 'no'} problem{'' if len(problems) == 1 else 's'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
