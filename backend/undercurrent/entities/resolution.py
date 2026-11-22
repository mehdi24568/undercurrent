"""Entity resolution: link raw organisation names from many sources to a master registry.

Pipeline: normalise → block (inverted token index + first-token prefix) → pairwise
similarity features → logistic-regression match probability → decision
(auto-link / analyst review / unmatched).

The matcher is trained on an *independently generated* labelled set
(:func:`build_training_pairs`), so evaluation against the main dataset's ground
truth is out-of-sample. Every decision keeps its top candidates and the
per-feature contributions, which the UI shows as reasons.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

LEGAL_FORMS = {
    "inc": "inc", "incorporated": "inc", "llc": "llc", "corp": "corp", "corporation": "corp", "ltd": "ltd",
    "limited": "ltd", "plc": "plc", "gmbh": "gmbh", "ag": "ag", "sas": "sas", "sa": "sa", "bv": "bv", "nv": "nv",
}
MULTI_WORD_FORMS = [("public limited company", "plc"), ("l l c", "llc"), ("g m b h", "gmbh"), ("s a s", "sas"),
                    ("b v", "bv"), ("n v", "nv"), ("a g", "ag"), ("s a", "sa")]
CANONICAL = {
    "systems": "sys", "system": "sys", "sys": "sys", "international": "intl", "intl": "intl",
    "technologies": "tech", "technology": "tech", "tech": "tech", "holdings": "hldgs", "holding": "hldgs",
    "hldgs": "hldgs", "group": "grp", "grp": "grp", "manufacturing": "mfg", "mfg": "mfg", "services": "svcs",
    "svcs": "svcs", "service": "svcs", "company": "co", "co": "co", "partners": "ptnrs", "ptnrs": "ptnrs",
    "logistics": "logistix", "logistix": "logistix", "distribution": "dist", "dist": "dist", "industries": "inds",
    "inds": "inds", "products": "prods", "prods": "prods", "engineering": "eng", "eng": "eng",
    "management": "mgmt", "mgmt": "mgmt", "automotive": "auto", "auto": "auto", "and": "and",
}
STRUCTURAL_TOKENS = {"receivables", "funding", "hldgs", "spv", "finance"}
STOP = {"the", "as", "agent", "of"}

FEATURES = ["jaro_winkler", "token_sort", "token_set", "idf_overlap", "first_token", "legal_form", "country",
            "length_gap", "structural_mismatch"]
FEATURE_LABELS = {
    "jaro_winkler": "character similarity", "token_sort": "word-order-insensitive similarity",
    "token_set": "shared-word similarity", "idf_overlap": "rare-word overlap", "first_token": "distinctive first word",
    "legal_form": "legal form", "country": "country", "length_gap": "length difference",
    "structural_mismatch": "holding/SPV marker mismatch",
}


@dataclass
class Normalized:
    raw: str
    tokens: list[str]
    core: str
    form: str
    country: str


def normalize(name: str, country: str = "") -> Normalized:
    s = name.lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = " " + " ".join(s.split()) + " "
    for phrase, form in MULTI_WORD_FORMS:
        s = s.replace(f" {phrase} ", f" {form} ")
    toks = s.split()
    form = ""
    core: list[str] = []
    for i, tok in enumerate(toks):
        if tok in STOP:
            continue
        if tok in LEGAL_FORMS and (i == len(toks) - 1 or i >= len(toks) - 3):
            form = LEGAL_FORMS[tok]
            continue
        core.append(CANONICAL.get(tok, tok))
    return Normalized(raw=name, tokens=core, core=" ".join(core), form=form, country=country.upper())


@dataclass
class MasterRecord:
    ref: str
    name: str
    country: str
    kind: str
    norm: Normalized = field(init=False)

    def __post_init__(self) -> None:
        self.norm = normalize(self.name, self.country)


@dataclass
class Resolution:
    raw_name: str
    ref: str | None
    confidence: float
    status: str  # auto | review | unmatched
    method: str
    candidates: list[dict]


class Index:
    def __init__(self, records: list[MasterRecord]):
        self.records = records
        self.by_ref = {r.ref: r for r in records}
        self.inv: dict[str, set[int]] = defaultdict(set)
        self.prefix: dict[str, set[int]] = defaultdict(set)
        for i, r in enumerate(records):
            for t in set(r.norm.tokens):
                self.inv[t].add(i)
            if r.norm.tokens:
                self.prefix[r.norm.tokens[0][:4]].add(i)
        n = max(len(records), 1)
        self.idf = {t: math.log((n + 1) / (len(ids) + 1)) + 1.0 for t, ids in self.inv.items()}
        self.default_idf = math.log(n + 1) + 1.0

    def candidates(self, q: Normalized, limit: int = 12) -> list[int]:
        # Iterate in sorted order and break score ties by record index: string-set iteration order
        # varies between processes (hash randomisation) and must not change which candidates survive.
        scores: dict[int, float] = defaultdict(float)
        for t in sorted(set(q.tokens)):
            for i in sorted(self.inv.get(t, ())):
                scores[i] += self.idf.get(t, self.default_idf)
        if q.tokens:
            for i in sorted(self.prefix.get(q.tokens[0][:4], ())):
                scores[i] += 1.5
            # typo-tolerant: first token within edit distance via prefix of 3
            key = q.tokens[0][:3]
            for p in sorted(self.prefix):
                if p.startswith(key):
                    for i in sorted(self.prefix[p]):
                        scores[i] += 0.5
        ranked = sorted(scores.items(), key=lambda kv: (-round(kv[1], 9), kv[0]))[:limit]
        return [i for i, _ in ranked]

    def features(self, q: Normalized, r: MasterRecord) -> list[float]:
        a, b = q.core, r.norm.core
        sa, sb = set(q.tokens), set(r.norm.tokens)
        union = sorted(sa | sb)
        shared = sorted(sa & sb)
        idf_u = sum(self.idf.get(t, self.default_idf) for t in union) or 1.0
        idf_s = sum(self.idf.get(t, self.default_idf) for t in shared)
        ft_q = q.tokens[0] if q.tokens else ""
        ft_r = r.norm.tokens[0] if r.norm.tokens else ""
        first = 1.0 if ft_q == ft_r else JaroWinkler.similarity(ft_q, ft_r) * 0.8
        if not q.form or not r.norm.form:
            form = 0.5
        else:
            form = 1.0 if q.form == r.norm.form else 0.0
        if not q.country or not r.country:
            country = 0.5
        else:
            country = 1.0 if q.country == r.country else 0.0
        struct = 1.0 if (sa & STRUCTURAL_TOKENS) != (sb & STRUCTURAL_TOKENS) else 0.0
        return [
            JaroWinkler.similarity(a, b), fuzz.token_sort_ratio(a, b) / 100, fuzz.token_set_ratio(a, b) / 100,
            idf_s / idf_u, first, form, country, abs(len(sa) - len(sb)) / max(len(union), 1), struct,
        ]


class EntityResolver:
    AUTO = 0.90
    REVIEW = 0.50
    MARGIN = 0.08

    def __init__(self) -> None:
        self.scaler = StandardScaler()
        self.model = LogisticRegression(C=1.0, max_iter=2000)
        self.index: Index | None = None
        self.fitted = False

    # -------------------------------------------------------------- training
    def fit(self, X: np.ndarray, y: np.ndarray) -> EntityResolver:
        self.model.fit(self.scaler.fit_transform(X), y)
        self.fitted = True
        return self

    def coefficients(self) -> dict[str, float]:
        return {f: float(c) for f, c in zip(FEATURES, self.model.coef_[0], strict=True)}

    def set_index(self, records: list[MasterRecord]) -> None:
        self.index = Index(records)

    def _proba(self, feats: list[list[float]]) -> np.ndarray:
        return self.model.predict_proba(self.scaler.transform(np.asarray(feats)))[:, 1]

    def _reasons(self, feats: list[float]) -> list[dict]:
        z = self.scaler.transform(np.asarray([feats]))[0]
        contrib = z * self.model.coef_[0]
        out = []
        for f, v, c in zip(FEATURES, feats, contrib, strict=True):
            out.append(dict(feature=f, label=FEATURE_LABELS[f], value=round(float(v), 3), contribution=round(float(c), 3)))
        return sorted(out, key=lambda d: -abs(d["contribution"]))[:5]

    # -------------------------------------------------------------- inference
    def resolve(self, raw_name: str, country: str = "", registration_no: str = "") -> Resolution:
        assert self.index is not None and self.fitted
        if registration_no and registration_no in self.index.by_ref:
            r = self.index.by_ref[registration_no]
            return Resolution(raw_name, r.ref, 1.0, "auto", "registration_no",
                              [dict(ref=r.ref, name=r.name, p=1.0, reasons=[dict(feature="registration_no", label="registration number match", value=1.0, contribution=10.0)])])
        q = normalize(raw_name, country)
        cand_idx = self.index.candidates(q)
        if not cand_idx:
            return Resolution(raw_name, None, 0.0, "unmatched", "model", [])
        recs = [self.index.records[i] for i in cand_idx]
        feats = [self.index.features(q, r) for r in recs]
        p = self._proba(feats)
        order = np.argsort(-p)
        cands = [dict(ref=recs[i].ref, name=recs[i].name, country=recs[i].country, kind=recs[i].kind,
                      p=round(float(p[i]), 4), reasons=self._reasons(feats[i])) for i in order[:3]]
        best = float(p[order[0]])
        second = float(p[order[1]]) if len(order) > 1 else 0.0
        if best >= self.AUTO and best - second >= self.MARGIN:
            status = "auto"
        elif best >= self.REVIEW:
            status = "review"
        else:
            status = "unmatched"
        ref = recs[order[0]].ref if status != "unmatched" else None
        return Resolution(raw_name, ref, best, status, "model", cands)


# ------------------------------------------------------------------ training data
def build_training_pairs(seed: int, n_entities: int = 900) -> tuple[np.ndarray, np.ndarray]:
    """Labelled pairs from an independent fictional universe ("historical analyst-confirmed matches")."""
    from ..synth.names import LEGAL_FORMS as FORMS
    from ..synth.names import SECTOR_WORDS, NameFactory, variant

    rng = np.random.default_rng([seed, 4242])
    nf = NameFactory(rng)
    countries = list(FORMS)
    records: list[MasterRecord] = []
    for i in range(n_entities):
        sector = str(rng.choice(list(SECTOR_WORDS)))
        c = str(rng.choice(countries))
        base, form = nf.company(sector, c)
        records.append(MasterRecord(f"T{i}", f"{base} {form}", c, "operating"))
        root = base.split()[0]
        u = rng.random()
        if u < 0.25:  # hard negatives: siblings sharing the root
            records.append(MasterRecord(f"T{i}h", f"{root} Holdings {form}", c, "holding"))
        elif u < 0.35:
            records.append(MasterRecord(f"T{i}s", f"{root} Receivables Funding LLC", "US", "spv"))
        elif u < 0.5:
            w = str(rng.choice(SECTOR_WORDS[sector]))
            if f"{root} {w}" != base:
                records.append(MasterRecord(f"T{i}b", f"{root} {w} {form}", c, "operating"))
    index = Index(records)
    X, y = [], []
    for r in records:
        parts = r.name.rsplit(" ", 1)
        base, form = (parts[0], parts[1]) if len(parts) == 2 else (r.name, "")
        for _ in range(2):
            v = variant(base, form, rng, float(rng.uniform(0.2, 0.9)))
            country = r.country if rng.random() < 0.7 else ""
            q = normalize(v, country)
            for ci in index.candidates(q):
                cand = index.records[ci]
                X.append(index.features(q, cand))
                y.append(1 if cand.ref == r.ref else 0)
    return np.asarray(X), np.asarray(y)


def evaluate(resolutions: dict[tuple[str, str], Resolution], truth: list[dict]) -> dict:
    """Precision / recall of links against ground truth (source, raw_name) -> true_ref."""
    tp_auto = fp_auto = tp_any = fp_any = fn = 0
    review = unmatched = 0
    for t in truth:
        r = resolutions.get((t["source"], t["raw_name"]))
        if r is None:
            continue
        if r.status == "auto":
            if r.ref == t["true_ref"]:
                tp_auto += 1
                tp_any += 1
            else:
                fp_auto += 1
                fp_any += 1
                fn += 1
        elif r.status == "review":
            review += 1
            if r.ref == t["true_ref"]:
                tp_any += 1
            else:
                fp_any += 1
                fn += 1
        else:
            unmatched += 1
            fn += 1
    n = tp_auto + fp_auto + review + unmatched
    def _p(a: int, b: int) -> float:
        return round(a / b, 4) if b else 0.0
    prec_auto = _p(tp_auto, tp_auto + fp_auto)
    rec_auto = _p(tp_auto, n)
    prec_any = _p(tp_any, tp_any + fp_any)
    rec_any = _p(tp_any, n)
    return dict(
        n=n, auto_links=tp_auto + fp_auto, review_queue=review, unmatched=unmatched,
        auto_precision=prec_auto, auto_recall=rec_auto,
        auto_f1=round(2 * prec_auto * rec_auto / (prec_auto + rec_auto), 4) if prec_auto + rec_auto else 0.0,
        best_candidate_precision=prec_any, best_candidate_recall=rec_any,
        review_rate=_p(review, n),
    )


def match_party(raw: str, choices: dict[str, str], threshold: float = 82.0) -> tuple[str | None, float]:
    """Lightweight matcher for short reference lists (lenders, sponsors, managers)."""
    s = re.sub(r",?\s*as (collateral )?agent$", "", raw.strip(), flags=re.I)
    best_key, best = None, 0.0
    ns = normalize(s).core
    for key, name in choices.items():
        score = fuzz.token_sort_ratio(ns, normalize(name).core)
        if score > best:
            best_key, best = key, score
    return (best_key, best / 100) if best >= threshold else (None, best / 100)
