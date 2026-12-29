"""Reading the schedule of a lender that nobody has studied by hand.

Lenders tag their schedules in very different ways. Some restate every company as a subtotal, some print the loans of a
joint venture between their own, some add money market funds. Which lines belong to the lender itself is decided here by one
test: the lines that are kept must add up to the fair value and the cost the filing states. The readings are tried in a
fixed order, from the plainest to the most specific. If none reproduces the totals, the closest plain reading is used and
the difference is reported with it; nothing is adjusted to fit.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache

from . import reading as rd

SUBSTANCE = ("Investment Owned, Cost", "Investment Owned, Balance, Principal Amount", "Investment Owned, Balance, Shares", "Investment Owned, Face Amount",
             "Investment Owned, Balance, Contracts")
CASH = re.compile(r"money market|treasury (?:bill|sec|fund|oblig|instrum|portfolio)|u\.?\s?s\.? treasur|government (?:portfolio|fund|securit|money|oblig|institution)|cash (?:and cash )?equivalent|"
                  r"short[- ]term invest|liquidity (?:t-)?fund|t-fund|institutional (?:shares|class)|restricted cash|^cash\b|other cash", re.I)
TOTAL = re.compile(r"^(?:grand |sub)?total\b(?!\s+(?:[A-Z]\w+\s+)*(?:LLC|Inc|LP|Corp|SE|SA)\b)", re.I)
VENTURE = re.compile(r"\b(?:jv|joint venture|slf|senior loan (?:fund|program)|credit fund|loan fund|credit partners|opportunit\w+ (?:fund|partners|llc)|program|co-?invest\w*)\b", re.I)


@dataclass
class Choice:
    """Which lines are the lender's own, how that was decided, and what was left out."""

    keep: set[int]
    how: str
    exact: bool
    cost_exact: bool | None
    tolerance: float
    left: list[tuple[str, int, float]] = field(default_factory=list)


@dataclass
class _Row:
    i: int
    text: str
    fv: float | None
    cost: float | None
    cells: dict[str, str]


def unit_of(values: Iterable[float]) -> float:
    """The unit amounts are rounded to: 1, 1,000, 100,000 or 1,000,000."""
    vs = [abs(v) for v in values if v]
    if len(vs) < 3:
        return 1.0
    for u in (1e6, 1e5, 1e3):
        if sum(abs(v / u - round(v / u)) < 1e-6 for v in vs) >= 0.98 * len(vs):
            return u
    return 1.0


def _segments(text: str) -> list[str]:
    return [x.strip() for x in re.split(r"\s*\|\s*|\s+[-–]\s+", text) if x.strip()]


def _subtotals(rows: list[_Row], tol: float) -> set[int]:
    """Lines that restate the sum of the lines printed below them: their text is the beginning of the others."""
    ordered = sorted((r for r in rows if r.fv is not None), key=lambda r: r.text.lower())
    out: set[int] = set()
    for k, r in enumerate(ordered):
        head, below = r.text.lower().rstrip(" -|,") + " ", []
        for q in ordered[k + 1:k + 4000]:
            if not (q.text.lower() + " ").startswith(head):
                break
            below.append(q)
        if len(below) > 1:
            seen, total = [], 0.0
            for q in below:  # count each branch once, at its highest level
                t = q.text.lower().rstrip(" -|,") + " "
                if any(t.startswith(s) for s in seen):
                    continue
                seen.append(t)
                total += q.fv or 0.0
            leaves = sum(q.fv or 0.0 for j, q in enumerate(below) if j + 1 == len(below) or not below[j + 1].text.lower().startswith(q.text.lower().rstrip(" -|,") + " "))
            if r.fv and (abs(total - r.fv) <= tol or abs(leaves - r.fv) <= tol):
                out.add(r.i)
    return out


