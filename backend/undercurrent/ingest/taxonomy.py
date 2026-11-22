"""Reference taxonomies maintained by the lender (sector names, fund-industry mappings)."""

SECTORS = {
    "SWT": "Software & IT Services", "HCS": "Healthcare Services", "IND": "Industrial Manufacturing",
    "AUT": "Auto Components", "CRT": "Consumer Retail", "BSV": "Business Services", "BLD": "Building Products",
    "FNB": "Food & Beverage", "TRL": "Transportation & Logistics", "CHM": "Specialty Chemicals", "MED": "Media & Telecom",
}
SECTOR_BY_NAME = {v: k for k, v in SECTORS.items()}

# Fund look-through reports use each manager's own industry labels.
FUND_INDUSTRY_TO_SECTOR = {
    "software": "SWT", "technology": "SWT", "it services": "SWT", "healthcare": "HCS", "healthcare providers": "HCS",
    "industrials": "IND", "capital goods": "IND", "automotive": "AUT", "auto parts & equipment": "AUT",
    "retail": "CRT", "consumer discretionary": "CRT", "business services": "BSV", "commercial services": "BSV",
    "building products": "BLD", "construction materials": "BLD", "food & beverage": "FNB", "consumer staples": "FNB",
    "transportation": "TRL", "logistics": "TRL", "chemicals": "CHM", "materials": "CHM", "media": "MED",
    "telecommunications": "MED",
}

COUNTRY_NAMES = {"US": "United States", "GB": "United Kingdom", "DE": "Germany", "FR": "France", "NL": "Netherlands",
                 "CA": "Canada"}
