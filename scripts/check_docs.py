"""Check the documentation against the repository.

* every relative link and image points at a file that exists, and every ``#anchor`` at a heading that exists;
* every API route in the code is listed in docs/API.md with its method and whether it changes something, and nothing else is;
* every database table is described in docs/DATA_DICTIONARY.md, and every market series and publisher in docs/DATA.md;
* the version is the same in the code, the packages and the changelog.

Usage:  python scripts/check_docs.py        (exit code 1 if something is out of step)
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "backend" / "undercurrent" / "api"
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")
HTML_LINK = re.compile(r"(?:href|src)=\"([^\"]+)\"")
FENCE = re.compile(r"^```.*?^```", re.M | re.S)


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
    """Method and path of every route, and "yes" where the request needs the application's own header."""
    routes = {}
    for f in sorted(API.glob("routes_*.py")):
        src = f.read_text(encoding="utf-8")
        prefix = re.search(r"APIRouter\(prefix=\"([^\"]+)\"", src)
        for m in re.finditer(r"^@router\.(get|post|put|patch|delete)\(\"([^\"]*)\"(.*)\)$", src, re.M):
            routes[f"{m[1].upper()} {(prefix[1] if prefix else '')}{m[2]}"] = "yes" if "dependencies=act" in m[3] else "no"
    return routes


def check_api() -> list[str]:
    documented = dict(re.findall(r"^\| `([A-Z]+ /api[^`]*)` \| ([^|]+?) \|", (ROOT / "docs" / "API.md").read_text(encoding="utf-8"), re.M))
    code = code_routes()
    out = [f"docs/API.md: {r} is not listed" for r in code if r not in documented]
    out += [f"docs/API.md: {r} does not exist" for r in documented if r not in code]
    out += [f"docs/API.md: {r}: the header is needed: '{code[r]}', the document says '{who}'" for r, who in documented.items() if r in code and code[r] != who]
    return out


def check_data() -> list[str]:
    pkg = ROOT / "backend" / "undercurrent"
    tables = [t for f in (pkg / "workspace.py", pkg / "credit" / "store.py") for t in re.findall(r"__tablename__ = \"(\w+)\"", f.read_text(encoding="utf-8"))]
    text = (ROOT / "docs" / "DATA_DICTIONARY.md").read_text(encoding="utf-8")
    out = [f"docs/DATA_DICTIONARY.md: table {t} is not described" for t in tables if f"`{t}`" not in text]
    src, text = (pkg / "markets" / "catalogue.py").read_text(encoding="utf-8"), (ROOT / "docs" / "DATA.md").read_text(encoding="utf-8")
    out += [f"docs/DATA.md: the publisher {p} is not named" for p in re.findall(r"^    \"\w+\": dict\(name=\"([^\"]+)\"", src, re.M) if p not in text]
    return out + [f"docs/DATA.md: the fund {t.upper()} is not listed" for t in re.findall(r"_fund\(\"(\w+)\"", src) if t.upper() not in text]


def check_version() -> list[str]:
    version = re.search(r"__version__ = \"([^\"]+)\"", (ROOT / "backend" / "undercurrent" / "__init__.py").read_text(encoding="utf-8"))[1]
    said = {"CHANGELOG.md": re.search(r"^## \[([^\]]+)\]", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)[1],
            "backend/pyproject.toml": re.search(r"^version = \"([^\"]+)\"", (ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8"), re.M)[1]}
    said |= {f"{d}/{f}": json.loads((ROOT / d / f).read_text(encoding="utf-8"))["version"] for d in ("frontend", "desktop") for f in ("package.json", "package-lock.json")}
    return [f"{f} says {v}, the code is {version}" for f, v in said.items() if v != version]

def main() -> int:
    files = sorted(ROOT.glob("*.md")) + sorted((ROOT / "docs").glob("*.md"))
    problems = check_links(files) + check_api() + check_data() + check_version()
    for p in problems:
        print(p)
    print(f"{len(files)} documents, {len(code_routes())} routes: {len(problems) or 'no'} problem{'' if len(problems) == 1 else 's'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