def choose(reads: list[rd.Read], fair_value: float | None, cost: float | None) -> Choice:
    """Decide which of a filing's current lines make up its own schedule."""
    every = [_Row(i, r.identifier, r.value("fair_value"), r.value("cost"), r.cells) for i, r in enumerate(reads)]
    empty = [r for r in every if r.fv is None and r.cost is None]
    totals = [r for r in every if (r.fv is not None or r.cost is not None) and TOTAL.match(r.text) and len(reads) > 1]
    aside = {r.i for r in (*empty, *totals)}
    rows = [r for r in every if r.i not in aside]
    unit = unit_of([r.fv for r in rows if r.fv] + ([fair_value] if fair_value else []))
    tol = max(1.0, unit * min(len(rows), 60) ** 0.5) if unit > 1 else 1.0

    def add(rs: Iterable[_Row], what: str = "fv") -> float:
        return sum(getattr(r, what) or 0.0 for r in rs)

    def test(rs: list[_Row]) -> tuple[bool, bool | None]:
        return (fair_value is not None and abs(add(rs) - fair_value) <= tol, None if cost is None else abs(add(rs, "cost") - cost) <= tol)

    solid = [r for r in rows if any(c in r.cells for c in SUBSTANCE)]
    ours = [r for r in rows if rd.VENTURE_AXIS not in r.cells]
    bases = [("Every line of the schedule", rows), ("Every line that states a cost, a principal or a number of shares; the others restate a company as a whole", solid),
             ("Every line that is not marked as belonging to a subsidiary", ours),
             ("Lines that state a cost, a principal or shares and are not marked as belonging to a subsidiary", [r for r in solid if rd.VENTURE_AXIS not in r.cells]),
             ("Lines that state a cost and are not marked as belonging to a subsidiary", [r for r in ours if r.cost is not None])]
    whole = {r.i: r for r in rows}

    def done(rs: list[_Row], how: str, fits: tuple[bool, bool | None], label: str = "") -> Choice:
        keep = {r.i for r in rs}
        rest = [r for i, r in whole.items() if i not in keep]
        left: dict[str, list[_Row]] = defaultdict(list)
        for r in rest:
            left["lines marked as belonging to a subsidiary" if rd.VENTURE_AXIS in r.cells else "lines that restate a company as a whole" if not any(c in r.cells for c in SUBSTANCE)
                 else label or "lines that belong to another schedule"].append(r)
        left |= {k: v for k, v in (("totals and subtotals printed as lines", totals), ("lines that state neither a fair value nor a cost", empty)) if v}
        return Choice(keep, how, fits[0], fits[1], tol, [(k, len(v), add(v)) for k, v in left.items()])

    if fair_value is not None:
        near = None
        for how, rs in bases:
            ok = test(rs)
            if ok[0] and ok[1] is not False:
                return done(rs, how, ok)
            near = near or (done(rs, how, ok) if ok[0] else None)
        for how, rs in bases:  # subtotals printed as lines
            sub = _subtotals(rs, tol)
            if sub and (ok := test(less := [r for r in rs if r.i not in sub]))[0] and ok[1] is not False:
                return done(less, how + ", without the subtotals printed among them", ok, "subtotals")
        tried: set[frozenset[int]] = set()
        for how, rs in bases:
            same = frozenset(r.i for r in rs)
            if len(rs) < 2 or same in tried:
                continue
            tried.add(same)
            over, dear = add(rs) - fair_value, None if cost is None else add(rs, "cost") - cost
            for label, group in _groups(rs):
                if abs(over - add(group)) > tol or len(group) == len(rs):
                    continue
                fits = None if dear is None else abs(dear - add(group, "cost")) <= tol
                if len(rs) - len(group) < max(2, 0.03 * len(rs)):
                    continue  # one line that happens to equal the total is the total, not a schedule
                if fits is False and near is None and len(group) > 1 and (unit == 1 or "column" in label or label.startswith("cash") or "joint venture" in label):
                    ids = {r.i for r in group}
                    near = done([r for r in rs if r.i not in ids], f"{how}, without {label}", (True, False), label)
                if fits or (fits is None and len(group) > 1) or label.startswith("cash"):
                    ids = {r.i for r in group}
                    return done([r for r in rs if r.i not in ids], f"{how}, without {label}", (True, fits), label)
        if near:
            return near
    # nothing fits: the plainest reading that comes closest, and the gap is shown
    pick = min(bases, key=lambda b: abs(add(b[1]) - fair_value)) if fair_value is not None else bases[3]
    return done(pick[1], pick[0], test(pick[1]))


