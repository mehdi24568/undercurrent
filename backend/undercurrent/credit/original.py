"""Reading the original XBRL document of a filing, to check the data set against it."""

from __future__ import annotations

import io
from xml.etree import ElementTree  # noqa: S405 - the document comes from sec.gov over TLS; entities are refused below

from sqlalchemy import select
from sqlalchemy.orm import Session

from .sec import SourceError
from .store import Position

XBRLI = "{http://www.xbrl.org/2003/instance}"
XBRLDI = "{http://xbrl.org/2006/xbrldi}"
WANTED = {"InvestmentOwnedAtFairValue": "fair_value", "InvestmentOwnedAtCost": "cost", "InvestmentOwnedBalancePrincipalAmount": "principal"}


def read_instance(data: bytes, period: str) -> dict[tuple[str, str], float]:
    """Values by (investment identifier, field) for one date, from contexts that name only an investment."""
    if b"<!ENTITY" in data[:4096]:
        raise SourceError("The document declares entities and is not read")
    contexts: dict[str, str] = {}
    pending: list[tuple[str, str, str]] = []
    try:
        for _, el in ElementTree.iterparse(io.BytesIO(data)):  # noqa: S314
            if el.tag == f"{XBRLI}context":
                instant = el.find(f"{XBRLI}period/{XBRLI}instant")
                typed, explicit = list(el.iter(f"{XBRLDI}typedMember")), list(el.iter(f"{XBRLDI}explicitMember"))
                if instant is not None and (instant.text or "").strip() == period and len(typed) == 1 and not explicit and typed[0].get("dimension", "").endswith(":InvestmentIdentifierAxis"):
                    contexts[el.get("id", "")] = "".join(typed[0].itertext()).strip()
                el.clear()
            elif (name := el.tag.rsplit("}", 1)[-1]) in WANTED and el.text:
                pending.append((el.get("contextRef", ""), WANTED[name], el.text.strip()))
                el.clear()
    except ElementTree.ParseError as e:
        raise SourceError(f"The original document could not be read: {e}") from e
    return {(contexts[c], f): float(v) for c, f, v in pending if c in contexts}


def compare(s: Session, accession: str, period: str, facts: dict[tuple[str, str], float]) -> dict:
    same, compared, differences = 0, 0, []
    stored: set[tuple[str, str]] = set()
    for p in s.execute(select(Position).where(Position.accession == accession, Position.as_of == period)).scalars():
        for f in WANTED.values():
            v = getattr(p, f)
            if v is None:
                continue
            compared += 1
            stored.add((p.identifier, f))
            theirs = facts.get((p.identifier, f))
            if theirs is not None and abs(theirs - v) < 0.5:
                same += 1
            else:
                differences.append(f"{p.identifier} {f.replace('_', ' ')}: {v:,.0f} here, {'nothing' if theirs is None else format(theirs, ',.0f')} there")
    differences += [f"{i} {f.replace('_', ' ')}: missing here" for i, f in facts if (i, f) not in stored]
    return dict(same=same, compared=compared, differences=differences)
