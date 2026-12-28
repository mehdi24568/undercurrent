"""Claim verification: every figure, date and name in a memo must trace to the evidence it cites.

The checks are deterministic. No second language model is asked for an opinion.

Rules
* Claims typed observed / calculated / model must cite at least one existing evidence ID.
* A number matches an evidence item only if value, **sign** and **unit** agree within display precision. "12.0%" does not
  match a headroom of −12.0% unless the sentence says it is negative ("below", "shortfall", "fell" …).
* In an observed / calculated / model claim, a number that only matches an *uncited* item is **mis-cited** and blocks
  submission (two sources can disagree; the claim must cite the one it uses). In inferences and hypotheses it is a
  warning. A number found in no evidence is **unsupported** and blocks submission.
* Dates and quarters must appear in the evidence. A date found nowhere is unsupported.
* Organisation names must appear in the evidence. A name found nowhere is **unknown_name**.
* A factual claim written as speculation ("may", "suggests") is **mislabelled**: it must be typed as an inference.
* A sentence that says a figure rose when the cited pair shows it fell is a **contradiction**.
* Where the evidence itself disagrees (``pack["conflicts"]``), the memo must mention it. Omissions are listed.
* Structural numbers are exempt: years, record IDs (FAC-700026), horizons, and small counts ≤ 12 written without a unit.
"""

from __future__ import annotations

import re

EVIDENCE_BOUND = {"observed", "calculated", "model"}
CLAIM_TYPES = ["observed", "calculated", "model", "inference", "hypothesis", "recommendation", "missing"]
BLOCKING = {"unsupported", "miscited", "uncited", "invalid_citation", "invalid_type", "mislabelled", "contradiction", "unknown_name"}
STATUSES = ("verified", "warning", "miscited", "unsupported", "uncited", "invalid_citation", "mislabelled", "contradiction", "unknown_name")

_STRIP = [
    re.compile(r"\[(?:E|T|F)\d+(?:\s*,\s*(?:E|T|F)\d+)*\]"),  # citation markers
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),  # ISO dates
    re.compile(r"\b\d{4}\s?Q[1-4]\b", re.I),  # period labels
    re.compile(r"\bQ[1-4]\s?\d{4}\b", re.I),
    re.compile(r"\b[A-Z]{2,}(?:-[A-Z]+)*-\d+\b"),  # record ids
    re.compile(r"\bκ\s?=\s?\d+(?:\.\d+)?"),  # model parameters quoted in labels
    re.compile(r"\b\d{1,3}-(?:month|year|quarter|day)s?\b", re.I),  # horizons such as "24-month"
    re.compile(r"\bTier 1\b"),
]
_NUM = re.compile(r"(?<![A-Za-z0-9_.])([-+−]?)\$?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s?(billion|million|per cent|percent|bn|m|%|x|bps|bp|pp|pts|points|days|quarters)?(?![A-Za-z0-9])", re.I)
_UNITS = {"billion": "bn", "million": "m", "per cent": "%", "percent": "%", "bp": "bps", "points": "pts"}
_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_QUARTER = re.compile(r"\b(?:(\d{4})\s?Q([1-4])|Q([1-4])\s?(\d{4}))\b", re.I)
_NEGATIVE = re.compile(r"\b(negative|below|under|beneath|short(?:fall)?|deficit|breach(?:ed|es)?|fell|fallen|falls?|falling|down|lower|declin\w+|decreas\w+|drop\w*|shrank|shrunk|loss|minus|fail\w*)\b", re.I)
_UP = re.compile(r"\b(rose|rises?|risen|up|increas\w+|grew|grown|climb\w+|higher|jump\w+|widen\w+)\b", re.I)
_DOWN = re.compile(r"\b(fell|falls?|fallen|down|decreas\w+|declin\w+|drop\w*|lower|shrank|shrunk|eased|narrow\w+)\b", re.I)
_HEDGE = re.compile(r"\b(might|could|likely|probably|possibly|presumably|suggests?|impl(?:y|ies)|seems?|appears? to|may (?:be|have|reflect|indicate|not))\b")
_NAME = re.compile(r"\b[A-Z][A-Za-zÀ-ÿ0-9&'’.-]*(?:\s+(?:of|and|&|de|the|[A-Z][A-Za-zÀ-ÿ0-9&'’.-]*))*\s+[A-Z][A-Za-zÀ-ÿ0-9&'’.-]*")
_VOCAB = set(["a", "an", "the", "of", "and", "or", "on", "in", "for", "to", "by", "with", "from", "our", "we", "it", "its", "this", "that", "if", "under", "main", "rising", "only", "cash", "net", "total", "direct", "exposure", "exposures", "ebitda", "ltm", "pd", "dso", "ead", "lgd", "rcf", "spv", "icr", "capital", "tier", "debtrank", "days", "sales", "outstanding", "revenue", "covenant", "covenants", "leverage", "interest", "cover", "credit", "borrower", "borrowers", "group", "lender", "hypothesis", "benign", "key", "customer", "supplier", "severe", "global", "downturn", "scenario", "treeshap", "registry", "filing", "filings", "event", "evidence", "undercurrent", "basel", "monte", "carlo", "usd", "eur", "gbp", "chf", "q1", "q2", "q3", "q4", "b", "c", "i", "ii", "iii", "model", "active", "critical", "high", "observed", "calculated", "inference", "data", "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"])