def _groups(rs: list[_Row]) -> Iterable[tuple[str, list[_Row]]]:
    """Groups that could belong to somebody else, each with a description of what they have in common."""
    cash = [r for r in rs if CASH.search(r.text)]
    joint = [r for r in rs if (s := _segments(r.text)) and len(s) > 1 and (VENTURE.search(s[-1]) or VENTURE.search(s[0]))]
    if cash:
        yield "cash and money market funds", cash
    if joint:
        yield "lines labelled with a joint venture", joint
    if cash and joint:
        yield "cash and money market funds or lines labelled with a joint venture", [r for r in rs if r.i in {x.i for x in (*cash, *joint)}]
    by: dict[tuple[str, str], list[_Row]] = defaultdict(list)
    for r in rs:
        seg, w = _segments(r.text), r.text.split()
        if len(seg) > 1:
            by[("tail", seg[-1].lower())].append(r)
            by[("head", seg[0].lower())].append(r)
            by[("head", " | ".join(seg[:2]).lower())].append(r)
        for k in range(1, 7):
            if len(w) > k:
                by[("start", " ".join(w[:k]).lower())].append(r)
    cols = Counter(c for r in rs for c in r.cells)
    for c, n in cols.items():
        if 0 < n < len(rs) and c not in rd.HEAD:
            by[("with", c)] = [r for r in rs if c in r.cells]
            by[("without", c)] = [r for r in rs if c not in r.cells]
    for (kind, key), g in sorted(by.items(), key=lambda kv: -len(kv[1])):
        if 1 < len(g) < len(rs):
            yield {"tail": f"the lines that end in \"{key}\"", "head": f"the lines under \"{key}\"", "start": f"the lines that begin with \"{key}\"", "with": f"the lines that carry the column \"{key}\"",
                   "without": f"the lines that lack the column \"{key}\", as the schedule of another entity does"}[kind], g
    for r in rs:
        yield f"the line \"{r.text[:80]}\"", [r]


# ---------------------------------------------------------------------------------------------- names in printed text
_SUFFIX = r"(?:LLC|L\.L\.C|Inc|Incorporated|Corp|Corporation|Company|Co|LP|L\.P|LLP|L\.L\.P|Ltd|Limited|PLC|GmbH|AG|SE|SA|S\.A|SAS|S\.A\.S|S\.à\s?r\.l|Sarl|S\.a\.?\s?r\.l|B\.V|BV|N\.V|AB|A/S|AS|ApS|Oy|Pty|ULC|(?-i:SpA|SPA)|S\.p\.A|S\.r\.l|Srl|SCA|SCSp|KG|Trust|Holdings|Holdco|Topco|Midco|Bidco|Intermediate|Parent|Buyer|Acquisition|Purchaser|Borrower|Merger Sub|Group|Partners|Fund)"
COMPANY = re.compile(rf"\b{_SUFFIX}\b\.?", re.I)
LEGAL = re.compile(r"\b(?:LLC|L\.L\.C|Inc|Incorporated|Corp|Corporation|LP|L\.P|LLP|Ltd|Limited|PLC|GmbH|S\.A|SAS|S\.à\s?r\.l|Sarl|S\.a\.?\s?r\.l|B\.V|BV|N\.V|ULC|(?-i:SpA|SPA)|S\.p\.A|S\.r\.l|ApS|Pty|AB|Oy)\b\.?", re.I)

