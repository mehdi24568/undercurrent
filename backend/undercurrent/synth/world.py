"""Structural simulation of a fictional lender's universe, 2018Q1-2026Q3.

Data-generating process (documented in docs/DATA.md):

* Each borrower group has a latent credit-health state ``z`` following an AR(1)
  process driven by a persistent quality level, the synthetic macro factor,
  sector stress episodes and idiosyncratic noise.
* Revenue growth and EBITDA margin load on ``z``; interest follows facility
  terms (floating legs reprice with the base rate); cash, revolver usage,
  PIK toggles, covenant tests and sponsor equity support follow from cash flow.
* Default occurs on liquidity exhaustion, deep distress with sub-1x coverage,
  covenant acceleration, or a small unpredictable jump-to-default.
* **Contagion**: when a key customer defaults (or is in deep distress) its
  suppliers take a health shock and a permanent revenue loss proportional to
  their revenue dependence. This is why network features carry real signal.
* **Hidden leverage**: a few groups fund themselves off-balance-sheet
  (receivables SPV and/or factoring) while inflating adjusted EBITDA and
  receivables. Their reported debt excludes these claims; the claims are only
  visible through fund look-through reports and collateral-registry filings.

The output is a set of *raw source files* in heterogeneous formats with noisy
names, as a bank would really receive them, plus ground-truth files used only
for evaluation.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .calendar import (
    AS_OF,
    BASE_RATE,
    GDP_YOY,
    HY_SPREAD_BP,
    KNOWLEDGE_DATE,
    PERIODS,
    T,
    add_days,
    macro_factor,
    maturity_in_force,
    period_end,
)
from .names import NameFactory, variant

GENERATOR_VERSION = "2.0.0"  # 1.1: recorded time; 2.0: identifiers, FX, securities, contingents, derivatives, guarantees, collateral, tokenised

SECTORS: dict[str, dict] = {
    "SWT": dict(name="Software & IT Services", margin=0.27, growth=0.07, beta=0.45, capex=0.03, dso=62, dio=5, dpo=30, opex=0.35, da=0.03, stress=[("2025Q1", "2026Q3", 0.45)]),
    "HCS": dict(name="Healthcare Services", margin=0.14, growth=0.05, beta=0.30, capex=0.035, dso=48, dio=8, dpo=28, opex=0.20, da=0.03, stress=[("2022Q3", "2024Q2", 0.5)]),
    "IND": dict(name="Industrial Manufacturing", margin=0.15, growth=0.03, beta=1.0, capex=0.045, dso=58, dio=70, dpo=45, opex=0.12, da=0.04, stress=[("2020Q2", "2020Q4", 0.6)]),
    "AUT": dict(name="Auto Components", margin=0.115, growth=0.02, beta=1.35, capex=0.05, dso=55, dio=55, dpo=50, opex=0.10, da=0.045, stress=[("2020Q2", "2020Q4", 0.9), ("2024Q3", "2026Q3", 0.6)]),
    "CRT": dict(name="Consumer Retail", margin=0.095, growth=0.02, beta=1.25, capex=0.03, dso=12, dio=80, dpo=40, opex=0.25, da=0.03, stress=[("2020Q1", "2020Q4", 1.1), ("2025Q2", "2026Q3", 0.5)]),
    "BSV": dict(name="Business Services", margin=0.16, growth=0.05, beta=0.70, capex=0.02, dso=60, dio=0, dpo=25, opex=0.22, da=0.025, stress=[]),
    "BLD": dict(name="Building Products", margin=0.15, growth=0.03, beta=1.1, capex=0.04, dso=50, dio=60, dpo=40, opex=0.15, da=0.035, stress=[("2022Q3", "2023Q4", 0.6)]),
    "FNB": dict(name="Food & Beverage", margin=0.12, growth=0.03, beta=0.40, capex=0.04, dso=30, dio=35, dpo=35, opex=0.14, da=0.035, stress=[("2022Q2", "2023Q1", 0.4)]),
    "TRL": dict(name="Transportation & Logistics", margin=0.105, growth=0.03, beta=1.15, capex=0.06, dso=45, dio=0, dpo=30, opex=0.08, da=0.06, stress=[("2023Q1", "2024Q1", 0.7)]),
    "CHM": dict(name="Specialty Chemicals", margin=0.17, growth=0.02, beta=1.0, capex=0.05, dso=55, dio=60, dpo=45, opex=0.13, da=0.045, stress=[("2023Q2", "2024Q3", 0.6)]),
    "MED": dict(name="Media & Telecom", margin=0.24, growth=-0.01, beta=0.80, capex=0.08, dso=50, dio=0, dpo=35, opex=0.20, da=0.07, stress=[("2023Q1", "2026Q3", 0.3)]),
}
SECTOR_WEIGHTS = {"SWT": 0.12, "HCS": 0.10, "IND": 0.13, "AUT": 0.08, "CRT": 0.09, "BSV": 0.12, "BLD": 0.08,
                  "FNB": 0.08, "TRL": 0.08, "CHM": 0.07, "MED": 0.05}
CUSTOMER_SECTORS = {"AUT": ["IND"], "IND": ["AUT", "BLD", "IND"], "CHM": ["AUT", "BLD", "IND", "FNB"],
                    "FNB": ["CRT"], "TRL": ["CRT", "FNB", "IND", "AUT"], "BSV": ["HCS", "SWT", "CRT", "IND"],
                    "SWT": ["BSV", "HCS", "CRT"], "BLD": ["CRT"], "HCS": [], "CRT": [], "MED": ["CRT"]}
FUND_INDUSTRY_LABELS = {  # funds use their own taxonomy -> needs normalisation
    "SWT": ["Software", "Technology", "IT Services"], "HCS": ["Healthcare", "Healthcare Providers"],
    "IND": ["Industrials", "Capital Goods"], "AUT": ["Automotive", "Auto Parts & Equipment"],
    "CRT": ["Retail", "Consumer Discretionary"], "BSV": ["Business Services", "Commercial Services"],
    "BLD": ["Building Products", "Construction Materials"], "FNB": ["Food & Beverage", "Consumer Staples"],
    "TRL": ["Transportation", "Logistics"], "CHM": ["Chemicals", "Materials"], "MED": ["Media", "Telecommunications"],
}
COUNTRIES = [("US", 0.58), ("GB", 0.12), ("DE", 0.08), ("FR", 0.06), ("NL", 0.05), ("CA", 0.11)]
CITIES = {
    "US": ["Detroit", "Cleveland", "Columbus", "Chicago", "Dallas", "Houston", "Atlanta", "Charlotte",
           "Nashville", "Denver", "Phoenix", "Minneapolis", "Pittsburgh", "Boston", "Indianapolis"],
    "GB": ["Birmingham", "Manchester", "Leeds", "Bristol", "London", "Glasgow"],
    "DE": ["Stuttgart", "Munich", "Hamburg", "Dusseldorf", "Frankfurt"],
    "FR": ["Lyon", "Lille", "Toulouse", "Paris", "Nantes"],
    "NL": ["Rotterdam", "Eindhoven", "Utrecht", "Amsterdam"],
    "CA": ["Toronto", "Montreal", "Calgary", "Vancouver", "Mississauga"],
}
LINE_ITEMS = [
    "revenue", "cogs", "gross_profit", "opex", "ebitda", "ebitda_addbacks", "adjusted_ebitda", "d_and_a", "ebit",
    "interest_cash", "interest_pik", "tax", "net_income", "cash", "receivables", "inventory", "payables", "ppe",
    "intangibles", "total_assets", "total_debt", "other_liabilities", "equity", "capex", "operating_cash_flow",
]
LABEL_STYLES = {
    "us_gaap": ["Net sales", "Cost of goods sold", "Gross profit", "SG&A expenses", "EBITDA", "EBITDA adjustments",
                "Adjusted EBITDA", "Depreciation & amortization", "Operating income", "Interest expense, cash",
                "Interest expense, PIK", "Income tax expense", "Net income", "Cash and cash equivalents",
                "Accounts receivable, net", "Inventories", "Accounts payable", "Property, plant & equipment, net",
                "Goodwill & intangibles", "Total assets", "Total debt", "Other liabilities", "Total equity",
                "Capital expenditures", "Cash flow from operations"],
    "ifrs_uk": ["Turnover", "Cost of sales", "Gross margin", "Administrative expenses", "EBITDA (reported)",
                "Non-recurring items", "Underlying EBITDA", "Depreciation and amortisation", "Operating profit",
                "Finance costs - cash", "Finance costs - capitalised (PIK)", "Taxation", "Profit for the period",
                "Cash at bank", "Trade debtors", "Stock", "Trade creditors", "Tangible fixed assets",
                "Intangible assets", "Total assets", "Borrowings", "Other creditors", "Shareholders' funds",
                "Purchase of fixed assets", "Net cash from operating activities"],
    "abbrev": ["Revenue", "COGS", "GP", "Opex", "EBITDA", "Addbacks", "Adj. EBITDA", "D&A", "EBIT", "Cash Interest",
               "PIK Interest", "Taxes", "Net Income", "Cash", "A/R", "Inventory", "A/P", "PP&E", "Intangibles",
               "Total Assets", "Total Debt", "Other Liabs", "Equity", "Capex", "CFO"],
}

BANK_KEY = "BANK"
BANK_NAME = "Halvane Bank N.A."
OTHER_BANKS = [("Severn Bank plc", "GB"), ("Rheinmark Bank AG", "DE"), ("Calloway National Bank", "US"),
               ("Banque Lorrand", "FR"), ("Noordvale Bank N.V.", "NL"), ("Tamsell Trust Company", "US"),
               ("Granford Bank", "US"), ("Pellridge Capital Lending", "US"), ("Maple Harbour Bank", "CA")]
TRADE_FINANCE = [("Meridale Trade Finance", "GB"), ("Copperline Receivables Partners", "US"),
                 ("Saltmarsh Supply Chain Finance", "US")]
FUNDS = [  # code, name, manager, financed by our bank?, mark optimism bias (pp at full distress), mark lag
    ("KDL3", "Kestrel Direct Lending Fund III", "Kestrel Credit Partners", True, 1.0, 0),
    ("KSL4", "Kestrel Senior Loan Fund IV", "Kestrel Credit Partners", True, 2.0, 0),
    ("BSC2", "Brightline Senior Credit Fund II", "Brightline Capital Management", True, 3.0, 1),
    ("HCSF", "Harrowgate Capital Solutions Fund", "Harrowgate Credit", False, 7.0, 1),
    ("SMML", "Selvane Middle Market Lending", "Selvane Asset Management", True, 0.0, 0),
    ("SOPP", "Selvane Opportunistic Credit", "Selvane Asset Management", False, -2.0, 0),
    ("OLP1", "Ostrander Lending Partners I", "Ostrander Direct Lending", True, 4.0, 1),
    ("MSSF", "Morvale Senior Secured Fund", "Morvale Credit Partners", True, 1.5, 0),
    ("MEVC", "Morvale Evergreen Credit", "Morvale Credit Partners", False, 5.0, 1),
]
SHOWCASE_SPONSOR = "Ashgrove Partners"


def _sector_stress(sector: str, t: int) -> float:
    if t < 0:
        return 0.0
    p = PERIODS[t]
    s = 0.0
    for start, end, intensity in SECTORS[sector]["stress"]:
        if start <= p <= end:
            s -= intensity
    return s


def _r4(x: float) -> float:
    return round(float(x), 4)


@dataclass
class Facility:
    fid: str
    gid: int
    borrower_ref: str
    ftype: str  # RCF, TLA, UNI, TLB, NOTES, SPV_TL, RPA
    seniority: str
    collateral: str
    holders: dict[str, float]  # lender key -> share
    commitment: float
    outstanding: float
    spread: float
    floating: bool
    fixed_rate: float
    visible_from: int
    on_balance_sheet: bool = True
    covenants: dict[str, float] | None = None
    cov_test_when_drawn: float | None = None
    maturity_year: int = 2029
    pik_share: float = 0.0
    history: dict[int, float] = field(default_factory=dict)
    commit_history: dict[int, float] = field(default_factory=dict)


@dataclass
class Group:
    gid: int
    root: str
    display: str
    legal_form: str
    sector: str
    country: str
    city: str
    sponsor: int | None
    t0: int
    structure: str
    rev0: float
    margin: float
    sigma: float
    mu: float
    lev0: float
    floating: float
    spread: float
    fixed_rate: float
    opex: float
    da: float
    capex: float
    dso: float
    dio: float
    dpo: float
    addback: float
    label_style: str
    unit: str
    hidden: bool = False
    hidden_start: int | None = None
    hidden_visible: bool = False
    benign_factoring: bool = False
    showcase: bool = False
    entities: list[dict] = field(default_factory=list)
    top_ref: str = ""
    opco_ref: str = ""
    spv_ref: str | None = None
    bank_direct: bool = False
    default_t: int | None = None
    lgd: float | None = None
    obligor_id: str = ""


class WorldBuilder:
    def __init__(self, seed: int, n_groups: int = 600):
        self.seed = seed
        self.rng = np.random.default_rng(seed)
        self.n_groups = n_groups
        self.names = NameFactory(np.random.default_rng([seed, 1]))
        self.names.used.update({"Varrow", "Ashgrove", "Halvane"})
        self.groups: list[Group] = []
        self.sponsors: list[dict] = []
        self.lenders: dict[str, dict] = {}
        self.facilities: list[Facility] = []
        self.trade_links: list[dict] = []  # supplier gid, customer gid, w
        self.events: list[dict] = []
        self.fin: dict[tuple[int, int], dict] = {}  # (gid, t) -> reported statement
        self.true_state: dict[tuple[int, int], dict] = {}
        self.offbs: dict[tuple[int, int], float] = {}
        self.marks: dict[tuple[str, int, int], float] = {}  # (fund code, gid, t) -> mark
        self.grades: dict[tuple[int, int], int] = {}
        self.reg_counter = 100000

    # ------------------------------------------------------------------ setup
    def _ref(self, country: str) -> str:
        self.reg_counter += int(self.rng.integers(3, 41))
        return f"SYN-{country}-{self.reg_counter}"

    def build_reference(self) -> None:
        self.lenders[BANK_KEY] = dict(key=BANK_KEY, name=BANK_NAME, country="US", kind="bank", ours=True)
        for i, (n, c) in enumerate(OTHER_BANKS):
            self.lenders[f"B{i}"] = dict(key=f"B{i}", name=n, country=c, kind="bank", ours=False)
        for i, (n, c) in enumerate(TRADE_FINANCE):
            self.lenders[f"T{i}"] = dict(key=f"T{i}", name=n, country=c, kind="trade_finance", ours=False)
        for code, name, manager, financed, bias, lag in FUNDS:
            self.lenders[f"F:{code}"] = dict(key=f"F:{code}", name=name, manager=manager, country="US", kind="fund",
                                            ours=False, financed=financed, bias=bias, lag=lag, code=code)
        self.sponsors.append(dict(idx=0, name=SHOWCASE_SPONSOR, country="US"))
        for i in range(1, 23):
            self.sponsors.append(dict(idx=i, name=self.names.sponsor(), country=str(self.rng.choice(["US", "US", "GB", "DE"]))))

    def _pick_country(self) -> str:
        codes, w = zip(*COUNTRIES, strict=True)
        return str(self.rng.choice(codes, p=np.array(w) / sum(w)))

    def build_groups(self) -> None:
        rng = self.rng
        sectors = list(SECTOR_WEIGHTS)
        sw = np.array([SECTOR_WEIGHTS[s] for s in sectors])
        sw = sw / sw.sum()
        for gid in range(self.n_groups):
            showcase = gid == 0
            sector = "AUT" if showcase else str(rng.choice(sectors, p=sw))
            country = "US" if showcase else self._pick_country()
            sponsored = True if showcase else rng.random() < 0.65
            sponsor = 0 if showcase else (int(rng.integers(0, len(self.sponsors))) if sponsored else None)
            if showcase:
                root, display, form = "Varrow", "Varrow Motion Systems", "Inc."
            else:
                display, form = self.names.company(sector, country)
                root = display.split()[0]
            sec = SECTORS[sector]
            t0 = -4 if (showcase or rng.random() < 0.7) else int(rng.integers(0, 27))
            if sponsored:
                structure = str(rng.choice(["PC", "MIXED", "BANK"], p=[0.6, 0.25, 0.15]))
            else:
                structure = str(rng.choice(["BANK", "MIXED", "PC", "OTHER"], p=[0.6, 0.1, 0.1, 0.2]))
            if showcase:
                structure = "PC"
            rev0 = float(np.exp(rng.normal(np.log(320 if sponsored else 450), 0.75)))
            rev0 = min(max(rev0, 60.0), 4500.0)
            if showcase:
                rev0 = 1800.0
            lev0 = float(np.clip(rng.normal(5.0 if sponsored else 3.0, 0.8), 1.5, 7.5))
            if showcase:
                lev0 = 5.6
            g = Group(
                gid=gid, root=root, display=display, legal_form=form, sector=sector, country=country,
                city=str(rng.choice(CITIES[country])), sponsor=sponsor, t0=t0, structure=structure, rev0=rev0,
                margin=float(np.clip(rng.normal(sec["margin"], 0.03), 0.05, 0.45)),
                sigma=float(rng.uniform(0.22, 0.42)), mu=float(rng.normal(0.2 if not sponsored else -0.05, 0.6)),
                lev0=lev0, floating=float(rng.uniform(0.8, 1.0) if sponsored else rng.uniform(0.3, 0.7)),
                spread=float(rng.normal(0.055 if sponsored else 0.025, 0.008)),
                fixed_rate=float(rng.uniform(0.045, 0.075)), opex=sec["opex"] * float(rng.uniform(0.8, 1.2)),
                da=sec["da"] * float(rng.uniform(0.8, 1.2)), capex=sec["capex"] * float(rng.uniform(0.7, 1.3)),
                dso=sec["dso"] * float(rng.uniform(0.85, 1.15)), dio=sec["dio"] * float(rng.uniform(0.8, 1.2)),
                dpo=sec["dpo"] * float(rng.uniform(0.85, 1.15)),
                addback=float(rng.uniform(0.03, 0.12) if sponsored else rng.uniform(0.0, 0.05)),
                label_style=str(rng.choice(list(LABEL_STYLES), p=[0.5, 0.25, 0.25])) if country not in ("GB",) else "ifrs_uk",
                unit="USD k" if rng.random() < 0.15 else "USD m",
                showcase=showcase,
            )
            if showcase:
                g.margin, g.mu, g.sigma, g.addback, g.label_style, g.unit = 0.118, 0.35, 0.22, 0.08, "us_gaap", "USD m"
            self.groups.append(g)

        # hidden-leverage cohort (excluding showcase, which is configured separately)
        candidates = [g for g in self.groups if g.sponsor is not None and g.sector in ("AUT", "IND", "CRT", "TRL", "BSV", "FNB")
                      and not g.showcase and g.t0 <= 20 and g.mu > 0.0]
        chosen = rng.choice(len(candidates), size=min(16, len(candidates)), replace=False)
        for j, ci in enumerate(chosen):
            g = candidates[int(ci)]
            g.hidden = True
            g.hidden_start = int(rng.integers(max(2, g.t0 + 2), 27))
            g.hidden_visible = j % 3 != 0  # roughly two thirds leave a trace in data the bank can see
        showcase = self.groups[0]
        showcase.hidden, showcase.hidden_start, showcase.hidden_visible = True, PERIODS.index("2024Q4"), True
        for g in self.groups:
            if not g.hidden and rng.random() < 0.05:
                g.benign_factoring = True

    def build_entities(self) -> None:
        rng = self.rng
        for g in self.groups:
            ents: list[dict] = []
            incorporated = int(rng.integers(1962, 2016))
            has_holdco = g.showcase or (g.sponsor is not None and rng.random() < 0.35)
            if has_holdco:
                top = dict(ref=self._ref(g.country), name=f"{g.root} Holdings", legal_form=g.legal_form if g.country != "GB" else "Ltd",
                           country=g.country, city=g.city, parent_ref="", ownership_pct="", entity_type="holding",
                           incorporated=max(incorporated, 2005))
                ents.append(top)
                opco = dict(ref=self._ref(g.country), name=g.display, legal_form=g.legal_form, country=g.country, city=g.city,
                            parent_ref=top["ref"], ownership_pct=100.0, entity_type="operating", incorporated=incorporated)
                ents.append(opco)
            else:
                opco = dict(ref=self._ref(g.country), name=g.display, legal_form=g.legal_form, country=g.country, city=g.city,
                            parent_ref="", ownership_pct="", entity_type="operating", incorporated=incorporated)
                ents.append(opco)
                top = opco
            n_subs = 0 if g.showcase else int(rng.choice([0, 1, 2], p=[0.5, 0.35, 0.15]))
            sub_specs = []
            if g.showcase:
                sub_specs = [("Varrow Brake Technologies", "LLC", "US", "Detroit"), ("Varrow Filtration", "GmbH", "DE", "Stuttgart")]
            else:
                from .names import LEGAL_FORMS, SECTOR_WORDS
                for _ in range(n_subs):
                    c = g.country if rng.random() < 0.6 else self._pick_country()
                    w = str(rng.choice(SECTOR_WORDS[g.sector]))
                    if f"{g.root} {w}" == g.display:
                        w = "International"
                    sub_specs.append((f"{g.root} {w}", str(rng.choice(LEGAL_FORMS[c])), c, str(rng.choice(CITIES[c]))))
            for name, form, c, city in sub_specs:
                pct = 100.0 if rng.random() < 0.75 else float(rng.choice([51.0, 60.0, 75.0, 80.0]))
                ents.append(dict(ref=self._ref(c), name=name, legal_form=form, country=c, city=city, parent_ref=opco["ref"],
                                 ownership_pct=pct, entity_type="operating", incorporated=int(rng.integers(1990, 2020))))
            if g.hidden or g.benign_factoring:
                spv = dict(ref=self._ref("US"), name=f"{g.root} Receivables Funding", legal_form="LLC", country="US",
                           city=g.city if g.country == "US" else "Wilmington", parent_ref=opco["ref"], ownership_pct=100.0,
                           entity_type="spv", incorporated=2017 if g.hidden_start is None else 2017 + max(0, (g.hidden_start or 0)) // 4)
                ents.append(spv)
                g.spv_ref = spv["ref"]
            g.entities, g.top_ref, g.opco_ref = ents, top["ref"], opco["ref"]
            g.obligor_id = f"OBL-{40000 + g.gid * 7 + int(rng.integers(0, 7))}"

    def build_trade_links(self) -> None:
        rng = self.rng
        by_sector: dict[str, list[Group]] = {}
        for g in self.groups:
            by_sector.setdefault(g.sector, []).append(g)
        seen = set()
        for g in self.groups:
            if g.showcase:
                continue
            targets = CUSTOMER_SECTORS[g.sector]
            if not targets:
                continue
            k = int(rng.choice([0, 1, 1, 2, 3]))
            for _ in range(k):
                pool = by_sector[str(rng.choice(targets))]
                c = pool[int(rng.integers(0, len(pool)))]
                if c.gid == g.gid or (g.gid, c.gid) in seen or c.showcase:
                    continue
                seen.add((g.gid, c.gid))
                w = float(np.clip(rng.beta(2, 5) * 0.9, 0.05, 0.7))
                self.trade_links.append(dict(supplier=g.gid, customer=c.gid, w=w))

    def configure_showcase_network(self) -> None:
        """Make the showcase group a key customer of several bank-financed suppliers."""
        showcase = self.groups[0]
        wanted = [("CHM", 0.55), ("IND", 0.38), ("TRL", 0.31), ("IND", 0.24), ("CHM", 0.18)]
        used: set[int] = set()
        for sector, w in wanted:
            pool = [g for g in self.groups if g.sector == sector and g.t0 == -4 and not g.hidden and g.gid not in used
                    and g.structure in ("BANK", "PC")]
            g = pool[int(self.rng.integers(0, len(pool)))]
            used.add(g.gid)
            g.structure = "BANK"
            g.mu = max(g.mu, 0.1)
            self.trade_links.append(dict(supplier=g.gid, customer=showcase.gid, w=w))
        self.showcase_suppliers = sorted(used)

    # ------------------------------------------------------------- facilities
    def _covenants(self, lev_adj0: float, icr0: float) -> dict[str, float]:
        max_lev = math.ceil((lev_adj0 + 1.5) * 4) / 4
        return dict(max_net_leverage=max_lev, floor=math.ceil((lev_adj0 + 0.75) * 4) / 4,
                    min_interest_cover=max(1.5, math.floor(icr0 * 0.6 * 4) / 4))

    def build_facilities(self) -> None:
        rng = self.rng
        fund_codes = [f"F:{f[0]}" for f in FUNDS]
        financed_funds = [f"F:{f[0]}" for f in FUNDS if f[3]]
        banks = [k for k, v in self.lenders.items() if v["kind"] == "bank" and k != BANK_KEY]
        counter = 0

        def fid() -> str:
            nonlocal counter
            counter += 1
            return f"FAC-{700000 + counter * 13}"

        for g in self.groups:
            ebitda0 = g.rev0 * g.margin
            d0 = g.lev0 * ebitda0
            base0 = BASE_RATE[max(g.t0, 0)] / 100
            interest0 = d0 * (g.floating * (base0 + g.spread) + (1 - g.floating) * g.fixed_rate)
            icr0 = ebitda0 * (1 + g.addback) / max(interest0, 1e-6)
            cov = self._covenants(d0 / (ebitda0 * (1 + g.addback)), icr0)
            vis = max(g.t0, 0)
            mat = 2018 + (max(g.t0, 0) // 4) + int(rng.integers(5, 8))
            if g.structure == "PC":
                n = int(rng.choice([1, 2, 3, 4], p=[0.3, 0.35, 0.25, 0.1]))
                if g.showcase:
                    holders_list = ["F:KDL3", "F:BSC2", "F:HCSF"]
                else:
                    holders_list = list(rng.choice(fund_codes, size=n, replace=False))
                shares = rng.dirichlet(np.ones(len(holders_list)) * 3)
                self.facilities.append(Facility(fid(), g.gid, g.opco_ref, "UNI", "1L", "All assets", dict(zip(holders_list, shares.tolist(), strict=True)),
                                                0.9 * d0, 0.9 * d0, g.spread + 0.005, True, 0.0, vis, covenants=cov, maturity_year=mat))
                rcf_lender = BANK_KEY if (g.showcase or rng.random() < 0.3) else str(rng.choice(banks))
                commit = 0.16 * d0
                self.facilities.append(Facility(fid(), g.gid, g.opco_ref, "RCF", "1L", "All assets (super senior)", {rcf_lender: 1.0},
                                                commit, 0.25 * commit, g.spread - 0.015, True, 0.0, vis, covenants=None,
                                                cov_test_when_drawn=0.35, maturity_year=mat - 1))
                if g.showcase:
                    self.facilities[-1].commitment = 150.0
                    self.facilities[-1].outstanding = 40.0
                    self.facilities.append(Facility(fid(), g.gid, g.opco_ref, "TLA", "1L", "All assets", {BANK_KEY: 1.0},
                                                    120.0, 120.0, g.spread - 0.01, True, 0.0, vis, covenants=cov, maturity_year=mat))
            elif g.structure in ("BANK", "OTHER"):
                ours = g.structure == "BANK" and (rng.random() < 0.65 or g.gid in getattr(self, "showcase_suppliers", []))
                share = float(rng.uniform(0.35, 1.0)) if ours else 0.0
                share = min(share, 420.0 / max(1.1 * d0, 1.0))  # single-name hold limit ≈ USD 420m
                n_other = 0 if share >= 0.999 else int(rng.integers(1, 4))
                others = list(rng.choice(banks, size=n_other, replace=False)) if n_other else []
                holders = {BANK_KEY: share} if ours else {}
                if others:
                    rest = rng.dirichlet(np.ones(len(others)) * 2) * (1 - share)
                    holders.update(dict(zip(others, rest.tolist(), strict=True)))
                if not holders:
                    holders = {str(rng.choice(banks)): 1.0}
                notes = 0.25 * d0 if rng.random() < 0.4 else 0.0
                tla = 0.8 * d0 - notes * 0.5
                self.facilities.append(Facility(fid(), g.gid, g.opco_ref, "TLA", "1L", "All assets", dict(holders), tla, tla,
                                                g.spread, True, 0.0, vis, covenants=cov, maturity_year=mat))
                commit = 0.3 * d0
                self.facilities.append(Facility(fid(), g.gid, g.opco_ref, "RCF", "1L", "All assets", dict(holders), commit, 0.2 * commit,
                                                g.spread - 0.0025, True, 0.0, vis, covenants=cov, maturity_year=mat))
                if notes:
                    self.facilities.append(Facility(fid(), g.gid, g.top_ref, "NOTES", "UNS", "Unsecured", {"PUBLIC": 1.0}, notes, notes,
                                                    0.0, False, g.fixed_rate, vis, maturity_year=mat + 2))
            else:  # MIXED: covenant-lite TLB held by funds and others, bank or other bank RCF
                n = int(rng.choice([1, 2, 3]))
                holders_list = list(rng.choice(fund_codes, size=n, replace=False))
                fund_share = float(rng.uniform(0.3, 0.7))
                shares = rng.dirichlet(np.ones(n) * 2) * fund_share
                holders = dict(zip(holders_list, shares.tolist(), strict=True))
                holders["OTHER_INSTITUTIONAL"] = 1 - fund_share
                self.facilities.append(Facility(fid(), g.gid, g.opco_ref, "TLB", "1L", "All assets", holders, 0.85 * d0, 0.85 * d0,
                                                g.spread + 0.0025, True, 0.0, vis, covenants=None, maturity_year=mat + 1))
                rcf_lender = BANK_KEY if rng.random() < 0.45 else str(rng.choice(banks))
                commit = 0.15 * d0
                self.facilities.append(Facility(fid(), g.gid, g.opco_ref, "RCF", "1L", "All assets (super senior)", {rcf_lender: 1.0},
                                                commit, 0.2 * commit, g.spread - 0.015, True, 0.0, vis,
                                                covenants=dict(max_net_leverage=math.ceil((d0 / ebitda0 + 2.0) * 4) / 4,
                                                               floor=math.ceil((d0 / ebitda0 + 2.0) * 4) / 4,
                                                               min_interest_cover=0.0), cov_test_when_drawn=0.35, maturity_year=mat - 1))
            g.bank_direct = any(BANK_KEY in f.holders and f.holders[BANK_KEY] > 0 for f in self.facilities if f.gid == g.gid)

        # hidden and benign off-balance-sheet structures
        for g in self.groups:
            if not (g.hidden or g.benign_factoring):
                continue
            start = g.hidden_start if g.hidden else max(g.t0, 0) + int(rng.integers(0, 8))
            factor = "T0" if g.showcase else f"T{int(rng.integers(0, len(TRADE_FINANCE)))}"
            self.facilities.append(Facility(fid(), g.gid, g.opco_ref, "RPA", "1L", "Receivables and proceeds", {factor: 1.0},
                                            0.0, 0.0, g.spread - 0.01, True, 0.0, start, on_balance_sheet=g.benign_factoring))
            if g.hidden:
                if g.showcase:
                    lender = "F:BSC2"
                elif g.hidden_visible:
                    lender = str(rng.choice(financed_funds))
                else:
                    lender = str(rng.choice([f for f in fund_codes if f not in financed_funds]))
                self.facilities.append(Facility(fid(), g.gid, g.spv_ref or g.opco_ref, "SPV_TL", "1L", "Receivables (SPV)", {lender: 1.0},
                                                0.0, 0.0, g.spread + 0.01, True, 0.0, start, on_balance_sheet=False))

    # -------------------------------------------------------------- simulate
    def simulate(self) -> None:
        rng = self.rng
        groups = self.groups
        n = len(groups)
        facs_by_group: dict[int, list[Facility]] = {}
        for f in self.facilities:
            facs_by_group.setdefault(f.gid, []).append(f)
        suppliers_of: dict[int, list[tuple[int, float]]] = {}
        for link in self.trade_links:
            suppliers_of.setdefault(link["customer"], []).append((link["supplier"], link["w"]))
        z = np.array([g.mu + rng.normal(0, 0.4) for g in groups])
        rev_q = np.array([g.rev0 / 4 for g in groups])
        rev_loss = np.ones(n)
        cash = np.array([0.06 * g.rev0 for g in groups])
        ppe = np.array([0.35 * g.rev0 for g in groups])
        intang = np.array([g.lev0 * g.rev0 * g.margin * 0.9 for g in groups])
        other_assets = np.array([0.05 * g.rev0 for g in groups])
        other_liab = np.array([0.08 * g.rev0 for g in groups])
        prev_nwc = np.full(n, np.nan)
        prev_fake_ar = np.zeros(n)
        prev_debt = np.full(n, np.nan)
        prev_cash = np.full(n, np.nan)
        pending_shock: dict[tuple[int, int], float] = {}
        alive = np.ones(n, dtype=bool)
        offbs = np.zeros(n)
        pik_until = np.full(n, -99)
        sponsor_defaults: dict[int, list[int]] = {}
        breach_streak = np.zeros(n, dtype=int)
        cov_resets = np.zeros(n)
        hist: dict[int, list[dict]] = {g.gid: [] for g in groups}

        for t in range(-4, T):
            m = macro_factor(t)
            base = BASE_RATE[max(t, 0)] / 100
            for i, g in enumerate(groups):
                if not alive[i] or t < g.t0:
                    continue
                sec = SECTORS[g.sector]
                shock = pending_shock.pop((i, t), 0.0)
                eps = rng.normal(0, g.sigma)
                drift = 0.0
                if g.hidden and g.hidden_start is not None and t >= g.hidden_start:
                    drift = -0.07
                if g.showcase and t >= PERIODS.index("2025Q1"):
                    drift = -0.12 if t < PERIODS.index("2025Q4") else -0.26
                z[i] = 0.88 * z[i] + 0.12 * g.mu + 0.35 * (sec["beta"] * m * 0.4 + _sector_stress(g.sector, t)) + eps + shock + drift
                # revenue & margin (true economics)
                growth = sec["growth"] / 4 + 0.012 * z[i] + 0.006 * sec["beta"] * m + rng.normal(0, 0.015)
                rev_q[i] = max(rev_q[i] * (1 + growth), 1.0)
                rev_true = rev_q[i] * rev_loss[i]
                margin = float(np.clip(g.margin + 0.022 * z[i] + rng.normal(0, 0.006), -0.08, 0.6))
                ebitda_true = rev_true * margin

                hidden_on = g.hidden and g.hidden_start is not None and t >= g.hidden_start
                k = (t - g.hidden_start) if hidden_on else 0
                infl = 1 + min(0.10, 0.008 * k) if hidden_on else 1.0
                revenue = rev_true * infl
                ebitda = ebitda_true + (infl - 1) * rev_true * 0.9
                stress_addback = max(0.0, -z[i]) * 0.04 if g.sponsor is not None else 0.0
                addback_ratio = g.addback + stress_addback + (min(0.38, 0.025 * k) if hidden_on else 0.0)
                addbacks = addback_ratio * max(ebitda, 0.02 * revenue)
                adj_ebitda = ebitda + addbacks
                d_and_a = g.da * revenue
                ebit = ebitda - d_and_a

                # interest & PIK
                facs = facs_by_group.get(i, [])
                interest_total = 0.0
                for f in facs:
                    if not f.on_balance_sheet:
                        continue  # off-balance-sheet funding costs do not appear in reported interest
                    rate = (base + f.spread) if f.floating else f.fixed_rate
                    interest_total += f.outstanding * rate / 4
                ltm = hist[i][-3:]
                ltm_adj = adj_ebitda + sum(h["adjusted_ebitda"] for h in ltm)
                ltm_int = interest_total + sum(h["interest_cash"] + h["interest_pik"] for h in ltm)
                icr_ltm = ltm_adj / ltm_int if ltm_int > 0 and len(ltm) == 3 else 9.9
                pik = 0.0
                if g.structure in ("PC", "MIXED") and icr_ltm < 1.45 and t > pik_until[i] and rng.random() < 0.5:
                    pik_until[i] = t + 4
                    if t >= 0:
                        self.events.append(dict(t=t, gid=g.gid, type="pik_toggle", detail="Borrower elected PIK on unitranche/TLB interest"))
                if t <= pik_until[i]:
                    for f in facs:
                        if f.ftype in ("UNI", "TLB"):
                            p = f.outstanding * (base + f.spread) / 4 * 0.5
                            pik += p
                            f.outstanding += p
                interest_cash = interest_total - pik
                tax = max(0.0, 0.25 * (ebit - interest_total))
                net_income = ebit - interest_total - tax
                capex = g.capex * revenue
                fake_dso = min(45.0, 3.2 * k) if hidden_on else 0.0
                dso = g.dso + fake_dso + max(0.0, -z[i]) * 2.5 + rng.normal(0, 1.5)
                cogs = revenue - ebitda - g.opex * revenue
                cogs = max(cogs, 0.2 * revenue)
                opex = revenue - cogs - ebitda
                receivables = max(dso, 1) / 91 * revenue
                inventory = g.dio / 91 * cogs
                payables = g.dpo / 91 * cogs
                nwc = receivables + inventory - payables
                d_nwc = 0.0 if np.isnan(prev_nwc[i]) else nwc - prev_nwc[i]
                prev_nwc[i] = nwc
                ocf_reported = ebitda - interest_cash - tax - d_nwc
                # true cash generation excludes fictitious EBITDA and fictitious receivables
                fake_ar = fake_dso / 91 * revenue
                d_fake_ar = fake_ar - prev_fake_ar[i]
                prev_fake_ar[i] = fake_ar
                true_ocf = ebitda_true - interest_cash - tax - (d_nwc - d_fake_ar)
                fcf = true_ocf - capex
                # amortisation
                amort = 0.0
                for f in facs:
                    if f.ftype == "TLA":
                        a = min(f.outstanding, f.commitment * 0.0125)
                        f.outstanding -= a
                        amort += a
                    elif f.ftype in ("UNI", "TLB"):
                        a = min(f.outstanding, f.commitment * 0.0025)
                        f.outstanding -= a
                        amort += a
                cash[i] += fcf - amort
                # off-balance-sheet funding for hidden groups masks the cash hole
                if hidden_on:
                    need = max(0.0, 0.03 * g.rev0 - cash[i]) + 0.03 * g.rev0
                    reported_debt_now = sum(f.outstanding for f in facs if f.on_balance_sheet)
                    cap = (1.0 if not g.showcase else 0.7) * max(reported_debt_now, 1.0)
                    add = min(need, max(0.0, cap - offbs[i]))
                    offbs[i] += add
                    # proceeds fund the cash hole; the excess is spent ("growth investment"), so cash does not pile up
                    gap = max(0.0, 0.03 * g.rev0 - cash[i])
                    cash[i] += min(add, gap) + 0.2 * max(0.0, add - gap)
                    capex += 0.8 * max(0.0, add - gap)
                    for f in facs:
                        if f.ftype == "SPV_TL":
                            f.outstanding = offbs[i] * 0.6
                            f.commitment = max(f.commitment, f.outstanding * 1.15)
                        elif f.ftype == "RPA":
                            f.outstanding = offbs[i] * 0.4
                            f.commitment = max(f.commitment, f.outstanding * 1.25)
                elif g.benign_factoring:
                    for f in facs:
                        if f.ftype == "RPA" and t >= f.visible_from:
                            f.outstanding = 0.05 * receivables * 4 / 4
                            f.commitment = max(f.commitment, f.outstanding * 1.4)
                # revolver management
                min_cash = 0.025 * rev_q[i] * 4
                for f in facs:
                    if f.ftype != "RCF":
                        continue
                    if cash[i] < min_cash:
                        draw = min(f.commitment - f.outstanding, min_cash - cash[i] + 0.01 * rev_q[i] * 4)
                        if draw > 0:
                            f.outstanding += draw
                            cash[i] += draw
                            if f.outstanding > 0.95 * f.commitment and t >= 0 and rng.random() < 0.6:
                                self.events.append(dict(t=t, gid=g.gid, type="revolver_full_draw", detail="Revolving facility drawn above 95% of commitment"))
                    elif cash[i] > 2.5 * min_cash and f.outstanding > 0:
                        rep = min(f.outstanding, cash[i] - 2.0 * min_cash)
                        f.outstanding -= rep
                        cash[i] -= rep
                total_debt = sum(f.outstanding for f in facs if f.on_balance_sheet)
                # sponsor support
                defaulted = False
                reason = ""
                if cash[i] < 0 and g.sponsor is not None:
                    recent = [x for x in sponsor_defaults.get(g.sponsor, []) if t - 8 <= x < t]
                    if rng.random() < 0.45 / (1 + len(recent)):
                        inj = -cash[i] + 0.04 * rev_q[i] * 4
                        cash[i] += inj
                        if t >= 0:
                            self.events.append(dict(t=t, gid=g.gid, type="equity_injection", detail=f"Sponsor equity contribution of {inj:.1f}m"))
                # covenant tests on adjusted EBITDA (credit-agreement basis)
                net_debt = total_debt - max(cash[i], 0)
                lev_ltm = net_debt / ltm_adj if ltm_adj > 0 and len(ltm) == 3 else 99.0
                for f in facs:
                    if not f.covenants or t < f.visible_from or len(ltm) < 3:
                        continue
                    if f.cov_test_when_drawn is not None and f.outstanding < f.cov_test_when_drawn * max(f.commitment, 1e-9):
                        continue
                    years = max(0, (t - f.visible_from) // 4)
                    max_lev = max(f.covenants["max_net_leverage"] - 0.25 * years, f.covenants["floor"]) + cov_resets[i]
                    min_icr = f.covenants["min_interest_cover"]
                    breach = lev_ltm > max_lev or (min_icr > 0 and icr_ltm < min_icr)
                    if breach:
                        breach_streak[i] += 1
                        if t >= 0:
                            self.events.append(dict(t=t, gid=g.gid, type="covenant_breach", detail=f"Net leverage {lev_ltm:.2f}x vs max {max_lev:.2f}x; cover {icr_ltm:.2f}x vs min {min_icr:.2f}x"))
                        u = rng.random()
                        if u < 0.7:
                            cov_resets[i] += 1.0
                            f.spread += 0.01
                            breach_streak[i] = 0
                            if t >= 0:
                                self.events.append(dict(t=t, gid=g.gid, type="covenant_waiver", detail="Waiver and amendment: leverage covenant reset +1.00x, margin +100bp"))
                        elif u < 0.82 and z[i] < -1.0:
                            defaulted, reason = True, "Covenant default and acceleration"
                    else:
                        breach_streak[i] = 0
                    break  # one test per quarter (shared covenant package)
                # default triggers on true state
                if not defaulted:
                    if cash[i] < 0:
                        defaulted, reason = True, "Payment default (liquidity exhausted)"
                    elif icr_ltm < 1.0 and z[i] < -1.2 and rng.random() < 0.25:
                        defaulted, reason = True, "Payment default (interest not covered)"
                    elif z[i] < -2.8 and rng.random() < 0.45:
                        defaulted, reason = True, "Bankruptcy filing"
                    elif rng.random() < 0.0012:
                        defaulted, reason = True, "Unexpected default (event risk)"
                    elif hidden_on and offbs[i] > 0.35 * max(total_debt, 1) and rng.random() < 0.11:
                        defaulted, reason = True, "Bankruptcy filing following discovery of off-balance-sheet financing"
                if g.showcase and t <= T - 1:
                    defaulted = False  # scripted: showcase obligor is still performing at the as-of date
                if defaulted and t < 0:
                    defaulted = False
                    cash[i] = 0.03 * rev_q[i] * 4
                rec = dict(revenue=revenue, cogs=cogs, gross_profit=revenue - cogs, opex=opex, ebitda=ebitda,
                           ebitda_addbacks=addbacks, adjusted_ebitda=adj_ebitda, d_and_a=d_and_a, ebit=ebit,
                           interest_cash=interest_cash, interest_pik=pik, tax=tax, net_income=net_income,
                           cash=max(cash[i], 0.0), receivables=receivables, inventory=inventory, payables=payables,
                           ppe=ppe[i], intangibles=intang[i], capex=capex, operating_cash_flow=ocf_reported,
                           total_debt=total_debt, other_liabilities=other_liab[i])
                ppe[i] = max(0.05 * g.rev0, ppe[i] + capex - 0.8 * d_and_a)
                rec["total_assets"] = rec["cash"] + receivables + inventory + rec["ppe"] + rec["intangibles"] + other_assets[i]
                rec["equity"] = rec["total_assets"] - payables - total_debt - other_liab[i]
                hist[i].append(rec)
                if t >= 0:
                    self.fin[(g.gid, t)] = {k2: float(v) for k2, v in rec.items()}
                    self.true_state[(g.gid, t)] = dict(z=float(z[i]), ebitda_true=float(ebitda_true), offbs=float(offbs[i]),
                                                       icr_ltm=float(icr_ltm), lev_ltm=float(lev_ltm))
                    self.offbs[(g.gid, t)] = float(offbs[i])
                    for f in facs:
                        f.history[t] = float(f.outstanding)
                        f.commit_history[t] = float(f.commitment)
                prev_debt[i], prev_cash[i] = total_debt, cash[i]
                # distress contagion to suppliers (payment delays)
                if z[i] < -1.8:
                    for s_gid, w in suppliers_of.get(i, []):
                        pending_shock[(s_gid, t + 1)] = pending_shock.get((s_gid, t + 1), 0.0) - 0.15 * w
                if defaulted:
                    alive[i] = False
                    g.default_t = t
                    base_lgd = {"PC": 0.38, "MIXED": 0.45, "BANK": 0.32, "OTHER": 0.35}[g.structure]
                    g.lgd = float(np.clip(rng.normal(0.82 if g.hidden else base_lgd, 0.1), 0.05, 0.98))
                    self.events.append(dict(t=t, gid=g.gid, type="default", detail=reason))
                    if g.sponsor is not None:
                        sponsor_defaults.setdefault(g.sponsor, []).append(t)
                    for s_gid, w in suppliers_of.get(i, []):
                        pending_shock[(s_gid, t + 1)] = pending_shock.get((s_gid, t + 1), 0.0) - 1.5 * w
                        rev_loss[s_gid] *= (1 - 0.45 * w)
                    for f in facs:
                        f.history[t] = float(f.outstanding)
            # management changes / late reporting (noise + mild signal)
            if t >= 0:
                for i, g in enumerate(groups):
                    if not alive[i] or t < max(g.t0, 0):
                        continue
                    p_late = 0.004 + (0.08 if (g.hidden and g.hidden_start is not None and t >= g.hidden_start + 3) else 0.0) + max(0.0, -z[i] - 1.5) * 0.02
                    if rng.random() < p_late:
                        self.events.append(dict(t=t, gid=g.gid, type="late_reporting", detail="Compliance certificate delivered after deadline"))
                    if rng.random() < 0.006 + max(0.0, -z[i] - 1.0) * 0.015:
                        role = str(rng.choice(["CFO", "CEO", "COO"]))
                        self.events.append(dict(t=t, gid=g.gid, type="management_change", detail=f"{role} departure announced"))
        self.hist = hist

    def compute_marks_and_grades(self) -> None:
        rng = self.rng
        funds = {v["key"]: v for v in self.lenders.values() if v["kind"] == "fund"}
        for f in self.facilities:
            if f.ftype not in ("UNI", "TLB", "SPV_TL"):
                continue
            g = self.groups[f.gid]
            for holder in f.holders:
                if holder not in funds:
                    continue
                fd = funds[holder]
                for t in f.history:
                    if t < f.visible_from:
                        continue
                    tt = max(f.visible_from, t - fd["lag"])
                    st = self.true_state.get((g.gid, tt))
                    if st is None:
                        continue
                    zz = st["z"]
                    true_mark = 100 - 45 / (1 + math.exp(2.2 * (zz + 1.6)))
                    distress = (100 - true_mark) / 45
                    mark = true_mark + fd["bias"] * distress + rng.normal(0, 0.6)
                    if g.default_t is not None and t >= g.default_t:
                        mark = (1 - (g.lgd or 0.5)) * 100 + rng.normal(0, 3)
                    self.marks[(fd["code"], g.gid, t)] = float(np.clip(mark, 5, 101))
        # bank internal grade: annual review, lagging, coarse
        breaches = {(e["gid"], e["t"]) for e in self.events if e["type"] == "covenant_breach"}
        for g in self.groups:
            if not g.bank_direct:
                continue
            grade = None
            for t in range(max(g.t0, 0), T):
                st = self.true_state.get((g.gid, t))
                if st is None:
                    break
                if grade is None or (t - max(g.t0, 0)) % 4 == 0:
                    lev, icr = st["lev_ltm"], st["icr_ltm"]
                    score = 3 + min(4, max(0, (lev - 2.5) / 1.0)) + (1.5 if icr < 2 else 0) + (1.5 if icr < 1.3 else 0)
                    grade = int(np.clip(round(score + rng.normal(0, 0.5)), 1, 10))
                if (g.gid, t) in breaches:
                    grade = min(10, (grade or 5) + 1)
                if g.default_t is not None and t >= g.default_t:
                    grade = 10
                self.grades[(g.gid, t)] = grade

    def build(self) -> World:
        self.build_reference()
        self.build_groups()
        self.build_entities()
        self.build_trade_links()
        self.configure_showcase_network()
        self.build_facilities()
        self.simulate()
        self.compute_marks_and_grades()
        return World(self)


class World:
    """Container with writers for raw sources and ground truth."""

    def __init__(self, b: WorldBuilder):
        self.b = b
        self.seed = b.seed

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fieldnames)
            w.writeheader()
            for r in rows:
                w.writerow(r)

    def write(self, raw_dir: Path, truth_dir: Path) -> dict:
        b = self.b
        rng = np.random.default_rng([b.seed, 99])
        raw_dir.mkdir(parents=True, exist_ok=True)
        truth_dir.mkdir(parents=True, exist_ok=True)
        truth_names: list[dict] = []
        groups = b.groups
        ent_by_ref = {e["ref"]: (g, e) for g in groups for e in g.entities}

        # 0. recorded time (separate random streams, so the rest of the world is unchanged).
        # Borrower packages arrive 20-52 days after quarter end; when the loan system logs a late-reporting
        # event in quarter t, the package for t-1 arrives 95-125 days after its quarter end. Packages arrive in
        # order. Fund look-through reports arrive 30-45 days after quarter end. Anything received after the
        # knowledge date is not in the extract.
        lag_rng = np.random.default_rng([b.seed, 4417])
        late_pkg = {(e["gid"], e["t"] - 1) for e in b.events if e["type"] == "late_reporting"}
        pkg_received: dict[tuple[int, int], str] = {}
        for g in groups:
            if not g.bank_direct:
                continue
            last = ""
            for t in range(max(0, g.t0), T):
                lag = int(lag_rng.integers(95, 126)) if (g.gid, t) in late_pkg else int(lag_rng.integers(20, 53))
                if g.showcase:
                    lag = min(lag, 38)
                d = add_days(period_end(PERIODS[t]), lag)
                if last and d <= last:
                    d = add_days(last, 1)
                last = d
                pkg_received[(g.gid, t)] = d
        rep_rng = np.random.default_rng([b.seed, 4418])
        report_date = {(code, t): add_days(period_end(PERIODS[t]), int(rep_rng.integers(30, 46)))
                       for code in sorted(c for c, *_ in FUNDS) for t in range(T)}

        def received(gid: int, t: int) -> str | None:
            d = pkg_received.get((gid, t))
            return d if d is not None and d <= KNOWLEDGE_DATE else None

        # 1. corporate registry (master legal-entity data; clean names, registration numbers)
        reg_rows = []
        for g in groups:
            for e in g.entities:
                reg_rows.append(dict(registration_no=e["ref"], legal_name=f"{e['name']} {e['legal_form']}", legal_form=e["legal_form"],
                                     country=e["country"], city=e["city"], incorporated=e["incorporated"],
                                     parent_registration_no=e["parent_ref"], ownership_pct=e["ownership_pct"],
                                     entity_type=e["entity_type"], status="dissolved" if (g.default_t is not None and g.default_t < 30 and e["entity_type"] == "spv") else "active"))
        from .instruments import InstrumentSources
        more = InstrumentSources(self, raw_dir, truth_dir, truth_names)
        for x in more.registry_extras():
            reg_rows.append(dict(registration_no=x["ref"], legal_name=f"{x['name']} {x['legal_form']}", legal_form=x["legal_form"], country=x["country"],
                                 city=x["city"], incorporated=x["incorporated"], parent_registration_no="", ownership_pct="",
                                 entity_type=x["entity_type"], status=x["status"]))
        self._write_csv(raw_dir / "registry" / "corporate_registry.csv", reg_rows, list(reg_rows[0].keys()))

        # 2. reference lists
        self._write_csv(raw_dir / "reference" / "sponsors.csv", [dict(sponsor_name=s["name"], country=s["country"]) for s in b.sponsors], ["sponsor_name", "country"])
        lender_rows = [dict(lender_code=v["key"].replace("F:", "FUND-"), lender_name=v["name"], kind=v["kind"], country=v["country"],
                            manager=v.get("manager", ""), financed_by_us="Y" if v.get("financed") else ("" if v["kind"] != "fund" else "N"))
                       for v in b.lenders.values()]
        self._write_csv(raw_dir / "reference" / "lenders.csv", lender_rows, list(lender_rows[0].keys()))

        # 3. macro (synthetic)
        self._write_csv(raw_dir / "macro" / "macro_quarterly.csv",
                        [dict(period=p, period_end=period_end(p), base_rate_pct=BASE_RATE[i], gdp_yoy_pct=GDP_YOY[i], hy_spread_bp=HY_SPREAD_BP[i])
                         for i, p in enumerate(PERIODS)], ["period", "period_end", "base_rate_pct", "gdp_yoy_pct", "hy_spread_bp"])

        # 4. loan-system extract (our book): direct facilities + fund-finance facilities
        loan_rows = []
        name_cache: dict[tuple[str, str], str] = {}

        def booked_name(source: str, ref: str, intensity: float) -> str:
            key = (source, ref)
            if key not in name_cache:
                _, e = ent_by_ref[ref]
                name_cache[key] = variant(e["name"], e["legal_form"], rng, intensity)
                truth_names.append(dict(source=source, raw_name=name_cache[key], true_ref=ref))
            return name_cache[key]

        sponsor_variant: dict[tuple[str, int], str] = {}

        def sponsor_name(source: str, idx: int | None) -> str:
            if idx is None:
                return ""
            key = (source, idx)
            if key not in sponsor_variant:
                nm = b.sponsors[idx]["name"]
                sponsor_variant[key] = nm if rng.random() < 0.6 else variant(nm, "", rng, 0.4)
            return sponsor_variant[key]

        for f in b.facilities:
            if BANK_KEY not in f.holders or f.holders[BANK_KEY] <= 0:
                continue
            g = groups[f.gid]
            syndicate = "; ".join(f"{b.lenders[k]['name']} {v * 100:.0f}%" for k, v in f.holders.items() if k not in (BANK_KEY,) and k in b.lenders)
            share = f.holders[BANK_KEY]
            cov = "" if not f.covenants else f"max_net_leverage={f.covenants['max_net_leverage']:.2f};stepdown=0.25/yr;floor={f.covenants['floor']:.2f};min_interest_cover={f.covenants['min_interest_cover']:.2f}" + (";test=springing@35%" if f.cov_test_when_drawn else "")
            for t in sorted(f.history):
                if t < f.visible_from:
                    continue
                status = "performing"
                if g.default_t is not None and t >= g.default_t:
                    if t > g.default_t + 3:
                        break
                    status = "default"
                loan_rows.append(dict(
                    as_of=PERIODS[t], obligor_id=g.obligor_id, obligor_name=booked_name("loan_system", f.borrower_ref, 0.3),
                    obligor_country=ent_by_ref[f.borrower_ref][1]["country"], sector=SECTORS[g.sector]["name"],
                    registration_no=f.borrower_ref if (g.gid * 7919) % 4 != 0 else "",
                    sponsor=sponsor_name("loan_system", g.sponsor), facility_id=f.fid,
                    facility_type={"RCF": "Revolving credit facility", "TLA": "Term loan A", "UNI": "Unitranche term loan",
                                   "TLB": "Term loan B", "RPA": "Receivables purchase", "SPV_TL": "SPV term loan"}[f.ftype],
                    seniority=f.seniority, collateral=f.collateral, currency="USD",
                    commitment_usd_m=round(f.commit_history.get(t, f.commitment) * share, 3),
                    drawn_usd_m=round(f.history[t] * share, 3), rate_type="floating" if f.floating else "fixed",
                    spread_bps=round(f.spread * 1e4), maturity=maturity_in_force(f.maturity_year, PERIODS[t]),
                    internal_grade=b.grades.get((g.gid, t), ""), covenants=cov, syndicate=syndicate,
                    status=status, lgd_realised=round(g.lgd, 3) if status == "default" and g.lgd is not None else ""))
        # fund-finance (back-leverage) facilities: commitment sized at first period
        fund_pool: dict[tuple[str, int], float] = {}
        for f in b.facilities:
            for holder, sh in f.holders.items():
                if holder.startswith("F:"):
                    g = groups[f.gid]
                    for t, o in f.history.items():
                        if t < f.visible_from or (g.default_t is not None and t > g.default_t + 2):
                            continue
                        fund_pool[(holder, t)] = fund_pool.get((holder, t), 0.0) + o * sh
        self.fund_pool = fund_pool
        bl_rows = []
        for fund_i, (code, name, _manager, financed, _bias, _lag) in enumerate(FUNDS):
            if not financed:
                continue
            key = f"F:{code}"
            fr = np.random.default_rng([b.seed, 500 + fund_i])
            advance = float(fr.uniform(0.5, 0.65))
            bank_share = float(fr.uniform(0.2, 0.35))  # we are one of several senior lenders to each fund
            pools = [fund_pool.get((key, t), 0.0) for t in range(T)]
            commit = round(max(pools) * advance * bank_share * 1.1, 1)
            bl_rows.append(dict(fund=key, advance=advance, bank_share=bank_share, commit=commit))
            for t in range(T):
                if pools[t] <= 0:
                    continue
                drawn = round(min(commit, pools[t] * advance * bank_share * 0.95), 3)
                loan_rows.append(dict(
                    as_of=PERIODS[t], obligor_id=f"OBL-FF-{code}", obligor_name=name, obligor_country="US", sector="Fund finance",
                    registration_no="",
                    sponsor="", facility_id=f"FAC-FF-{code}", facility_type="Back-leverage (fund finance)", seniority="1L",
                    collateral=f"Pledge of eligible loan assets; advance rate {advance * 100:.1f}%", currency="USD",
                    commitment_usd_m=commit, drawn_usd_m=drawn, rate_type="floating", spread_bps=275, maturity="2029-12-31",
                    internal_grade=4, covenants=f"max_advance_rate={advance:.4f};min_pool_obligors=20;max_single_obligor_pct=10",
                    syndicate=f"lender share of senior leverage {bank_share * 100:.0f}%", status="performing", lgd_realised=""))
        self._write_csv(raw_dir / "loan_system" / "facility_extract.csv", loan_rows, list(loan_rows[0].keys()))

        # 5. fund look-through reports (only funds we finance send them to us)
        fund_rows: dict[str, list[dict]] = {}
        fund_name_cache: dict[tuple[str, str], str] = {}
        for f in b.facilities:
            g = groups[f.gid]
            for holder, sh in f.holders.items():
                if not holder.startswith("F:") or not b.lenders[holder].get("financed"):
                    continue
                code = b.lenders[holder]["code"]
                key = (code, f.borrower_ref)
                if key not in fund_name_cache:
                    _, e = ent_by_ref[f.borrower_ref]
                    fund_name_cache[key] = variant(e["name"], e["legal_form"], rng, 0.65)
                    truth_names.append(dict(source=f"fund:{code}", raw_name=fund_name_cache[key], true_ref=f.borrower_ref))
                label = str(rng.choice(FUND_INDUSTRY_LABELS[g.sector]))
                for t in sorted(f.history):
                    if t < f.visible_from or (g.default_t is not None and t > g.default_t + 2):
                        continue
                    if report_date[(code, t)] > KNOWLEDGE_DATE:
                        continue
                    par = f.history[t] * sh
                    if par <= 0.01:
                        continue
                    mark = b.marks.get((code, g.gid, t), 100.0)
                    fin = b.fin.get((g.gid, min(t, g.default_t if g.default_t is not None else t)))
                    hl = [b.fin.get((g.gid, x)) for x in range(t - 3, t + 1)]
                    metrics = {}
                    if all(hl) and f.ftype != "SPV_TL":
                        ltm_e = sum(x["adjusted_ebitda"] for x in hl)
                        ltm_i = sum(x["interest_cash"] + x["interest_pik"] for x in hl)
                        nd = hl[-1]["total_debt"] - hl[-1]["cash"]
                        metrics = dict(ltm_ebitda_usd_m=round(ltm_e * float(rng.normal(1.0, 0.015)), 2),
                                       net_leverage_x=round(nd / ltm_e, 2) if ltm_e > 0 else "",
                                       interest_coverage_x=round(ltm_e / ltm_i, 2) if ltm_i > 0 else "")
                    defaulted = g.default_t is not None and t >= g.default_t
                    fund_rows.setdefault(code, []).append(dict(
                        period=PERIODS[t], fund=b.lenders[holder]["name"], portfolio_company=fund_name_cache[key],
                        country=ent_by_ref[f.borrower_ref][1]["country"], industry=label, sponsor=sponsor_name(f"fund:{code}", g.sponsor),
                        instrument={"UNI": "Unitranche", "TLB": "First lien term loan", "SPV_TL": "Receivables SPV term loan"}[f.ftype],
                        lien="First lien", par_usd=round(par * 1e6), fair_value_usd=round(par * mark / 100 * 1e6),
                        spread_bps=round(f.spread * 1e4), pik="Y" if (fin and fin.get("interest_pik", 0) > 0 and f.ftype != "SPV_TL") else "N",
                        non_accrual="Y" if defaulted else "N",
                        ltm_ebitda_usd_m=metrics.get("ltm_ebitda_usd_m", ""), net_leverage_x=metrics.get("net_leverage_x", ""),
                        interest_coverage_x=metrics.get("interest_coverage_x", ""), report_date=report_date[(code, t)]))
        for code, rows in fund_rows.items():
            self._write_csv(raw_dir / "fund_reports" / f"lookthrough_{code}.csv", rows, list(rows[0].keys()))

        # 6. collateral registry filings
        filings = []
        fn = 2018000000
        for f in b.facilities:
            g = groups[f.gid]
            if f.seniority == "UNS":
                continue
            start_t = f.visible_from
            if f.ftype in ("RPA", "SPV_TL") and not any(o > 0 for o in f.history.values()):
                continue
            if f.ftype in ("RPA", "SPV_TL"):
                start_t = min(t for t, o in f.history.items() if o > 0)
            for holder in f.holders:
                if holder in ("OTHER_INSTITUTIONAL",):
                    party = "Wilmington Loan Agency Services, as collateral agent"
                elif holder == BANK_KEY:
                    party = BANK_NAME
                elif holder.startswith("F:"):
                    party = f"{b.lenders[holder]['manager']}, as agent"
                elif holder in b.lenders:
                    party = b.lenders[holder]["name"]
                else:
                    continue
                fn += int(rng.integers(11, 977))
                debtor = f.borrower_ref
                dname = booked_name("collateral_registry", debtor, 0.5)
                filings.append(dict(filing_no=f"UCC-{fn}", debtor_name=dname, debtor_jurisdiction=ent_by_ref[debtor][1]["country"],
                                    secured_party=party, collateral_description=f.collateral,
                                    filed_date=period_end(PERIODS[max(start_t, 0)]) if start_t >= 0 else "2017-09-30",
                                    filing_type="initial", facility_hint=f.ftype))
                if f.ftype in ("UNI", "TLA", "TLB") and f.borrower_ref != g.top_ref and rng.random() < 0.6:
                    fn += int(rng.integers(11, 977))
                    filings.append(dict(filing_no=f"UCC-{fn}", debtor_name=booked_name("collateral_registry", g.top_ref, 0.5),
                                        debtor_jurisdiction=ent_by_ref[g.top_ref][1]["country"], secured_party=party,
                                        collateral_description="Pledge of equity interests in subsidiaries",
                                        filed_date=period_end(PERIODS[max(start_t, 0)]) if start_t >= 0 else "2017-09-30",
                                        filing_type="initial", facility_hint="guarantee"))
        for r in filings:
            r.pop("facility_hint", None)
        self._write_csv(raw_dir / "collateral_registry" / "filings.csv", filings, list(filings[0].keys()))

        # 7. trade dependencies (third-party supply-chain dataset; estimated, noisy)
        trade_rows = []
        for link in b.trade_links:
            s, c = groups[link["supplier"]], groups[link["customer"]]
            est = float(np.clip(round(link["w"] * float(np.exp(rng.normal(0, 0.2))) * 20) / 20, 0.05, 0.9))
            trade_rows.append(dict(supplier_name=booked_name("trade_data", s.opco_ref, 0.75), customer_name=booked_name("trade_data", c.opco_ref, 0.75),
                                   est_revenue_share=est, confidence=str(rng.choice(["high", "medium", "low"], p=[0.4, 0.4, 0.2])),
                                   as_of=period_end(AS_OF)))
        self._write_csv(raw_dir / "trade" / "dependencies.csv", trade_rows, list(trade_rows[0].keys()))

        # 8. borrower reporting packages (direct borrowers deliver quarterly compliance packages)
        pkg_rows = []
        quality_truth = []
        for g in groups:
            if not g.bank_direct:
                continue
            labels = LABEL_STYLES[g.label_style]
            mult = 1000.0 if g.unit == "USD k" else 1.0
            top = next(e for e in g.entities if e["ref"] == g.top_ref)
            legal = f"{top['name']} {top['legal_form']}"
            first = max(0, g.t0)
            for t in range(first, T):
                rec = b.fin.get((g.gid, t))
                if rec is None or (g.default_t is not None and t >= g.default_t):
                    break
                corrupt_item = None
                if rng.random() < 0.008:
                    corrupt_item = str(rng.choice(["revenue", "total_debt", "cash", "ebitda"]))
                missing = str(rng.choice(LINE_ITEMS)) if rng.random() < 0.005 else None
                rcv = received(g.gid, t)
                if rcv is None:
                    continue  # not yet received at the knowledge date
                if corrupt_item:
                    quality_truth.append(dict(reg_no=g.top_ref, period=PERIODS[t], issue="unit_error", item=corrupt_item))
                if missing:
                    quality_truth.append(dict(reg_no=g.top_ref, period=PERIODS[t], issue="missing_item", item=missing))
                for item, label in zip(LINE_ITEMS, labels, strict=True):
                    if item == missing:
                        continue
                    v = rec[item] * mult
                    if item == corrupt_item:
                        v *= 1000.0
                    pkg_rows.append(dict(reporting_entity=legal, registration_no=g.top_ref, period=PERIODS[t],
                                         period_end=period_end(PERIODS[t]), line_item=label, value=round(v, 3), unit=g.unit,
                                         received_date=rcv))
        self._write_csv(raw_dir / "borrower_reporting" / "packages.csv", pkg_rows, list(pkg_rows[0].keys()))

        # 8b. borrower debt schedules (instrument-level, as described by the borrower; off-balance-sheet items omitted)
        desc = {"UNI": "Unitranche term loan", "RCF": "Revolving credit facility", "TLA": "Term loan A", "TLB": "First lien term loan B",
                "NOTES": "Senior unsecured notes", "RPA": "Receivables purchase facility"}
        sched_rows = []
        facs_by_group: dict[int, list[Facility]] = {}
        for f in b.facilities:
            facs_by_group.setdefault(f.gid, []).append(f)
        for g in groups:
            if not g.bank_direct:
                continue
            top = next(e for e in g.entities if e["ref"] == g.top_ref)
            legal = f"{top['name']} {top['legal_form']}"
            for t in range(max(0, g.t0), T):
                if (g.gid, t) not in b.fin or (g.default_t is not None and t >= g.default_t):
                    break
                rcv = received(g.gid, t)
                if rcv is None:
                    continue
                for f in facs_by_group.get(g.gid, []):
                    if not f.on_balance_sheet or t < f.visible_from or f.history.get(t, 0.0) <= 0.01:
                        continue
                    if f.ftype in ("UNI", "TLB"):
                        fund_holders = [k for k in f.holders if k.startswith("F:")]
                        agent = b.lenders[fund_holders[0]]["manager"] if fund_holders else "Wilmington Loan Agency Services"
                        lender_desc = f"{agent} (agent)"
                    elif f.ftype == "NOTES":
                        lender_desc = "Noteholders"
                    else:
                        lead = max((k for k in f.holders if k in b.lenders), key=lambda k: f.holders[k], default=None)
                        lender_desc = b.lenders[lead]["name"] if lead else "Bank syndicate"
                    sched_rows.append(dict(reporting_entity=legal, registration_no=g.top_ref, period=PERIODS[t], instrument=desc[f.ftype],
                                           lender_or_agent=lender_desc, borrower_entity=ent_by_ref[f.borrower_ref][1]["name"],
                                           outstanding_usd_m=round(f.history[t], 3), received_date=rcv))
        self._write_csv(raw_dir / "borrower_reporting" / "debt_schedules.csv", sched_rows, list(sched_rows[0].keys()))

        # 9. credit events log (from loan servicing / workout; only for our obligors) + public default notices
        ev_rows = []
        for e in sorted(b.events, key=lambda x: (x["t"], x["gid"])):
            g = groups[e["gid"]]
            visible = g.bank_direct or e["type"] == "default"
            if not visible:
                continue
            ev_rows.append(dict(period=PERIODS[e["t"]], event_date=period_end(PERIODS[e["t"]]), obligor_id=g.obligor_id if g.bank_direct else "",
                                entity_name=booked_name("events", g.opco_ref, 0.35), registration_no=g.opco_ref if g.bank_direct else "",
                                event_type=e["type"], description=e["detail"], source="loan servicing" if g.bank_direct else "public default notice"))
        self._write_csv(raw_dir / "events" / "credit_events.csv", ev_rows, list(ev_rows[0].keys()))

        # 10. identifiers, FX, securities, contingent facilities, derivatives, guarantees, collateral, tokenised holdings
        more.write_all()

        # ---------------------------------------------------------- ground truth
        self._write_csv(truth_dir / "entity_name_truth.csv", truth_names, ["source", "raw_name", "true_ref"])
        self._write_csv(truth_dir / "hidden_leverage.csv",
                        [dict(top_ref=g.top_ref, opco_ref=g.opco_ref, gid=g.gid, display=g.display, hidden_start=PERIODS[g.hidden_start] if g.hidden_start is not None else "",
                              visible_in_lookthrough="Y" if g.hidden_visible else "N", default_period=PERIODS[g.default_t] if g.default_t is not None else "",
                              effective="Y" if (g.hidden_start is not None and (g.default_t is None or g.default_t > g.hidden_start)) else "N",
                              bank_direct="Y" if g.bank_direct else "N", showcase="Y" if g.showcase else "N") for g in groups if g.hidden],
                        ["top_ref", "opco_ref", "gid", "display", "hidden_start", "visible_in_lookthrough", "default_period", "effective",
                         "bank_direct", "showcase"])
        self._write_csv(truth_dir / "trade_links_truth.csv",
                        [dict(supplier_ref=groups[x["supplier"]].opco_ref, customer_ref=groups[x["customer"]].opco_ref, w=_r4(x["w"])) for x in b.trade_links],
                        ["supplier_ref", "customer_ref", "w"])
        self._write_csv(truth_dir / "package_quality_truth.csv", quality_truth, ["reg_no", "period", "issue", "item"])
        self._write_csv(truth_dir / "groups_truth.csv",
                        [dict(gid=g.gid, top_ref=g.top_ref, opco_ref=g.opco_ref, display=g.display, sector=g.sector, sponsor=b.sponsors[g.sponsor]["name"] if g.sponsor is not None else "",
                              structure=g.structure, bank_direct="Y" if g.bank_direct else "N", default_period=PERIODS[g.default_t] if g.default_t is not None else "",
                              hidden="Y" if g.hidden else "N", showcase="Y" if g.showcase else "N") for g in groups],
                        ["gid", "top_ref", "opco_ref", "display", "sector", "sponsor", "structure", "bank_direct", "default_period", "hidden", "showcase"])
        self._write_csv(truth_dir / "backleverage_terms.csv", bl_rows, ["fund", "advance", "bank_share", "commit"])

        manifest = self._manifest(raw_dir)
        (raw_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return manifest

    def _manifest(self, raw_dir: Path) -> dict:
        files = []
        for p in sorted(raw_dir.rglob("*.csv")):
            data = p.read_bytes()
            files.append(dict(path=p.relative_to(raw_dir).as_posix(), sha256=hashlib.sha256(data).hexdigest(),
                              bytes=len(data), rows=max(0, data.count(b"\n") - 1)))
        b = self.b
        return dict(
            synthetic=True, generator="undercurrent.synth.world", generator_version=GENERATOR_VERSION, seed=self.seed,
            as_of=AS_OF, as_of_period_end=period_end(AS_OF), knowledge_date=KNOWLEDGE_DATE, currency="USD", amounts="USD millions unless stated",
            our_lender=BANK_NAME, n_groups=len(b.groups), n_defaults=sum(1 for g in b.groups if g.default_t is not None),
            notice="All organisations, people, figures and documents in this dataset are fictional and machine-generated.",
            files=files,
        )


def generate(seed: int, raw_dir: Path, truth_dir: Path, n_groups: int = 600) -> dict:
    world = WorldBuilder(seed, n_groups=n_groups).build()
    return world.write(raw_dir, truth_dir)