def extract_numbers(text: str) -> list[dict]:
    t = text or ""
    for rx in _STRIP:
        t = rx.sub(" ", t)
    out = []
    for m in _NUM.finditer(t):
        sign, whole, frac, unit = m.groups()
        val = float(whole.replace(",", "") + (frac or ""))
        if sign in ("-", "−"):
            val = -val
        unit = (unit or "").lower()
        unit = _UNITS.get(unit, unit)
        decimals = len(frac) - 1 if frac else 0
        if not unit and not frac and 1990 <= abs(val) <= 2035:
            continue  # a year
        if not unit and not frac and abs(val) <= 12:
            continue  # small structural count
        if unit in ("quarters", "pts") and not frac and abs(val) <= 12:
            continue
        out.append(dict(raw=m.group(0).strip(), value=val, unit=unit, decimals=decimals, signed=bool(sign)))
    return out


def extract_dates(text: str) -> list[str]:
    """ISO dates and quarters in one spelling (2026-09-30, 2026Q3)."""
    out = [m.group(0) for m in _DATE.finditer(text or "")]
    for m in _QUARTER.finditer(text or ""):
        y, q, q2, y2 = m.groups()
        out.append(f"{y or y2}Q{q or q2}")
    return list(dict.fromkeys(out))


# ------------------------------------------------------------------ numbers
_COMPATIBLE = {"": {"", "x", "count", "pts", "USD m", "days", "?"}, "m": {"USD m", "?"}, "bn": {"USD m", "?"}, "%": {"%"}, "x": {"x", "?"}, "pp": {"pp", "?"}, "bps": {"bps", "?"},
               "days": {"days", "?"}, "pts": {"pts", "?"}, "quarters": {"quarters", "count", "?"}}


def _representations(ev: dict) -> list[tuple[float, str]]:
    v = ev.get("value")
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return []
    u = ev.get("unit")
    if u in ("%", "pp"):
        return [(v * 100, u)]
    return [(float(v), u or "?")]


def _close(n: float, ref: float, num: dict, negative_words: bool) -> bool:
    scale = 1000.0 if num["unit"] == "bn" else 1.0
    tol = max(0.5 * 10 ** (-num["decimals"]) * scale, 0.001 * abs(ref)) + 1e-9
    if abs(n - ref) <= tol:
        return True
    # "12.0% below the limit" describes −12.0%; a bare positive number does not
    return ref < 0 <= n and not num["signed"] and negative_words and abs(n + ref) <= tol


def _matches(num: dict, ev: dict, negative_words: bool = False) -> bool:
    n = num["value"] * (1000 if num["unit"] == "bn" else 1)
    if any(unit in _COMPATIBLE.get(num["unit"], {"?"}) and _close(n, rep, num, negative_words) for rep, unit in _representations(ev)):
        return True
    # text evidence (an event description, a registry entry): its own numbers count, with their units
    if not isinstance(ev.get("value"), (int, float)):
        for d in extract_numbers(ev.get("display") or ""):
            if d["unit"] == num["unit"] and _close(num["value"], d["value"], num, negative_words):
                return True
    return False