INDUSTRIES = """Aerospace & Defense|Aerospace and Defense|Air Freight & Logistics|Asset Management & Custody Banks|Auto Components|Automobile Components|Automobiles|Automotive|Automotive Parts & Equipment|Banking, Finance, Insurance & Real Estate|Banking|Banks|
Beverages|Beverage, Food & Tobacco|Beverage, Food, & Tobacco|Beverage, Food and Tobacco|Biotechnology|Broadcasting & Subscription|Broadline Retail|Building Products|Business Services|Capital Equipment|Capital Goods|Capital Markets|Chemicals|Chemicals, Plastics & Rubber|Chemicals, Plastics, & Rubber|
Commercial & Professional Services|Commercial and Professional Services|Commercial Services & Supplies|Commercial Services and Supplies|Communications Equipment|Construction & Building|Construction & Engineering|Construction and Engineering|Construction Materials|Construction Machinery|
Consumer Discretionary Distribution & Retail|Consumer Durables & Apparel|Consumer Finance|Consumer goods: Durable|Consumer goods: Non-Durable|Consumer Goods: Durable|Consumer Products|Consumer Services|Consumer Staples Distribution & Retail|Consumer Staples Retailing|Containers & Packaging|
Containers and Packaging|Containers, Packaging & Glass|Distribution|Distributors|Diversified Consumer Services|Diversified Financial Services|Diversified Financials|Diversified Support Services|Diversified Telecommunication Services|Education|Education Services|Electric Utilities|Electrical Equipment|
Electronic Equipment, Instruments & Components|Energy|Energy: Electricity|Energy: Oil & Gas|Energy Equipment & Services|Environmental Industries|Environmental & Facilities Services|Finance|FIRE: Finance|FIRE: Insurance|FIRE: Real Estate|Financial Services|Financials|Food & Staples Retailing|Food Products|
Food, Beverage & Tobacco|Food and Beverage|Forest Products & Paper|Gas Utilities|Ground Transportation|Healthcare|Health Care|Healthcare & Pharmaceuticals|Healthcare Equipment and Services|Health Care Equipment & Services|Health Care Equipment & Supplies|Health Care Equipment and Supplies|
Health Care Facilities|Health Care Providers & Services|Health Care Providers and Services|Healthcare Providers and Services|Health Care Services|Health Care Technology|Healthcare Technology|High Tech Industries|Hotel, Gaming & Leisure|Hotel, Gaming, and Leisure|Hotel, Gaming, & Leisure|Hotels, Restaurants & Leisure|
Hotels, Restaurants and Leisure|Household & Personal Products|Household Durables|Household Products|Human Resource Support Services|Independent Power and Renewable Electricity Producers|Industrial Conglomerates|Industrial Machinery|Industrial Machinery & Supplies & Components|Industrials|Information Technology|Infrastructure|Insurance|Insurance Services|
Interactive Media & Services|Internet Services|Internet Software and Services|IT Services|Leisure Products|Life Sciences|Life Sciences Tools & Services|Life Sciences Tools and Services|Machinery|Manufacturing|Marine|Materials|Media|Media & Entertainment|Media: Advertising, Printing & Publishing|
Media: Broadcasting & Subscription|Media: Diversified & Production|Metals & Mining|Multi-Utilities|Office Services & Supplies|Oil & Gas Storage & Transportation|Oil, Gas & Consumable Fuels|Oil, Gas and Consumable Fuels|Packaging|Paper & Forest Products|Passenger Airlines|Personal Care Products|Personal Products|
Pharmaceuticals|Pharmaceuticals, Biotechnology & Life Sciences|Professional Services|Real Estate|Real Estate Management & Development|Research & Consulting Services|Retail|Retail and Consumer Products|Retailing|Road & Rail|Semiconductors & Semiconductor Equipment|Services: Business|Services: Consumer|
Software|Software & Services|Software and Services|Specialized Consumer Services|Specialty Retail|Sovereign & Public Finance|Structured Finance|Technology|Technology Hardware & Equipment|Technology Hardware, Storage & Peripherals|Telecommunications|Telecommunication Services|Textiles, Apparel & Luxury Goods|
Textiles, Apparel and Luxury Goods|Trading Companies & Distributors|Trading Companies and Distributors|Transportation|Transportation: Cargo|Transportation: Consumer|Transportation Infrastructure|Transportation Services|Utilities|Utilities: Electric|Utilities: Oil & Gas|Water Utilities|Wholesale|
Wireless Telecommunication Services|Application Software|Systems Software|Investment Funds|Investment Vehicles|Multi-Sector Holdings|Advertising|Aviation|Commercial Services|Consumer Discretionary|Consumer Staples|Communication Services"""
_INDUSTRY = {re.sub(r"[^a-z0-9]+", "", x.lower().replace("&", "and")): x.strip() for x in INDUSTRIES.replace("\n", "").split("|") if x.strip()}
_CATEGORY = r"""investmentsnon-controlled/ ?non-affiliated|type ncna(?: inv\.?)?|debt and equity inv\.|investments? in |inv in |investments? made in the |portfolio investments?|portfolio compan(?:y|ies)|prtfl comp|ncna|non[- ]?qualifying|qualifying|investments?|debt securities|debt|equity securities|equity and other|equity|securities|
(?:non|un)[- ]?control(?:led)?(?: ?/ ?|,? and |,? |,)(?:non|un)[- ]?affiliated?(?: issuers?| investments?| portfolio compan(?:y|ies)| company)?s?|(?:non[- ]?)?controlled(?:,? ?/ ?|,? | and )(?:non[- ]?)?affiliated?(?: issuers?| investments?| company)?s?|
(?:non[- ]?|un)?affiliated?(?: issuers?| investments?| company| companies)?|(?:non[- ]?)?controlled(?: investments?)?|control investments?|united states|u\.?s\.?a?\.?|canada|united kingdom|europe|north america|corporate|senior secured|secured|unsecured|
(?:first|1st|second|2nd|third)[- ]lien(?:/? ?(?:senior )?(?:secured|sl))?(?: debt| loans?| term loans?| notes?)?|ptfl|prtfl|port(?:folio)?co\.?|nc/na|inv(?:s|estment)?|cmp|comp|cos?\.|company|companies|snr|sr\.?|scrd|fst|snd|len|lien|bnk|bank|lns|lndg|drt|direct lending|flss|corporate (?:debt|bonds?)|us corporate debt|united states of america|canadian|debt and equity(?: investments?)?|convertible notes?|short[- ]term investments?|growth capital loans?|equipment (?:financings?|loans?)|senior|class of investment|percentage of net assets|-?\d+(?:\.\d+)?%? of (?:shareholders?'?s?'? equity|net assets)|non[- ]?|unitranche(?: loans?| debt)?|first[- ]out|last[- ]out|one stop|flsdsd|flsd|slsd|sd/cn|subordinated(?: debt| notes?| loans?)?|mezzanine(?: debt)?|common stocks?|common equity|preferred (?:stocks?|equity|securities)|
warrants?|l\.?p\.? interests?|llc interests?|other|structured (?:products?|credit|finance)(?: investments?)?|asset[- ]backed(?: securities| finance)?|joint ventures?|investment funds?|collateralized loan obligations?|clos?|loans?|notes?|bonds?|bank debt|term loans?|private|specialty finance|issuer name|issuer|portfolio|total|of|and|in|the|-+|–|:|,|/|\.|\d+(?:\.\d+)?%? ?"""
# words that lenders use for their own programmes; what is left of a name must hold more than these
_PLAIN = {"direct", "lending", "program", "programme", "fund", "loan", "credit", "partners", "strategies"}
_CUTS = re.compile(r"\b(?:first lien|second lien|1st|2nd|term loan|revolv\w+|delayed draw|unsecured|subordinated|warrants?|units?|shares?|class [a-z0-9]|interests?|notes?|preferred stock|common stock)\b", re.I)
# "Holdings LLC": a suffix and a legal form with no name in front of them
_BARE = re.compile(rf"(?:Holdings?|Holdco|Topco|Midco|Bidco|Intermediate|Parent|Buyer|Acquisition|Group)\b[\s,]*(?:{LEGAL.pattern})", re.I)
_FORM = re.compile(_SUFFIX.replace("|Co|", "|").replace("|AG|SE|SA|", "|").replace("|AB|A/S|AS|", "|") + r"\b", re.I)
_COUNTRY = re.compile(r"(?:Australia|Austria|Belgium|Bermuda|Brazil|Cayman Islands|Denmark|Finland|France|Germany|Guernsey|India|Ireland|Israel|Italy|Japan|Jersey|Luxembourg|Mexico|Netherlands|New Zealand|Norway|Poland|Portugal|Singapore|Spain|Sweden|Switzerland)[\s\-–:,/.|]+", re.I)
_LEAD = re.compile("^(?:" + _CATEGORY.replace("\n", "") + r")(?=[\s\-–:,/.|(]|$)[\s\-–:,/.]*", re.I)
_CANADIAN = re.compile(r"\d{6,9} (?:B\.? ?C\b|Canada|Ontario|Alberta|Qu[eé]bec)", re.I)
_NUMBERED = re.compile(r"\d[\d,.\-]*\s+(?=[A-Za-z0-9])")
_INTEREST = re.compile(r"(?:LP|L\.P\.|LLC|L\.L\.C\.|Limited|General)(?: Liability(?: Company| Co\.?)?)?(?: Partner(?:ship)?s?)?(?: (?:Interests?|Units?|Shares?|Class \w+|Common|Preferred|Equity|Membership))*(?:[ \d.\-]*)$", re.I)
_STOP = re.compile(r"\s(?:Investment Type|Type|Instrument|Region|Security|Original Purchase|Asset Type|Commitment Type|Facility Type|Acquisition (?:Date|\d)|Initial Acquisition|Initial Term|Maturity(?: Date)?|Reference Rate|Interest Rate|Interest|Current Coupon|Coupon|Investment (?:Date|Coupon|First|Second|Senior|Common|Preferred|Equity|Unsecured|Warrants?|Delayed|Revolv\w+|Term|Subordinated|LP|LLC|Class|Units?|Shares?|Structured|Ordinary|Series|Sr|Snr)|Sr Secured|Fst Len|(?:First|Second)[- ]Lien|(?:Senior|Unsecured|Subordinated) (?:Secured|Unsecured|Subordinated|Loan|Notes?|Debt)|Delayed Draw|Revolv(?:er|ing)|Term Loan|Preferred (?:Stock|Units?|Equity|Shares)|Common (?:Stock|Units?|Equity|Shares)|"
                   r"Industry|Date \d|Spread|SOFR|SONIA|EURIBOR|LIBOR|Floor|PIK|Due|S ?\+|E ?\+|SN ?\+|L ?\+|P ?\+|Par|Rate|One stop|Units?/|Member Units|First Out|Last Out|\(?\$|\d+(?:\.\d+)?%)\b.*$|\s\d{1,2}/\d{1,2}/\d{2,4}.*$", re.I)


