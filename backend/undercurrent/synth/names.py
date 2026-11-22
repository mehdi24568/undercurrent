"""Fictional name generation and realistic name-variant noise for entity resolution."""

from __future__ import annotations

import numpy as np

PREFIXES = [
    "Varr", "Cald", "Brenn", "Halv", "Orr", "Tams", "Quorv", "Pell", "Ostr", "Marl", "Fenw", "Corv",
    "Dunm", "Ashv", "Kell", "Lorr", "Brax", "Thorn", "Wyst", "Selv", "Harr", "Ivel", "Jasp", "Kint",
    "Lyth", "Morv", "Nesb", "Oakm", "Penn", "Ravn", "Stell", "Tarn", "Ulv", "Vesp", "Wend", "Yarl",
    "Zenn", "Aldr", "Bryc", "Cind", "Dovr", "Emb", "Fald", "Glen", "Hesk", "Istr", "Joss", "Karv",
]
SUFFIXES = [
    "ow", "erra", "ane", "ix", "eth", "ora", "anta", "idge", "ova", "esk", "ing", "aro", "en", "ith",
    "ley", "mere", "ston", "vale", "wick", "dell", "ford", "gate", "holm", "lund", "mark", "rook",
]
SECTOR_WORDS = {
    "SWT": ["Software", "Systems", "Data", "Cloud", "Analytics", "Digital"],
    "HCS": ["Health", "Care Partners", "Clinical Services", "Medical Group", "Dental Partners"],
    "IND": ["Industries", "Precision", "Manufacturing", "Engineering", "Fabrication", "Machining"],
    "AUT": ["Motion Systems", "Automotive", "Drivetrain", "Components", "Brake Technologies", "Mobility"],
    "CRT": ["Retail", "Home Stores", "Outfitters", "Brands", "Marketplace", "Goods"],
    "BSV": ["Business Services", "Staffing", "Facility Services", "Consulting", "Solutions"],
    "BLD": ["Building Products", "Windows & Doors", "Roofing", "Materials", "Supply"],
    "FNB": ["Foods", "Beverages", "Bakeries", "Provisions", "Dairy", "Ingredients"],
    "TRL": ["Logistics", "Freight", "Transport", "Distribution", "Carriers"],
    "CHM": ["Chemicals", "Coatings", "Polymers", "Specialty Materials", "Resins"],
    "MED": ["Media", "Broadcasting", "Telecom", "Networks", "Publishing"],
}
LEGAL_FORMS = {
    "US": ["Inc.", "LLC", "Corp."],
    "CA": ["Inc.", "Ltd."],
    "GB": ["Ltd", "Limited", "plc"],
    "DE": ["GmbH", "AG"],
    "FR": ["SAS", "SA"],
    "NL": ["B.V."],
}
SPONSOR_WORDS = ["Partners", "Capital", "Equity Partners", "Investment Partners", "Capital Partners"]
FUND_MANAGER_WORDS = ["Credit Partners", "Capital Management", "Direct Lending", "Asset Management"]
BANK_WORDS = ["National Bank", "Bank", "Bank plc", "Bank AG", "Banque", "Capital Lending", "Trust"]

ABBREVIATIONS = {
    "systems": "sys", "international": "intl", "technologies": "tech", "technology": "tech",
    "holdings": "hldgs", "group": "grp", "manufacturing": "mfg", "services": "svcs", "company": "co",
    "corporation": "corp", "incorporated": "inc", "limited": "ltd", "partners": "ptnrs",
    "logistics": "logistix", "distribution": "dist", "industries": "inds", "products": "prods",
    "and": "&", "engineering": "eng", "management": "mgmt", "automotive": "auto",
}
LEGAL_FORM_VARIANTS = {
    "Inc.": ["Inc", "Inc.", "Incorporated", "INC"],
    "LLC": ["LLC", "L.L.C.", "llc"],
    "Corp.": ["Corp", "Corporation", "Corp."],
    "Ltd.": ["Ltd", "Limited", "Ltd."],
    "Ltd": ["Ltd", "Limited", "Ltd."],
    "Limited": ["Ltd", "Limited"],
    "plc": ["plc", "PLC", "Public Limited Company"],
    "GmbH": ["GmbH", "G.m.b.H.", "Gmbh"],
    "AG": ["AG", "A.G."],
    "SAS": ["SAS", "S.A.S."],
    "SA": ["SA", "S.A."],
    "B.V.": ["BV", "B.V."],
}


class NameFactory:
    """Generates unique fictional roots so that every organisation name is distinct."""

    def __init__(self, rng: np.random.Generator):
        self.rng = rng
        self.used: set[str] = set()

    def root(self) -> str:
        for _ in range(10_000):
            r = self.rng.choice(PREFIXES) + self.rng.choice(SUFFIXES)
            if r not in self.used:
                self.used.add(r)
                return r
        raise RuntimeError("name space exhausted")

    def company(self, sector: str, country: str) -> tuple[str, str]:
        base = f"{self.root()} {self.rng.choice(SECTOR_WORDS[sector])}"
        form = str(self.rng.choice(LEGAL_FORMS[country]))
        return base, form

    def sponsor(self) -> str:
        return f"{self.root()} {self.rng.choice(SPONSOR_WORDS)}"

    def manager(self) -> str:
        return f"{self.root()} {self.rng.choice(FUND_MANAGER_WORDS)}"

    def bank(self) -> str:
        return f"{self.root()} {self.rng.choice(BANK_WORDS)}"


def variant(name: str, legal_form: str, rng: np.random.Generator, intensity: float = 0.5) -> str:
    """Return a realistic spelling variant of `name legal_form` as another system might record it.

    `intensity` in [0, 1] controls how aggressive the noise is.
    """
    words = name.split()
    out: list[str] = []
    for w in words:
        lw = w.lower()
        if lw in ABBREVIATIONS and rng.random() < 0.45 * intensity + 0.1:
            out.append(ABBREVIATIONS[lw].title() if rng.random() < 0.6 else ABBREVIATIONS[lw].upper())
        else:
            out.append(w)
    s = " ".join(out)
    # typo: swap or drop a character (rare)
    if rng.random() < 0.18 * intensity and len(s) > 6:
        i = int(rng.integers(1, len(s) - 2))
        if rng.random() < 0.5:
            s = s[:i] + s[i + 1] + s[i] + s[i + 2:]
        else:
            s = s[:i] + s[i + 1:]
    forms = LEGAL_FORM_VARIANTS.get(legal_form, [legal_form])
    r = rng.random()
    if r < 0.15 * intensity:
        form = ""  # legal form omitted
    else:
        form = str(rng.choice(forms))
    s = f"{s}, {form}" if (form and rng.random() < 0.3) else f"{s} {form}".strip()
    case = rng.random()
    if case < 0.25 * intensity:
        s = s.upper()
    elif case < 0.3 * intensity:
        s = s.lower()
    if rng.random() < 0.08 * intensity:
        s = "The " + s
    return " ".join(s.split())
