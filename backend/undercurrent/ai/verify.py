"""Claim verification: every figure in a memo must trace to the evidence it cites.

Rules
* Claims typed observed / calculated / model must cite at least one existing evidence ID.
* Every number in a claim must equal (within display precision) the value of a cited
  evidence item. In an observed / calculated / model claim, a number that only matches an
  *uncited* item is **mis-cited** and blocks submission (two sources can disagree; the claim must
  cite the one it uses); in inferences and hypotheses it is a warning. A number found in no
  evidence is **unsupported** and blocks submission.
* Structural numbers are exempt: years, period labels (2026Q3), ISO dates, record IDs
  (FAC-700026), and small counts ≤ 12 written without a unit.
"""

from __future__ import annotations

import re

EVIDENCE_BOUND = {"observed", "calculated", "model"}
CLAIM_TYPES = ["observed", "calculated", "model", "inference", "hypothesis", "recommendation", "missing"]

_STRIP = [
    re.compile(r"\[(?:E|T)\d+(?:\s*,\s*(?:E|T)\d+)*\]"),  # citation markers
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),  # ISO dates
    re.compile(r"\b\d{4}\s?Q[1-4]\b", re.I),  # period labels
    re.compile(r"\bQ[1-4]\s?\d{4}\b", re.I),
    re.compile(r"\b[A-Z]{2,}(?:-[A-Z]+)*-\d+\b"),  # record ids
    re.compile(r"\bκ\s?=\s?\d+(?:\.\d+)?"),  # model parameters quoted in labels
    re.compile(r"\b\d{1,3}-(?:month|year|quarter|day)s?\b", re.I),  # horizons such as "24-month"
]
_NUM = re.compile(r"(?<![A-Za-z0-9_.])([-+−]?)\$?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s?(bn|m|%|x|bps|bp|pp|pts|days|quarters)?(?![A-Za-z0-9])", re.I)


def extract_numbers(text: str) -> list[dict]:
    t = text
    for rx in _STRIP:
        t = rx.sub(" ", t)
    out = []
    for m in _NUM.finditer(t):
        sign, whole, frac, unit = m.groups()
        val = float(whole.replace(",", "") + (frac or ""))
        if sign in ("-", "−"):
            val = -val
        unit = (unit or "").lower()
        decimals = len(frac) - 1 if frac else 0
        if not unit and not frac and 1990 <= abs(val) <= 2035:
            continue  # a year
        if not unit and not frac and abs(val) <= 12:
            continue  # small structural count
        if unit == "quarters" and abs(val) <= 12:
            continue
        out.append(dict(raw=m.group(0).strip(), value=val, unit=unit, decimals=decimals))
    return out


def _representations(ev: dict) -> list[tuple[float, str]]:
    v = ev.get("value")
    if not isinstance(v, (int, float)):
        return []
    u = ev.get("unit")
    if u == "%":
        return [(v * 100, "%")]
    if u == "pp":
        return [(v * 100, "pp")]
    return [(float(v), u or "")]


def _matches(num: dict, ev: dict) -> bool:
    n = num["value"]
    if num["unit"] == "bn":
        n *= 1000
    for rep, unit in _representations(ev):
        if num["unit"] in ("%",) and unit not in ("%",):
            continue
        tol = max(0.5 * 10 ** (-num["decimals"]) * (1000 if num["unit"] == "bn" else 1), 0.001 * abs(rep))
        if abs(abs(n) - abs(rep)) <= tol + 1e-9:
            return True
    # also accept the number as written in the evidence display string
    disp = ev.get("display") or ""
    return num["raw"].replace(" ", "") in disp.replace(" ", "")


def verify_claim(claim: dict, evidence: dict[str, dict]) -> dict:
    cites = [c for c in claim.get("evidence", []) if c]
    invalid = [c for c in cites if c not in evidence]
    valid = [evidence[c] for c in cites if c in evidence]
    nums = extract_numbers(claim.get("text", ""))
    unsupported, miscited, matched = [], [], []
    for n in nums:
        if any(_matches(n, e) for e in valid):
            matched.append(n["raw"])
        elif any(_matches(n, e) for e in evidence.values()):
            miscited.append(n["raw"])
        else:
            unsupported.append(n["raw"])
    ctype = claim.get("type")
    if invalid:
        status = "invalid_citation"
    elif unsupported:
        status = "unsupported"
    elif ctype in EVIDENCE_BOUND and not valid:
        status = "uncited"
    elif miscited:
        # a factual claim whose figure only matches a *different* source is wrong, not merely untidy
        status = "miscited" if ctype in EVIDENCE_BOUND else "warning"
    else:
        status = "verified"
    return dict(status=status, numbers=len(nums), matched=matched, unsupported=unsupported, miscited=miscited, invalid_citations=invalid)


def verify_memo(memo: dict, pack: dict) -> dict:
    evidence = {e["id"]: e for e in pack["items"]}
    results = []
    counts = {k: 0 for k in ("verified", "warning", "miscited", "unsupported", "uncited", "invalid_citation")}
    all_claims = []
    for si, sec in enumerate(memo.get("sections", [])):
        for ci, cl in enumerate(sec.get("claims", [])):
            all_claims.append((f"s{si}.c{ci}", cl))
    rec = memo.get("recommendation") or {}
    if rec:
        all_claims.append(("recommendation", dict(text=rec.get("text", ""), type="recommendation", evidence=rec.get("evidence", []))))
    for key, cl in all_claims:
        r = verify_claim(cl, evidence)
        if cl.get("type") not in CLAIM_TYPES:
            r["status"] = "invalid_type"
            counts.setdefault("invalid_type", 0)
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        results.append(dict(claim=key, type=cl.get("type"), **r))
    numbers = sum(r["numbers"] for r in results)
    supported = sum(len(r["matched"]) for r in results)
    blocking = any(r["status"] in ("unsupported", "miscited", "uncited", "invalid_citation", "invalid_type") for r in results)
    return dict(claims=len(results), counts=counts, numbers=numbers, numbers_supported=supported,
                numeric_support_rate=round(supported / numbers, 4) if numbers else 1.0, blocking=blocking, results=results)


def verify_answer_numbers(text: str, sources: list[dict]) -> dict:
    """For free-text copilot answers: every number must appear in some tool output / evidence item."""
    nums = extract_numbers(text)
    unsupported = [n["raw"] for n in nums if not any(_matches(n, s) for s in sources)]
    return dict(numbers=len(nums), unsupported=unsupported, verified=not unsupported)