@lru_cache(maxsize=8192)
def industry_in(text: str) -> str | None:
    return _INDUSTRY.get(re.sub(r"[^a-z0-9]+", "", re.sub(r"\s+\d+(?:\.\d+)?$", "", text).lower().replace("&", "and")))


_FIRST_WORDS = {}
for _k, _v in _INDUSTRY.items():
    _FIRST_WORDS.setdefault(re.sub(r"[^a-z]", "", _v.split()[0].lower()), []).append(_v)


def _named(rest: str) -> bool:
    """Whether a name is left in front of the legal form: in `2080 Media, Inc.` the industry word is the name."""
    m = LEGAL.search(rest)
    if m and not m.start() and re.match(r"\s*(?!and\b)[A-Za-z]", rest[m.end():]):
        m = None  # "AB Centers Acquisition Corporation" begins with letters that only look like a legal form
    front = rest[:m.start()] if m else rest
    if (words := {w.lower() for w in re.findall(r"[A-Za-z]+", front)}) and words <= _PLAIN and not re.search(r"\d", front):
        return False  # "Senior Direct Lending Program, LLC" is a name from its first word on
    return bool(words) and bool(re.search(r"[A-Za-z]{2}", rest))


def _strip_lead(text: str) -> tuple[str, str | None]:
    """Remove category words and an industry printed in front of a company's name."""
    s, industry = text.strip(), None
    if (m := _NUMBERED.match(s)) and _strip_lead(rest := s[m.end():])[0] == rest:
        return s, None  # "3 Step Sports LLC": the number belongs to the name unless a category follows it
    if (m := re.match(r"U\.?S\.? (?=[A-Z])", s)) and _strip_lead(rest := s[m.end():])[0] == rest:
        return s, None  # "US Salt Investors, LLC", but "US Corporate Debt …" is a heading
    for _ in range(24):
        before = s
        if _CANADIAN.match(s):
            break  # "1596213 B.C. Ltd.": there the number is the name
        w = s.split()
        if w:
            best = ""
            for name in _FIRST_WORDS.get(re.sub(r"[^a-z]", "", w[0].lower()), []):
                n = len(name.split())
                for take in (n, n + 1, n - 1):  # "&" and "and" may be written as one word or none
                    if 0 < take <= len(w) and not w[take - 1].isdigit() and industry_in(" ".join(w[:take])) == name and len(" ".join(w[:take])) > len(best):
                        best = " ".join(w[:take])
            if best and industry is None and len(w) > len(best.split()) and _named(after := " ".join(w[len(best.split()):])) and not _BARE.match(after):
                industry, s = industry_in(best), s[len(best):].lstrip(" -–:,/.|") if s.startswith(best) else " ".join(w[len(best.split()):])
                continue
        if (m := _COUNTRY.match(s)) and _LEAD.match(s[m.end():]):  # a country is a heading only when another heading follows it
            s = s[m.end():]
            continue
        m = _LEAD.match(s)
        if m and m.end() < len(s) and m.end() > 0:
            rest = s[m.end():].strip()
            # a word such as "Private" or "Corporate" can begin a company's name: stop when little would remain
            if len(rest) < 3 or not _named(rest) or _FORM.match(rest):
                break
            s = rest
        if s == before:
            break
    return s, industry