# ------------------------------------------------------------------ dates, names, direction
def _evidence_text(e: dict) -> str:
    src = e.get("source") or {}
    return " ".join(str(x) for x in (e.get("label"), e.get("display"), e.get("period"), src.get("record"), src.get("records"), src.get("document"), src.get("inputs"), src.get("formula")) if x)


def _tokens(text: str) -> set[str]:
    return {t.strip("'’.-&").lower() for t in re.findall(r"[A-Za-zÀ-ÿ0-9&'’.-]+", text or "") if t.strip("'’.-&")}


def unknown_names(text: str, corpus: set[str]) -> list[str]:
    """Runs of capitalised words of which at least one word appears neither in the evidence nor in the ordinary vocabulary."""
    out = []
    for m in _NAME.finditer(text or ""):
        words = [w for w in re.findall(r"[A-Za-zÀ-ÿ0-9&'’.-]+", m.group(0)) if w[:1].isupper()]
        start = m.start()
        sentence_start = start == 0 or re.search(r"[.:;!?]\s*$", text[:start]) is not None
        miss = [w for i, w in enumerate(words) if (t := w.strip("'’.-&").lower()) and t not in corpus and t not in _VOCAB and not (i == 0 and sentence_start)
                and not re.fullmatch(r"[A-Z]{2,}-?\d*", w)]
        if miss:
            out.append(m.group(0).strip())
    return out


def _direction_conflict(text: str, valid: list[dict]) -> bool:
    """Checks "rose from A to B" style sentences against a cited pair (an item and the same item a year ago)."""
    pairs = []
    for e in valid:
        for o in valid:
            if o is not e and isinstance(e.get("value"), (int, float)) and isinstance(o.get("value"), (int, float)) and o.get("unit") == e.get("unit") and "year ago" in str(o.get("label", "")) \
                    and str(o["label"]).split(",")[0].split(" (")[0].strip().lower() in str(e.get("label", "")).lower() and "year ago" not in str(e.get("label", "")):
                pairs.append((e, o))
    text = re.sub(r"\bm(?:ake|akes|ade) up\b", " ", text)
    up, down = bool(_UP.search(text)), bool(_DOWN.search(text))
    if len(pairs) != 1 or up == down:
        return False
    if pairs[0][0].get("display") == pairs[0][1].get("display"):
        return False  # equal at the precision shown
    now, before = (x["value"] for x in pairs[0])
    return (up and now < before) or (down and now > before)


def pack_corpus(pack: dict) -> set[str]:
    """Every word that the evidence pack uses, for the name check."""
    out: set[str] = set()
    for e in pack.get("items", []):
        out |= _tokens(_evidence_text(e))
    ctx = pack.get("context") or {}
    out |= _tokens(" ".join(str(x) for x in (ctx.get("name"), ctx.get("sector"), ctx.get("country"), ctx.get("sponsor"))))
    out |= _tokens(" ".join(str(a.get("name")) for a in (ctx.get("contagion") or {}).get("affected", [])))
    out |= _tokens(" ".join(f"{m.get('item')} {m.get('why')}" for m in pack.get("missing", [])))
    out |= _tokens(" ".join(str(s.get("title")) + " " + str(s.get("code", "")).replace("_", " ") for s in ctx.get("signals", [])))
    return out


# ------------------------------------------------------------------ one claim
def settled_type(claim: dict, evidence: dict[str, dict]) -> str | None:
    """What a model may call a fact. A factual claim takes the least direct kind among the records it cites, so a
    calculated total cannot be passed off as an observed one. Inferences and hypotheses keep their weaker label."""
    ctype = claim.get("type")
    if ctype not in EVIDENCE_BOUND:
        return ctype
    order = ["observed", "calculated", "model", "inference", "hypothesis"]
    kinds = [evidence[c].get("kind") for c in claim.get("evidence", []) if c in evidence]
    return max((k for k in kinds if k in order), key=order.index, default=ctype)


