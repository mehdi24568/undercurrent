"""Entity resolution: link raw organisation names from many sources to a master registry.

Pipeline: legal identifier (registration number, then LEI) → normalise → block (inverted
token index + first-token prefix) → pairwise similarity features (name, legal form, country,
address) → logistic-regression match probability → decision (auto-link / analyst review /
unmatched).

The matcher is trained on an *independently generated* labelled set
(:func:`build_training_pairs`), so evaluation against the main dataset's ground
truth is out-of-sample. Every decision keeps its top candidates and the
per-feature contributions, which the UI shows as reasons. :func:`hard_benchmark` measures the
matcher on a third, deliberately harder universe: heavier noise, sibling companies, and names
that have no counterpart in the registry at all.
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
            "length_gap", "structural_mismatch", "address"]
FEATURE_LABELS = {
    "jaro_winkler": "character similarity", "token_sort": "word-order-insensitive similarity",
    "token_set": "shared-word similarity", "idf_overlap": "rare-word overlap", "first_token": "distinctive first word",
    "legal_form": "legal form", "country": "country", "length_gap": "length difference",
    "structural_mismatch": "holding/SPV marker mismatch", "address": "registered address",
}
ADDRESS_WORDS = {"st": "street", "str": "street", "rd": "road", "sq": "square", "ln": "lane", "pl": "place", "ct": "court"}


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


def normalize_address(a: str) -> str:
    s = re.sub(r"^\s*c/o\s+", "", (a or "").lower())
    toks = re.sub(r"[^a-z0-9 ]+", " ", s).split()
    return " ".join(ADDRESS_WORDS.get(t, t) for t in toks)


def address_similarity(a: str, b: str) -> float:
    """1 = same address, 0 = clearly different, 0.5 = at least one side unknown (carries no evidence)."""
    na, nb = normalize_address(a), normalize_address(b)
    if not na or not nb:
        return 0.5
    if na.split()[0] != nb.split()[0]:  # different street number
        return 0.0
    return max(0.0, (fuzz.token_sort_ratio(na, nb) - 60) / 40)


@dataclass
class MasterRecord:
    ref: str
    name: str
    country: str
    kind: str
    address: str = ""
    lei: str = ""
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
        self.by_lei = {r.lei: r for r in records if r.lei}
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

    def features(self, q: Normalized, r: MasterRecord, address: str = "") -> list[float]:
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
            address_similarity(address, r.address),
        ]


class EntityResolver:
    AUTO = 0.90  # chosen on tuning universes (not the reported benchmark): precision of automatic links ≥ 99.9%
    REVIEW = 0.20  # below AUTO, about half of the best candidates above this level are right: worth an analyst's look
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
    def resolve(self, raw_name: str, country: str = "", registration_no: str = "", lei: str = "", address: str = "") -> Resolution:
        assert self.index is not None and self.fitted
        for code, table, method, label in ((registration_no, self.index.by_ref, "registration_no", "registration number match"),
                                           (lei, self.index.by_lei, "lei", "legal entity identifier match")):
            if code and code in table:
                r = table[code]
                # an identifier that contradicts the name is a data problem, not a match: send it to review
                sim = fuzz.token_set_ratio(normalize(raw_name).core, r.norm.core) / 100
                return Resolution(raw_name, r.ref, 1.0 if sim >= 0.5 else 0.6, "auto" if sim >= 0.5 else "review", method,
                                  [dict(ref=r.ref, name=r.name, country=r.country, kind=r.kind, p=1.0 if sim >= 0.5 else 0.6,
                                        reasons=[dict(feature=method, label=label, value=1.0, contribution=10.0),
                                                 dict(feature="token_set", label="shared-word similarity", value=round(sim, 3), contribution=0.0 if sim >= 0.5 else -5.0)])])
        q = normalize(raw_name, country)
        cand_idx = self.index.candidates(q)
        if not cand_idx:
            return Resolution(raw_name, None, 0.0, "unmatched", "model", [])
        recs = [self.index.records[i] for i in cand_idx]
        feats = [self.index.features(q, r, address) for r in recs]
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
    arng = np.random.default_rng([seed, 4243])
    # confusable companies (one letter apart, or a foreign namesake): without them the matcher never learns that a
    # near-identical name can belong to somebody else
    for i in range(n_entities):
        r = records[int(arng.integers(0, len(records)))]
        u = arng.random()
        first, rest = r.name.split(" ", 1)
        if u < 0.12:
            records.append(MasterRecord(f"C{i}", f"{_one_letter_off(first, arng)} {rest}", r.country, "operating"))
        elif u < 0.20:
            c2 = str(arng.choice([c for c in countries if c != r.country]))
            records.append(MasterRecord(f"C{i}", f"{r.name.rsplit(' ', 1)[0]} {arng.choice(FORMS[c2])}", c2, "operating"))
    for r in records:
        r.address = _random_address(arng)
    index = Index(records)
    X, y = [], []
    for r in records:
        parts = r.name.rsplit(" ", 1)
        base, form = (parts[0], parts[1]) if len(parts) == 2 else (r.name, "")
        for _ in range(2):
            v = variant(base, form, rng, float(rng.uniform(0.2, 0.9)))
            country = r.country if rng.random() < 0.7 else ""
            q = normalize(v, country)
            u = arng.random()  # 35% of records carry an address; one in ten of those is a branch or an old address
            addr = "" if u > 0.35 else (_vary_address(r.address, arng) if u > 0.035 else _random_address(arng))
            for ci in index.candidates(q):
                cand = index.records[ci]
                X.append(index.features(q, cand, addr))
                y.append(1 if cand.ref == r.ref else 0)
    return np.asarray(X), np.asarray(y)


_CITIES = ["Leeds", "Hamburg", "Lyon", "Toledo", "Hamilton", "Utrecht", "Akron", "Bristol", "Essen", "Lille"]
_STREETS = ["Foundry Lane", "Harbour Road", "Mill Street", "Station Square", "Granary Walk", "Kiln Row", "Quayside", "Exchange Place"]


def _random_address(rng: np.random.Generator) -> str:
    return f"{int(rng.integers(1, 240))} {_STREETS[int(rng.integers(0, len(_STREETS)))]}, {_CITIES[int(rng.integers(0, len(_CITIES)))]}"


def _vary_address(a: str, rng: np.random.Generator) -> str:
    if rng.random() < 0.4:
        a = a.replace("Street", "St").replace("Road", "Rd").replace("Lane", "Ln").replace("Square", "Sq")
    if rng.random() < 0.2:
        a = "c/o " + a
    return a.upper() if rng.random() < 0.2 else a


def evaluate(resolutions: dict[tuple[str, str], Resolution], truth: list[dict]) -> dict:
    """Links against ground truth (source, raw_name) → true_ref. An empty ``true_ref`` means "not in the registry".

    * **false merge**: an automatic link to the wrong entity (including linking a name that has no counterpart);
    * **false split**: a name whose entity is in the registry but which was left unmatched;
    * **review workload**: names sent to an analyst.
    """
    c = dict(auto_ok=0, auto_wrong=0, auto_open=0, review_ok=0, review_wrong=0, review_open=0, un_missed=0, un_open=0)
    for t in truth:
        r = resolutions.get((t["source"], t["raw_name"]))
        if r is None:
            continue
        ref = t["true_ref"]
        if r.status == "auto":
            c["auto_open" if not ref else ("auto_ok" if r.ref == ref else "auto_wrong")] += 1
        elif r.status == "review":
            c["review_open" if not ref else ("review_ok" if r.ref == ref else "review_wrong")] += 1
        else:
            c["un_open" if not ref else "un_missed"] += 1
    n = sum(c.values())
    known = n - c["auto_open"] - c["review_open"] - c["un_open"]
    opened = n - known
    auto = c["auto_ok"] + c["auto_wrong"] + c["auto_open"]
    review = c["review_ok"] + c["review_wrong"] + c["review_open"]

    def _p(x: int, d: int) -> float:
        return round(x / d, 4) if d else 0.0
    prec, rec = _p(c["auto_ok"], auto), _p(c["auto_ok"], known)
    proposed = auto + review
    return dict(
        n=n, known=known, not_in_registry=opened, auto_links=auto, review_queue=review, unmatched=c["un_missed"] + c["un_open"],
        auto_precision=prec, auto_recall=rec, auto_f1=round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0,
        false_merges=c["auto_wrong"] + c["auto_open"], false_merge_rate=_p(c["auto_wrong"] + c["auto_open"], auto),
        false_splits=c["un_missed"], false_split_rate=_p(c["un_missed"], known),
        best_candidate_precision=_p(c["auto_ok"] + c["review_ok"], proposed), best_candidate_recall=_p(c["auto_ok"] + c["review_ok"], known),
        review_rate=_p(review, n), review_top_candidate_correct=_p(c["review_ok"], review),
        open_set_correctly_unmatched=_p(c["un_open"], opened) if opened else None,
        open_set_wrongly_linked=c["auto_open"],
    )


def hard_benchmark(er: EntityResolver, seed: int, n_entities: int = 700) -> dict:
    """Out-of-sample test on a harder universe than the demo data. The matcher's own index is restored afterwards.

    Registry: operating companies with sibling holdings, vehicles and sister companies that share the first word.
    Some registered companies differ from an unrelated one by a single letter. Queries: heavy spelling noise (sometimes
    applied twice), country missing half the time, address present for a quarter. Names with **no** counterpart include
    unregistered sister companies, one-letter-off names and the same trade name used by a foreign legal entity.
    """
    from ..synth.names import LEGAL_FORMS as FORMS
    from ..synth.names import SECTOR_WORDS, NameFactory, variant
    rng = np.random.default_rng([seed, 9091])
    nf = NameFactory(np.random.default_rng([seed, 9092]))
    records: list[MasterRecord] = []
    hidden: list[tuple[str, str, str]] = []
    countries = list(FORMS)
    for i in range(n_entities):
        sector, c = str(rng.choice(list(SECTOR_WORDS))), str(rng.choice(countries))
        base, form = nf.company(sector, c)
        root = base.split()[0]
        records.append(MasterRecord(f"H{i}", f"{base} {form}", c, "operating", _random_address(rng)))
        words = [w for w in SECTOR_WORDS[sector] if f"{root} {w}" != base]
        u = rng.random()
        if u < 0.30:
            records.append(MasterRecord(f"H{i}h", f"{root} Holdings {form}", c, "holding", _random_address(rng)))
        if u > 0.45:
            w = str(rng.choice(words))
            records.append(MasterRecord(f"H{i}s", f"{root} {w} {form}", c, "operating", _random_address(rng)))
            words = [x for x in words if x != w]
        if rng.random() < 0.10 and words:
            hidden.append((f"{root} {words[0]}", form, c))  # an unregistered sister company
        v = rng.random()
        if v < 0.14:  # an unrelated company whose first word is one letter away
            records.append(MasterRecord(f"H{i}n", f"{_one_letter_off(root, rng)} {base.split(' ', 1)[1]} {form}", c, "operating", _random_address(rng)))
        elif v < 0.22:  # the same trade name, but a different legal entity in another country that is not registered
            c2 = str(rng.choice([x for x in countries if x != c]))
            hidden.append((base, str(rng.choice(FORMS[c2])), c2))
        elif v < 0.28:  # one letter away and not registered
            hidden.append((f"{_one_letter_off(root, rng)} {base.split(' ', 1)[1]}", form, c))
    for _ in range(len(hidden) // 2):
        c = str(rng.choice(countries))
        base, form = nf.company(str(rng.choice(list(SECTOR_WORDS))), c)
        hidden.append((base, form, c))
    keep, er_index = er.index, Index(records)
    er.index = er_index
    res: dict[tuple[str, str], Resolution] = {}
    truth, level = [], {}
    try:
        def ask(base: str, form: str, country: str, ref: str, address: str) -> None:
            k = float(rng.choice([0.3, 0.6, 1.0]))
            nm = variant(base, form, rng, k)
            if k == 1.0 and rng.random() < 0.5:
                nm = variant(nm, "", rng, 1.0)
            if ("hard", nm) in res:
                return
            res[("hard", nm)] = er.resolve(nm, country if rng.random() < 0.5 else "", address=address if rng.random() < 0.25 else "")
            truth.append(dict(source="hard", raw_name=nm, true_ref=ref))
            level[nm] = k
        for r in records:
            base, form = r.name.rsplit(" ", 1)
            ask(base, form, r.country, r.ref, r.address)
        for base, form, c in hidden:
            ask(base, form, c, "", _random_address(rng))
        out = evaluate(res, truth)
        out["by_noise"] = {f"{k:.1f}": evaluate(res, [t for t in truth if level[t["raw_name"]] == k]) for k in (0.3, 0.6, 1.0)}
        # baselines on the same queries
        exact = defaultdict(list)
        norm = defaultdict(list)
        for r in records:
            exact[r.name.lower()].append(r.ref)
            norm[r.norm.core].append(r.ref)

        def rule(fn) -> dict:
            rr = {}
            for t in truth:
                hits = fn(t["raw_name"])
                rr[("hard", t["raw_name"])] = Resolution(t["raw_name"], hits[0] if len(hits) == 1 else None, 1.0, "auto" if len(hits) == 1 else "unmatched", "rule", [])
            e = evaluate(rr, truth)
            return {k: e[k] for k in ("auto_precision", "auto_recall", "false_merges", "false_splits")}
        out["baselines"] = dict(exact_name=rule(lambda x: exact.get(x.lower(), [])), normalised_name=rule(lambda x: norm.get(normalize(x).core, [])))
        # reliability of the best-candidate probability
        pts = [(res[("hard", t["raw_name"])].confidence, 1.0 if t["true_ref"] and res[("hard", t["raw_name"])].candidates
                and res[("hard", t["raw_name"])].candidates[0]["ref"] == t["true_ref"] else 0.0) for t in truth]
        P, Y = np.array([x for x, _ in pts]), np.array([v for _, v in pts])
        rows, ece = [], 0.0
        for lo, hi in ((0, .1), (.1, .5), (.5, .7), (.7, .9), (.9, .97), (.97, 1.0001)):
            m = (lo <= P) & (hi > P)
            if m.any():
                rows.append(dict(bin=f"{lo:.2f}–{min(hi, 1):.2f}", n=int(m.sum()), mean_probability=round(float(P[m].mean()), 4), observed_correct=round(float(Y[m].mean()), 4)))
                ece += m.mean() * abs(P[m].mean() - Y[m].mean())
        out["calibration"] = dict(bins=rows, expected_calibration_error=round(float(ece), 4))
        sweep = []
        for th in (0.80, 0.90, 0.95, 0.97, 0.98, 0.99, 0.995):
            rr = {k: Resolution(v.raw_name, v.candidates[0]["ref"] if v.candidates else None, v.confidence,
                                ("auto" if v.confidence >= th and _margin(v) >= er.MARGIN else "review" if v.confidence >= er.REVIEW else "unmatched"), v.method, []) for k, v in res.items()}
            e = evaluate(rr, truth)
            sweep.append(dict(threshold=th, auto_precision=e["auto_precision"], auto_recall=e["auto_recall"], false_merges=e["false_merges"], review_rate=e["review_rate"]))
        out["threshold_sweep"] = sweep
        out["design"] = ("Independent synthetic universe: sibling companies, names one letter apart, foreign namesakes, heavy noise and names that are not in the registry. "
                         "Thresholds were chosen on other seeds of this generator, and training also contains names one letter apart, so it measures this kind of difficulty, "
                         "not accuracy on real registers.")
        return out
    finally:
        er.index = keep


def _one_letter_off(word: str, rng: np.random.Generator) -> str:
    i = int(rng.integers(1, len(word)))
    ch = "aeiou" if word[i] in "aeiou" else "bcdfglmnprstvk"
    options = [x for x in ch if x != word[i]]
    return word[:i] + str(rng.choice(options)) + word[i + 1:]


def _margin(r: Resolution) -> float:
    return r.candidates[0]["p"] - r.candidates[1]["p"] if len(r.candidates) > 1 else (r.candidates[0]["p"] if r.candidates else 0.0)


def find_duplicates(records: list[dict]) -> list[dict]:
    """Pairs of registry entities in *different* groups that may be one party or one group.

    ``records``: dicts with ref, name, legal_form, country, group_id, address, lei, status. A pair becomes a candidate
    only with address or identifier evidence; a shared name alone is never enough. The score is a transparent rule,
    not a probability, and a candidate changes nothing until an analyst confirms it.
    """
    by_addr: dict[str, list[dict]] = defaultdict(list)
    by_lei: dict[str, list[dict]] = defaultdict(list)
    tokens: dict[str, set] = defaultdict(set)
    for r in records:
        r = dict(r, norm=normalize(f"{r['name']} {r['legal_form']}", r["country"]))
        for t in r["norm"].tokens:
            tokens[t].add(r["group_id"])
        if r.get("address"):
            by_addr[normalize_address(r["address"])].append(r)
        if r.get("lei"):
            by_lei[r["lei"]].append(r)
    out: dict[tuple[str, str], dict] = {}
    for table, kind in ((by_lei, "lei"), (by_addr, "address")):
        for value, rows in table.items():
            for i in range(len(rows)):
                for j in range(i + 1, len(rows)):
                    a, b = rows[i], rows[j]
                    if a["group_id"] == b["group_id"]:
                        continue
                    key = (a["ref"], b["ref"])
                    e = out.setdefault(key, dict(a=a, b=b, evidence=[], score=0.0))
                    e["evidence"].append(dict(type=kind, label="Same legal entity identifier" if kind == "lei" else "Same registered address", value=value))
                    e["score"] += 0.9 if kind == "lei" else 0.5
    res = []
    for e in out.values():
        a, b = e["a"], e["b"]
        ta, tb = a["norm"].tokens, b["norm"].tokens
        shared = [t for t in ta if t in tb and len(tokens[t]) <= 4]
        if shared:
            e["evidence"].append(dict(type="rare_word", label="Shared distinctive word", value=", ".join(shared)))
            e["score"] += 0.35
        if "superseded" in (a.get("status"), b.get("status")):
            e["evidence"].append(dict(type="registry_status", label="One registration is marked superseded", value="superseded"))
            e["score"] += 0.15
        if e["score"] < 0.8:
            continue
        strip = ("norm",)
        res.append(dict(a={k: v for k, v in a.items() if k not in strip}, b={k: v for k, v in b.items() if k not in strip},
                        score=round(min(e["score"], 1.0), 2), evidence=e["evidence"],
                        relation="same company, two registrations" if "superseded" in (a.get("status"), b.get("status")) else "financing vehicle of the group"
                        if "financing" in (a.get("kind"), b.get("kind")) else "possible duplicate"))
    return sorted(res, key=lambda d: (-d["score"], d["a"]["ref"], d["b"]["ref"]))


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