@lru_cache(maxsize=65536)
def company_in(identifier: str) -> tuple[str, str | None]:
    """The company named in a printed line, and the industry when it is printed too.

    The name is read, not known: it stands for "the text that names a company here". Lines whose text gives the same name
    are grouped, and the interface says that the grouping rests on printed text.
    """
    s = re.sub(r"\s+", " ", re.sub(r"(\w)amp;(\w)", r"\1&\2", identifier).replace(" amp; ", " & ").replace("&amp;", "&")).strip()
    industry = None
    parts = [x.strip() for x in s.split("|") if x.strip()]
    if len(parts) > 1:
        rest = []
        for x in parts:
            if ind := industry_in(x):
                industry = industry or ind
            elif _strip_lead(x)[0] and _LEAD.sub("", re.sub(r"\s\d+$", "", x)) != "" and not re.fullmatch(r"(?:" + _CATEGORY.replace("\n", "") + r"|\s|,|/|\d)+", x, re.I):
                rest.append(x)
        rest = [x for x in rest if not _INTEREST.match(x)] or rest
        named = [x for x in rest if LEGAL.search(x)] or [x for x in rest if COMPANY.search(x)] or rest
        s = named[0] if named else parts[0]
    if (m := re.search(r"\bIssuer Name\s+(.+)$", s)) or (m := re.match(r"(?:Industry|CI, Ind) .{3,}?, Company (.+)$", s)):
        s = m.group(1)
    if m := re.match(r"(?:LP|LLC) Interests? \((.+)\)$", s):
        s = m.group(1)
    s, ind = _strip_lead(re.sub(r"^\(\d{1,2}\)\s*", "", s))
    s = re.sub(r"^\(\d{1,2}\)\s*", "", s)
    industry = industry or ind
    s = re.sub(r"\s*\((?:revolver|delayed draw|term loan|ddtl|incremental|first lien|second lien)[^)]*\)|\s*\[member\]", "", s, flags=re.I)
    legal = re.match(rf"^(.{{3,}}?{LEGAL.pattern}(?:[,\s]+(?:\d{{4}}\s+)?(?:{LEGAL.pattern}))*(?:\s*\([^)]*\))?)", s, re.I)
    if m := legal:
        s = m.group(1) + (f", {rest}" if industry is None and industry_in(rest := s[m.end():].strip(" ,|-")) else "")
    else:
        s = _STOP.sub("", s)
    s = re.sub(r"\s+[-–]\s+(?:LP|LLC|Class|Common|Preferred|Units?|Shares?|Subordinated|Term|First|Second|Senior|Series|Warrants?|Delayed|Revolv\w*|Equity|Junior|Ordinary|Perpetual|Investor|Unsecured|Mezzanine|Membership|Member|Income|\d).*$", "", s, flags=re.I)
    cut = rd.issuer_name(s)
    # "SLR Senior Lending Program LLC": before a legal form, words such as Senior or Equity are part of the name
    s = cut if not legal or not s.startswith(cut) or _CUTS.search(s[len(cut):]) else re.sub(r"\b(LLC|LP|Holdings|Solutions)\.$", r"\1", re.sub(r"\s*\([a-z]\)$", "", s))
    s = re.sub(r"\s+(?:\d{1,2}|I{1,3})$" if LEGAL.search(re.sub(r"\s+\d{1,2}$", "", s)) else r"\s+\d{1,2}$", "", s)
    # "Mobotrex, LLC Mobotrex, LLC": some lenders print the name twice
    s = re.sub(r"(?:,| -)\s*(?:debt investments?|equity investments?|unfunded.*|drawn|undrawn)$", "", s, flags=re.I)
    if (tail := re.search(rf"^(.*?\b{LEGAL.pattern}(?:\s*\([^)]*\))?)[,\s]+(.+)$", s, re.I)) and (ind2 := industry_in(tail.group(2))):
        s, industry = tail.group(1), industry or ind2  # the industry printed after the name
    half = len(s) // 2
    if len(s) > 10 and s[:half].strip() == s[half:].strip():
        s = s[:half].strip()
    return (s.strip(" ,-–|/:") or identifier[:120]), industry