def verify_claim(claim: dict, evidence: dict[str, dict], corpus: set[str] | None = None, known_dates: set[str] | None = None) -> dict:
    text = claim.get("text", "") or ""
    cites = [c for c in claim.get("evidence", []) if c]
    invalid = [c for c in cites if c not in evidence]
    valid = [evidence[c] for c in cites if c in evidence]
    ctype = claim.get("type")
    bound = ctype in EVIDENCE_BOUND
    neg = bool(_NEGATIVE.search(text))
    nums = extract_numbers(text)
    unsupported, miscited, matched = [], [], []
    for n in nums:
        if any(_matches(n, e, neg) for e in valid):
            matched.append(n["raw"])
        elif any(_matches(n, e, neg) for e in evidence.values()):
            miscited.append(n["raw"])
        else:
            unsupported.append(n["raw"])
    dates = extract_dates(text)
    if dates:
        cited_dates = {d for e in valid for d in extract_dates(_evidence_text(e))}
        all_dates = {d for e in evidence.values() for d in extract_dates(_evidence_text(e))} | (known_dates or set())
        for d in dates:
            if d not in all_dates:
                unsupported.append(d)
            elif d not in cited_dates and d not in (known_dates or set()):
                miscited.append(d)
    names = unknown_names(text, corpus) if corpus is not None else []
    if invalid:
        status = "invalid_citation"
    elif unsupported:
        status = "unsupported"
    elif bound and not valid:
        status = "uncited"
    elif miscited:
        # a factual claim whose figure only matches a *different* source is wrong, not merely untidy
        status = "miscited" if bound else "warning"
    elif names:
        status = "unknown_name" if bound else "warning"
    elif _direction_conflict(text, valid):
        status = "contradiction"
    elif bound and _HEDGE.search(text):
        status = "mislabelled"
    else:
        status = "verified"
    return dict(status=status, numbers=len(nums), matched=matched, unsupported=unsupported, miscited=miscited, invalid_citations=invalid, unknown_names=names, dates=dates)


# ------------------------------------------------------------------ a memo
def verify_memo(memo: dict, pack: dict) -> dict:
    evidence = {e["id"]: e for e in pack["items"]}
    corpus = pack_corpus(pack)
    ctx = pack.get("context") or {}
    known = {d for d in (ctx.get("as_of"), ctx.get("knowledge_date")) if d}
    results = []
    counts = dict.fromkeys(STATUSES, 0)
    all_claims = []
    for si, sec in enumerate(memo.get("sections", [])):
        for ci, cl in enumerate(sec.get("claims", [])):
            all_claims.append((f"s{si}.c{ci}", cl))
    rec = memo.get("recommendation") or {}
    if rec:
        all_claims.append(("recommendation", dict(text=rec.get("text", ""), type="recommendation", evidence=rec.get("evidence", []))))
    for key, cl in all_claims:
        r = verify_claim(cl, evidence, corpus, known)
        if cl.get("type") not in CLAIM_TYPES:
            r["status"] = "invalid_type"
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        results.append(dict(claim=key, type=cl.get("type"), **r))
    numbers = sum(r["numbers"] for r in results)
    supported = sum(len(r["matched"]) for r in results)
    cited = {c for _k, cl in all_claims for c in cl.get("evidence", [])}
    omitted = [c["text"] for c in pack.get("conflicts", []) if not set(c["evidence"]) <= cited]
    blocking = any(r["status"] in BLOCKING for r in results)
    return dict(claims=len(results), counts=counts, numbers=numbers, numbers_supported=supported, numeric_support_rate=round(supported / numbers, 4) if numbers else 1.0, blocking=blocking,
                conflicts=len(pack.get("conflicts", [])), conflicts_omitted=omitted, results=results,
                checks=["citations exist", "numbers: value, sign and unit", "dates and quarters", "organisation names", "direction of change", "claim type matches wording", "disagreements in the evidence are mentioned"])


def verify_answer_numbers(text: str, sources: list[dict]) -> dict:
    """For free-text copilot answers: every number must appear in some tool output / evidence item."""
    neg = bool(_NEGATIVE.search(text or ""))
    nums = extract_numbers(text)
    unsupported = [n["raw"] for n in nums if not any(_matches(n, s, neg) for s in sources)]
    dates = extract_dates(text)
    if dates:
        have = {d for s in sources for d in extract_dates(_evidence_text(s))}
        unsupported += [d for d in dates if d not in have]
    return dict(numbers=len(nums), dates=len(dates), unsupported=unsupported, verified=not unsupported)
