"""AI assistance for investigations: evidence synthesis and suggested questions.

The model drafts; it never saves. Output is a *suggestion* the analyst can accept into the
investigation. Inputs are the investigation's findings (F1..Fn) and the subject's evidence pack
(E1..En); every claim must cite them and every number must match a cited item. Without a model,
the same structure is produced deterministically.
"""

from __future__ import annotations

import json

from .safety import UNTRUSTED_RULES, sanitise, sanitise_items, wrap
from .verify import BLOCKING, settled_type, verify_claim

SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "array", "items": {"type": "object", "properties": {
            "text": {"type": "string"},
            "type": {"type": "string", "enum": ["observed", "calculated", "model", "inference", "hypothesis"]},
            "evidence": {"type": "array", "items": {"type": "string"}}}, "required": ["text", "type", "evidence"]}},
        "questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "questions"],
}

SYSTEM = """You assist a financial analyst with an investigation. You receive findings (F1..) and evidence items (E1..).
Write (a) a short evidence synthesis of 3-6 claims and (b) up to 5 investigative questions that would confirm or refute the findings.
Rules: each claim has a type (observed, calculated, model, inference, hypothesis) and cites the F/E ids it relies on; copy numbers exactly
as written in the items and never compute new ones; label explanations as hypotheses and include a benign one; you do not make decisions."""


PRIORITY = {"model": 0, "calculated": 1, "observed": 2, "reference": 3}
FOCUS = {"credit", "hidden_leverage", "covenant", "exposure", "concentration", "earnings_quality", "liquidity", "model"}


def _items(payload: dict, pack: dict | None, cap: int = 24) -> list[dict]:
    """Findings plus the most decision-relevant evidence items: small prompts keep local models responsive."""
    items = []
    for i, f in enumerate([f for f in payload["findings"] if f["kind"] == "finding"], 1):
        items.append(dict(id=f"F{i}", kind=f["claim_type"], label=f["title"], display=f"{f['title']}. {f['body']}"[:300], value=None, unit="text"))
    if pack:
        ev = sorted((e for e in pack["items"] if e.get("kind") != "reference"),
                    key=lambda e: (e.get("category") not in FOCUS, PRIORITY.get(e.get("kind"), 9)))
        items += [{k: (str(e.get(k))[:160] if k in ("label", "display") else e.get(k)) for k in ("id", "kind", "label", "value", "unit", "display", "period")}
                  for e in ev[:cap]]
    return items


def deterministic(payload: dict, pack: dict | None) -> dict:
    fs = [f for f in payload["findings"] if f["kind"] == "finding"]
    summary = []
    for i, f in enumerate(fs[:6], 1):
        summary.append(dict(text=f"{f['title']} ({f['status']}).", type=f["claim_type"], evidence=[f"F{i}"]))
    qs = [q["title"] for q in payload["findings"] if q["kind"] == "question" and q["status"] == "open"][:5]
    if pack:
        qs += [f"Obtain {m['item'].lower()}: {m['why']}" for m in pack.get("missing", [])][: max(0, 5 - len(qs))]
    return dict(summary=summary, questions=qs)


def assist(payload: dict, pack: dict | None, provider=None) -> dict:
    items = _items(payload, pack)
    ev = {it["id"]: it for it in items}
    generated_by = dict(kind="deterministic", provider=None, model=None)
    warning = None
    out = None
    if provider is not None:
        try:
            clean, flagged = sanitise_items(items)
            subj = sanitise(payload["subject_label"])[0]
            user = f"Investigation subject: {subj} ({payload['purpose_label']}).\n" + wrap(json.dumps(dict(items=clean), default=str))
            out, meta = provider.generate_json(SYSTEM + "\n\n" + UNTRUSTED_RULES, user, SCHEMA)
            generated_by = dict(kind="local_model" if meta.get("provider") == "ollama" else "llm", provider=meta.get("provider"),
                                model=meta.get("model"), seconds=meta.get("seconds"))
            if flagged:
                warning = f"Instruction-like text was removed from {', '.join(flagged)} before it reached the model."
        except Exception as exc:  # noqa: BLE001 - fall back to deterministic synthesis
            warning = f"AI unavailable ({type(exc).__name__}: {exc}); deterministic synthesis shown."
            out = None
    if out is None:
        out = deterministic(payload, pack)
    checked = []
    for c in out.get("summary", [])[:8]:
        claim = dict(text=str(c.get("text", ""))[:1000], type=c.get("type"), evidence=[str(x) for x in c.get("evidence", [])][:10])
        claim["type"] = settled_type(claim, ev)
        r = verify_claim(claim, ev)
        checked.append(dict(text=claim["text"], type=claim["type"], evidence=c.get("evidence", []), verification=r["status"],
                            unsupported=r["unsupported"]))
    blocking = any(c["verification"] in BLOCKING for c in checked)
    return dict(summary=checked, questions=[str(q)[:300] for q in out.get("questions", [])][:6], generated_by=generated_by,
                warning=warning, blocking=blocking, note="Suggestion only: nothing is saved until you accept it.")