_RATE = ((re.compile(r"\bEURIBOR|\bE ?\+", re.I), "EURIBOR"), (re.compile(r"\bSONIA|\bSN ?\+", re.I), "SONIA"), (re.compile(r"\bCORRA|\bC ?\+", re.I), "CORRA"),
         (re.compile(r"\bSOFR|\bSF ?\+|\bS ?\+", re.I), "SOFR"), (re.compile(r"\bPrime\b(?! [A-Z][a-z])|\bP ?\+", re.I), "Prime"))


def rate_in(identifier: str) -> str | None:
    """The reference rate named in a printed line, as in ``S+525`` or ``3M SOFR + 5.00%``."""
    return next((name for rx, name in _RATE if rx.search(identifier)), None)


def book(reads: list[rd.Read]) -> rd.IssuerBook:
    """Companies by the name printed in their lines, for lenders that do not tag their issuers."""
    names: dict[str, Counter] = defaultdict(Counter)
    first: dict[tuple[str, str], str] = {}
    out = rd.IssuerBook()
    for r in reads:
        n = company_in(r.identifier)[0]
        k = rd.bare(n) or rd.bare(r.identifier) or r.identifier
        names[k][n] += 1
        first.setdefault((k, n), r.identifier)
    for k, c in names.items():
        n = max(c, key=lambda x: (c[x], -len(x)))
        member = "name:" + k[:150]
        out.entries[member] = rd.IssuerEntry(member, n[:240], first[(k, n)], [])
        out.by_name[k] = member
    return _Printed(out.entries, {}, out.by_name, Counter())


class _Printed(rd.IssuerBook):
    def issuer(self, r: rd.Read) -> tuple[str | None, str | None]:
        n = company_in(r.identifier)[0]
        return self.by_name.get(rd.bare(n) or rd.bare(r.identifier) or r.identifier), None


KIND_WORDS = (("equity", r"\b(?:warrants?|common (?:stock|equity|units?|shares?)|preferred|equity|member(?:ship)? (?:units?|interests?)|class [a-z0-9-]+ (?:units?|shares?|common|preferred|interests?)|lp (?:units?|interests?)|llc (?:units?|interests?)|partnership interests?|ordinary shares?|units?|shares?|stock)\b"),
              ("second_lien", r"\b(?:second|2nd)[- ]lien|\bslsd\b"), ("junior", r"\b(?:unsecured|subordinated|mezzanine|junior)\b"),
              ("first_lien", r"\b(?:first|1st)[- ]lien|\bflsd(?:sd)?\b|unitranche|\bone stop\b|\bsenior secured\b|\bsecured debt\b|\bterm loans?\b|\brevolv\w+|\bdelayed draw\b|\bsecured loan\b"))
_KINDS = [(k, re.compile(p, re.I)) for k, p in KIND_WORDS]


@lru_cache(maxsize=65536)
def kind_in(identifier: str, company: str, debt_terms: bool) -> str:
    """The instrument class named in a printed line. What the text does not say is not classified."""
    text = identifier.replace(company, " ")
    for k, rx in (_KINDS[1], _KINDS[2], _KINDS[3], _KINDS[0]) if debt_terms else (_KINDS[1], _KINDS[3], _KINDS[2], _KINDS[0]) if not _KINDS[0][1].search(text) else (_KINDS[0],):
        if rx.search(text):
            return k
    return "other"
