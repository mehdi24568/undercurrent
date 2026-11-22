"""Ingestion: raw source files → validated, entity-resolved canonical store.

Each loader records the source document it read, so every stored row carries
provenance. Entity resolution runs once per distinct (source, raw name) and is
persisted as an :class:`Alias`, including the candidates and reasons.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd
from sqlalchemy import delete, insert
from sqlalchemy.orm import Session

from .. import db
from ..entities.resolution import EntityResolver, MasterRecord, match_party
from .spreading import spread_package
from .taxonomy import FUND_INDUSTRY_TO_SECTOR, SECTOR_BY_NAME
from .validation import check_statement, detect_unit_errors

log = logging.getLogger("undercurrent.ingest")

SOURCE_DESCRIPTIONS = {
    "registry/corporate_registry.csv": ("corporate_registry", "Corporate registry extract: legal entities, ownership"),
    "reference/sponsors.csv": ("reference", "Sponsor reference list"),
    "reference/lenders.csv": ("reference", "Lender, fund and trade-finance counterparty reference list"),
    "macro/macro_quarterly.csv": ("macro", "Synthetic macro path (stylised; not real observations)"),
    "loan_system/facility_extract.csv": ("loan_system", "Loan system facility extract (our book), quarterly"),
    "collateral_registry/filings.csv": ("collateral_registry", "Collateral registry (UCC-style) filings search"),
    "trade/dependencies.csv": ("trade_data", "Third-party supply-chain dependency dataset (estimated shares)"),
    "borrower_reporting/packages.csv": ("borrower_package", "Borrower quarterly reporting packages (compliance certificates)"),
    "borrower_reporting/debt_schedules.csv": ("debt_schedule", "Borrower debt schedules (instrument level)"),
    "events/credit_events.csv": ("events", "Credit events log (loan servicing) and public default notices"),
}


class IdGen:
    def __init__(self) -> None:
        self.c: Counter[str] = Counter()

    def __call__(self, table: str) -> int:
        self.c[table] += 1
        return self.c[table]


def _parse_kv(s: str) -> dict:
    out: dict = {}
    if not isinstance(s, str) or not s:
        return out
    for part in s.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            try:
                out[k.strip()] = float(v.strip().split("/")[0])
            except ValueError:
                out[k.strip()] = v.strip()
    return out


def _bulk(session: Session, model, rows: list[dict], chunk: int = 5000) -> None:
    for i in range(0, len(rows), chunk):
        if rows[i:i + chunk]:
            session.execute(insert(model), rows[i:i + chunk])


class Ingestor:
    def __init__(self, session: Session, raw_dir: Path, resolver: EntityResolver):
        self.s = session
        self.raw = raw_dir
        self.er = resolver
        self.ids = IdGen()
        self.docs: dict[str, int] = {}
        self.entity_by_ref: dict[str, dict] = {}
        self.entity_rows: list[dict] = []
        self.group_rows: dict[int, dict] = {}
        self.alias_rows: list[dict] = []
        self.alias_cache: dict[tuple[str, str], tuple[int, int | None, str]] = {}
        self.issues: list[dict] = []
        self.report: dict = {"sources": {}, "resolution": defaultdict(Counter)}

    # ------------------------------------------------------------ helpers
    def _doc(self, rel: str) -> int:
        return self.docs[rel]

    def resolve(self, source: str, raw_name: str, country: str = "", reg_no: str = "") -> tuple[int, int | None, str]:
        """Returns (alias_id, linked entity_id or None, status).

        Only automatic matches link records. A match sent to analyst review keeps its *proposed* entity on the
        alias (for the review queue) but links nothing until an analyst confirms it, so an uncertain match never
        silently becomes an identity that exposures, signals or models rely on.
        """
        key = (source, raw_name if not reg_no else f"{raw_name}|{reg_no}")
        if key in self.alias_cache:
            return self.alias_cache[key]
        r = self.er.resolve(raw_name, country=country, registration_no=reg_no)
        ent_id = self.entity_by_ref[r.ref]["id"] if r.ref else None
        status = {"auto": "auto", "review": "pending", "unmatched": "unmatched"}[r.status]
        aid = self.ids("alias")
        self.alias_rows.append(dict(id=aid, source_type=source, raw_name=raw_name, country=country, entity_id=ent_id,
                                    confidence=round(r.confidence, 4), method=r.method, status=status, candidates=r.candidates))
        linked = ent_id if status == "auto" else None
        self.alias_cache[key] = (aid, linked, status)
        self.report["resolution"][source.split(":")[0]][status] += 1
        return aid, linked, status

    def group_of(self, entity_id: int | None) -> int | None:
        if entity_id is None:
            return None
        return self.entity_by_id[entity_id].get("group_id")

    # ------------------------------------------------------------ steps
    def register_sources(self) -> None:
        manifest = json.loads((self.raw / "MANIFEST.json").read_text(encoding="utf-8"))
        self.manifest = manifest
        rows = []
        for f in manifest["files"]:
            rel = f["path"]
            st, desc = SOURCE_DESCRIPTIONS.get(rel, ("fund_report" if rel.startswith("fund_reports/") else "other",
                                                      f"Fund look-through report ({rel.split('_')[-1].replace('.csv', '')})"))
            did = self.ids("source_document")
            self.docs[rel] = did
            rows.append(dict(id=did, source_type=st, path=f"data/raw/{rel}", sha256=f["sha256"], rows=f["rows"],
                             description=desc, synthetic=bool(manifest.get("synthetic", True)), ingested_at=db.utcnow()))
        _bulk(self.s, db.SourceDocument, rows)

    def load_registry(self) -> None:
        rel = "registry/corporate_registry.csv"
        df = pd.read_csv(self.raw / rel, dtype=str, keep_default_na=False)
        for r in df.itertuples(index=False):
            eid = self.ids("entity")
            name = r.legal_name.rsplit(" ", 1)[0] if r.legal_name.endswith(r.legal_form) else r.legal_name
            row = dict(id=eid, ref=r.registration_no, name=name, legal_form=r.legal_form, kind=r.entity_type,
                       country=r.country, city=r.city, parent_id=None,
                       ownership_pct=float(r.ownership_pct) if r.ownership_pct else None, group_id=None, is_ours=False,
                       attributes=dict(incorporated=r.incorporated, status=r.status, parent_ref=r.parent_registration_no),
                       source_document_id=self._doc(rel))
            self.entity_rows.append(row)
            self.entity_by_ref[r.registration_no] = row
        # parent links and groups (control = ownership > 50%)
        for row in self.entity_rows:
            p = row["attributes"]["parent_ref"]
            if p and p in self.entity_by_ref:
                row["parent_id"] = self.entity_by_ref[p]["id"]
        by_id = {r["id"]: r for r in self.entity_rows}

        def root(e: dict) -> dict:
            seen = 0
            while e["parent_id"] and (e["ownership_pct"] or 0) > 50 and seen < 10:
                e = by_id[e["parent_id"]]
                seen += 1
            return e

        children: dict[int, list[dict]] = defaultdict(list)
        for e in self.entity_rows:
            if e["parent_id"]:
                children[e["parent_id"]].append(e)
        for e in self.entity_rows:
            top = root(e)
            if top["id"] not in self.group_rows:
                name = top["name"]
                if top["kind"] == "holding":
                    ops = [c for c in children.get(top["id"], []) if c["kind"] == "operating"]
                    if ops:
                        name = ops[0]["name"]
                gid = self.ids("obligor_group")
                self.group_rows[top["id"]] = dict(id=gid, name=name, top_entity_id=top["id"], sector="UNC",
                                                  country=top["country"], sponsor_id=None, bank_direct=False,
                                                  lookthrough=False, status="performing", default_period=None, obligor_ids=[])
            e["group_id"] = self.group_rows[top["id"]]["id"]
        self.er.set_index([MasterRecord(r["ref"], f"{r['name']} {r['legal_form']}", r["country"], r["kind"]) for r in self.entity_rows])
        self.report["sources"][rel] = len(df)

    def load_reference(self) -> None:
        sp = pd.read_csv(self.raw / "reference/sponsors.csv", dtype=str, keep_default_na=False)
        for i, r in enumerate(sp.itertuples(index=False)):
            eid = self.ids("entity")
            row = dict(id=eid, ref=f"SPONSOR:{i:03d}", name=r.sponsor_name, legal_form="", kind="sponsor", country=r.country,
                       city="", parent_id=None, ownership_pct=None, group_id=None, is_ours=False, attributes={},
                       source_document_id=self._doc("reference/sponsors.csv"))
            self.entity_rows.append(row)
            self.entity_by_ref[row["ref"]] = row
        ld = pd.read_csv(self.raw / "reference/lenders.csv", dtype=str, keep_default_na=False)
        managers: dict[str, list[str]] = defaultdict(list)
        for r in ld.itertuples(index=False):
            eid = self.ids("entity")
            row = dict(id=eid, ref=f"LENDER:{r.lender_code}", name=r.lender_name, legal_form="", kind=r.kind, country=r.country,
                       city="", parent_id=None, ownership_pct=None, group_id=None, is_ours=r.lender_code == "BANK",
                       attributes=dict(manager=r.manager, financed_by_us=r.financed_by_us == "Y"),
                       source_document_id=self._doc("reference/lenders.csv"))
            self.entity_rows.append(row)
            self.entity_by_ref[row["ref"]] = row
            if r.manager:
                managers[r.manager].append(row["ref"])
        for m, funds in managers.items():
            eid = self.ids("entity")
            row = dict(id=eid, ref=f"MANAGER:{re.sub(r'[^A-Z0-9]+', '-', m.upper()).strip('-')}", name=m, legal_form="",
                       kind="manager", country="US", city="", parent_id=None, ownership_pct=None, group_id=None, is_ours=False,
                       attributes=dict(funds=funds), source_document_id=self._doc("reference/lenders.csv"))
            self.entity_rows.append(row)
            self.entity_by_ref[row["ref"]] = row
        self.entity_by_id = {r["id"]: r for r in self.entity_rows}
        self.ours = next(r for r in self.entity_rows if r["is_ours"])
        self.sponsor_choices = {r["ref"]: r["name"] for r in self.entity_rows if r["kind"] == "sponsor"}
        self.party_choices = {r["ref"]: r["name"] for r in self.entity_rows if r["kind"] in ("bank", "fund", "trade_finance", "manager")}
        self.fund_by_name = {r["name"]: r for r in self.entity_rows if r["kind"] == "fund"}

    def _sponsor(self, raw: str) -> int | None:
        if not raw:
            return None
        key, _ = match_party(raw, self.sponsor_choices, threshold=80)
        return self.entity_by_ref[key]["id"] if key else None

    def load_loan_system(self) -> None:
        rel = "loan_system/facility_extract.csv"
        df = pd.read_csv(self.raw / rel, dtype={"registration_no": str, "internal_grade": str}, keep_default_na=False)
        fac_rows, bal_rows = [], []
        sector_votes: dict[int, Counter] = defaultdict(Counter)
        for fid, sub in df.groupby("facility_id", sort=False):
            first = sub.iloc[0]
            attrs: dict = {}
            fund_entity_id = None
            if first["facility_type"].startswith("Back-leverage"):
                fund = self.fund_by_name.get(first["obligor_name"])
                borrower_id = fund["id"] if fund else None
                fund_entity_id = borrower_id
                alias_id = None
                m = re.search(r"advance rate ([\d.]+)%", first["collateral"])
                attrs["advance_rate"] = float(m.group(1)) / 100 if m else 0.55
                m2 = re.search(r"([\d.]+)%", first["syndicate"])
                attrs["bank_share_of_senior"] = float(m2.group(1)) / 100 if m2 else 1.0
                group_id = None
            else:
                alias_id, borrower_id, _ = self.resolve("loan_system", first["obligor_name"], first["obligor_country"], first["registration_no"])
                group_id = self.group_of(borrower_id)
                synd = []
                our_share = 1.0
                for part in [p.strip() for p in str(first["syndicate"]).split(";") if p.strip()]:
                    m = re.match(r"(.+?)\s+([\d.]+)%$", part)
                    if m:
                        key, _ = match_party(m.group(1), self.party_choices)
                        synd.append(dict(name=m.group(1), share=float(m.group(2)) / 100,
                                         lender_entity_id=self.entity_by_ref[key]["id"] if key else None))
                        our_share -= float(m.group(2)) / 100
                attrs["syndicate"] = synd
                attrs["our_share"] = round(max(our_share, 0.01), 4)
                if group_id is not None:
                    g = self.group_rows_by_id[group_id]
                    g["bank_direct"] = True
                    if first["obligor_id"] not in g["obligor_ids"]:
                        g["obligor_ids"].append(first["obligor_id"])
                    sector_votes[group_id][SECTOR_BY_NAME.get(first["sector"], "UNC")] += 1
                    sp = self._sponsor(first["sponsor"])
                    if sp:
                        g["sponsor_id"] = sp
            fac_id = self.ids("facility")
            fac_rows.append(dict(id=fac_id, facility_ref=fid, lender_entity_id=self.ours["id"], borrower_entity_id=borrower_id,
                                 borrower_alias_id=alias_id, group_id=group_id, fund_entity_id=fund_entity_id,
                                 facility_type=first["facility_type"], seniority=first["seniority"], collateral=first["collateral"],
                                 is_ours=True, rate_type=first["rate_type"], spread_bps=float(first["spread_bps"]),
                                 maturity=first["maturity"], covenants=_parse_kv(first["covenants"]), attributes=attrs,
                                 source_document_id=self._doc(rel)))
            for r in sub.itertuples(index=False):
                bal_rows.append(dict(id=self.ids("facility_balance"), facility_id=fac_id, period=r.as_of,
                                     commitment=float(r.commitment_usd_m), drawn=float(r.drawn_usd_m), status=r.status,
                                     internal_grade=int(r.internal_grade) if str(r.internal_grade).strip() else None,
                                     lgd_realised=float(r.lgd_realised) if str(r.lgd_realised).strip() else None))
        for gid, votes in sector_votes.items():
            self.group_rows_by_id[gid]["sector"] = votes.most_common(1)[0][0]
        self.fac_rows, self.bal_rows = fac_rows, bal_rows
        self.report["sources"][rel] = len(df)

    def load_fund_reports(self) -> None:
        rows = []
        sector_votes: dict[int, Counter] = defaultdict(Counter)
        for path in sorted((self.raw / "fund_reports").glob("lookthrough_*.csv")):
            rel = f"fund_reports/{path.name}"
            code = path.stem.split("_")[-1]
            df = pd.read_csv(path, keep_default_na=False)
            fund = self.fund_by_name.get(df["fund"].iloc[0])
            for r in df.itertuples(index=False):
                aid, ent, _ = self.resolve(f"fund:{code}", r.portfolio_company, r.country)
                gid = self.group_of(ent)
                par = float(r.par_usd) / 1e6
                fv = float(r.fair_value_usd) / 1e6
                rows.append(dict(id=self.ids("holding"), fund_entity_id=fund["id"], borrower_entity_id=ent, alias_id=aid,
                                 group_id=gid, period=r.period, instrument=r.instrument, par=par, fair_value=fv,
                                 mark=round(fv / par * 100, 3) if par else 0.0, pik=r.pik == "Y", non_accrual=r.non_accrual == "Y",
                                 ltm_ebitda=float(r.ltm_ebitda_usd_m) if r.ltm_ebitda_usd_m != "" else None,
                                 net_leverage=float(r.net_leverage_x) if r.net_leverage_x != "" else None,
                                 interest_cover=float(r.interest_coverage_x) if r.interest_coverage_x != "" else None,
                                 report_date=(getattr(r, "report_date", "") or None), source_document_id=self._doc(rel)))
                if gid is not None:
                    g = self.group_rows_by_id[gid]
                    g["lookthrough"] = True
                    sector_votes[gid][FUND_INDUSTRY_TO_SECTOR.get(r.industry.lower(), "UNC")] += 1
                    if g["sponsor_id"] is None and r.sponsor:
                        g["sponsor_id"] = self._sponsor(r.sponsor)
            self.report["sources"][rel] = len(df)
        for gid, votes in sector_votes.items():
            if self.group_rows_by_id[gid]["sector"] == "UNC":
                self.group_rows_by_id[gid]["sector"] = votes.most_common(1)[0][0]
        self.holding_rows = rows

    def load_filings(self) -> None:
        rel = "collateral_registry/filings.csv"
        df = pd.read_csv(self.raw / rel, dtype=str, keep_default_na=False)
        rows = []
        agents: dict[str, int] = {}
        for r in df.itertuples(index=False):
            aid, ent, _ = self.resolve("collateral_registry", r.debtor_name, r.debtor_jurisdiction)
            key, _ = match_party(r.secured_party, self.party_choices)
            party_id = self.entity_by_ref[key]["id"] if key else None
            if party_id is None:
                nm = re.sub(r",?\s*as (collateral )?agent$", "", r.secured_party, flags=re.I).strip()
                if nm not in agents:
                    eid = self.ids("entity")
                    row = dict(id=eid, ref=f"AGENT:{re.sub(r'[^A-Z0-9]+', '-', nm.upper()).strip('-')}", name=nm, legal_form="",
                               kind="agent", country="US", city="", parent_id=None, ownership_pct=None, group_id=None,
                               is_ours=False, attributes={}, source_document_id=self._doc(rel))
                    self.entity_rows.append(row)
                    self.entity_by_ref[row["ref"]] = row
                    self.entity_by_id[eid] = row
                    agents[nm] = eid
                party_id = agents[nm]
            rows.append(dict(id=self.ids("collateral_claim"), filing_no=r.filing_no, debtor_entity_id=ent, debtor_alias_id=aid,
                             group_id=self.group_of(ent), secured_party_raw=r.secured_party, secured_party_entity_id=party_id,
                             collateral=r.collateral_description, filed_date=r.filed_date, source_document_id=self._doc(rel)))
        self.claim_rows = rows
        self.report["sources"][rel] = len(df)

    def load_trade(self) -> None:
        rel = "trade/dependencies.csv"
        df = pd.read_csv(self.raw / rel, keep_default_na=False)
        rows = []
        for r in df.itertuples(index=False):
            sa, se, _ = self.resolve("trade_data", r.supplier_name)
            ca, ce, _ = self.resolve("trade_data", r.customer_name)
            rows.append(dict(id=self.ids("trade_link"), supplier_group_id=self.group_of(se), customer_group_id=self.group_of(ce),
                             supplier_alias_id=sa, customer_alias_id=ca, share=float(r.est_revenue_share),
                             confidence=r.confidence, as_of=str(getattr(r, "as_of", "") or "") or None, source_document_id=self._doc(rel)))
        self.trade_rows = rows
        self.report["sources"][rel] = len(df)

    def load_packages(self) -> None:
        rel = "borrower_reporting/packages.csv"
        df = pd.read_csv(self.raw / rel, keep_default_na=False)
        stmts: dict[int, list[dict]] = defaultdict(list)
        for (reg, period), sub in df.groupby(["registration_no", "period"], sort=False):
            ent = self.entity_by_ref.get(reg)
            if ent is None:
                self.issues.append(dict(severity="high", issue_type="unknown_reporting_entity", item=None, group_id=None, period=period,
                                        detail=f"Package for unknown registration number {reg}", source_document_id=self._doc(rel)))
                continue
            gid = ent["group_id"]
            values, mapping, issues = spread_package(list(zip(sub["line_item"], sub["value"], strict=True)), sub["unit"].iloc[0])
            issues += check_statement(values)
            rcv = str(sub["received_date"].iloc[0]) if "received_date" in sub.columns and str(sub["received_date"].iloc[0]) else None
            stmts[gid].append(dict(entity_id=ent["id"], period=period, period_end=sub["period_end"].iloc[0], values=values,
                                   unit=sub["unit"].iloc[0], mapping=mapping, issues=issues, received_date=rcv))
        rows = []
        for gid, lst in stmts.items():
            lst.sort(key=lambda x: x["period"])
            items = sorted({k for x in lst for k in x["values"]})
            series = {k: [x["values"].get(k) for x in lst] for k in items}
            for pos, item, factor in detect_unit_errors(series):
                st = lst[pos]
                old = st["values"][item]
                st["values"][item] = old * factor
                st["issues"].append(dict(severity="watch", issue_type="unit_error_autocorrected", item=item,
                                         detail=f"{item} {old:,.1f} is ~{1 / factor:,.0f}x adjacent periods; scaled by {factor:g} (pending analyst confirmation)"))
                # identity breaks caused by the slip are resolved by the correction
                st["issues"] = [i for i in st["issues"] if i["issue_type"] != "identity_break"] + check_statement(st["values"])
            for st in lst:
                status = "ok"
                if any(i["severity"] == "high" for i in st["issues"]):
                    status = "flagged"
                elif st["issues"]:
                    status = "review"
                rows.append(dict(id=self.ids("financial_statement"), group_id=gid, entity_id=st["entity_id"], period=st["period"],
                                 period_end=st["period_end"], values={k: round(v, 4) for k, v in st["values"].items()},
                                 unit_reported=st["unit"], mapping=dict(items=st["mapping"]), quality_status=status,
                                 received_date=st["received_date"], source_document_id=self._doc(rel), upload_id=None))
                for i in st["issues"]:
                    self.issues.append(dict(i, group_id=gid, period=st["period"], source_document_id=self._doc(rel)))
        self.stmt_rows = rows
        self.report["sources"][rel] = len(df)

    def load_debt_schedules(self) -> None:
        rel = "borrower_reporting/debt_schedules.csv"
        df = pd.read_csv(self.raw / rel, keep_default_na=False)
        rows = []
        for r in df.itertuples(index=False):
            ent = self.entity_by_ref.get(r.registration_no)
            if ent is None:
                continue
            rows.append(dict(id=self.ids("debt_schedule_line"), group_id=ent["group_id"], period=r.period, instrument=r.instrument,
                             lender_or_agent=r.lender_or_agent, borrower_entity=r.borrower_entity,
                             outstanding=float(r.outstanding_usd_m), received_date=(str(getattr(r, "received_date", "")) or None),
                             source_document_id=self._doc(rel)))
        self.sched_rows = rows
        self.report["sources"][rel] = len(df)

    def load_events(self) -> None:
        rel = "events/credit_events.csv"
        df = pd.read_csv(self.raw / rel, dtype=str, keep_default_na=False)
        rows = []
        for r in df.itertuples(index=False):
            aid, ent, _ = self.resolve("events", r.entity_name, "", r.registration_no)
            gid = self.group_of(ent)
            rows.append(dict(id=self.ids("credit_event"), group_id=gid, alias_id=aid, period=r.period, event_date=r.event_date,
                             event_type=r.event_type, description=r.description, source=r.source, source_document_id=self._doc(rel)))
            if r.event_type == "default" and gid is not None:
                g = self.group_rows_by_id[gid]
                if g["default_period"] is None or r.period < g["default_period"]:
                    g["default_period"] = r.period
                    g["status"] = "default"
        self.event_rows = rows
        self.report["sources"][rel] = len(df)

    def load_macro(self) -> None:
        df = pd.read_csv(self.raw / "macro/macro_quarterly.csv")
        self.macro_rows = [dict(period=r.period, period_end=r.period_end, base_rate=float(r.base_rate_pct), gdp_yoy=float(r.gdp_yoy_pct),
                                hy_spread_bp=float(r.hy_spread_bp)) for r in df.itertuples(index=False)]

    def persist(self) -> None:
        s = self.s
        groups = list(self.group_rows.values())
        # entity rows reference groups and groups reference entities: insert groups without FKs first
        _bulk(s, db.ObligorGroup, [dict(g, top_entity_id=None, sponsor_id=None) for g in groups])
        ents = sorted(self.entity_rows, key=lambda r: r["id"])
        _bulk(s, db.Entity, [dict(e, parent_id=None) for e in ents])
        for e in ents:
            if e["parent_id"]:
                s.execute(db.Entity.__table__.update().where(db.Entity.id == e["id"]).values(parent_id=e["parent_id"]))
        for g in groups:
            s.execute(db.ObligorGroup.__table__.update().where(db.ObligorGroup.id == g["id"]).values(
                top_entity_id=g["top_entity_id"], sponsor_id=g["sponsor_id"]))
        _bulk(s, db.Alias, self.alias_rows)
        _bulk(s, db.Facility, self.fac_rows)
        _bulk(s, db.FacilityBalance, self.bal_rows)
        _bulk(s, db.Holding, self.holding_rows)
        _bulk(s, db.CollateralClaim, self.claim_rows)
        _bulk(s, db.TradeLink, self.trade_rows)
        _bulk(s, db.FinancialStatement, self.stmt_rows)
        _bulk(s, db.DebtScheduleLine, self.sched_rows)
        _bulk(s, db.CreditEvent, self.event_rows)
        _bulk(s, db.Macro, self.macro_rows)
        _bulk(s, db.DataIssue, [dict(id=self.ids("data_issue"), source_document_id=i.get("source_document_id"), group_id=i.get("group_id"),
                                     period=i.get("period"), severity=i["severity"], issue_type=i["issue_type"], item=i.get("item"),
                                     detail=i["detail"], status="auto_corrected" if i["issue_type"] == "unit_error_autocorrected" else "open",
                                     created_at=db.utcnow()) for i in self.issues])
        db.sync_sequences(s)

    def run(self) -> dict:
        t0 = time.time()
        self.register_sources()
        self.load_registry()
        self.group_rows_by_id = {g["id"]: g for g in self.group_rows.values()}
        self.load_reference()
        self.load_loan_system()
        self.load_fund_reports()
        self.load_filings()
        self.load_trade()
        self.load_packages()
        self.load_debt_schedules()
        self.load_events()
        self.load_macro()
        self.persist()
        rep = self.report
        rep["resolution"] = {k: dict(v) for k, v in rep["resolution"].items()}
        rep["issues"] = dict(Counter(i["issue_type"] for i in self.issues))
        rep["groups"] = len(self.group_rows)
        rep["groups_in_book"] = sum(1 for g in self.group_rows.values() if g["bank_direct"] or g["lookthrough"])
        rep["seconds"] = round(time.time() - t0, 1)
        rep["as_of"] = self.manifest.get("as_of")
        return rep


def clear_ingested(session: Session) -> None:
    for model in (db.DataIssue, db.CreditEvent, db.DebtScheduleLine, db.FinancialStatement, db.TradeLink, db.CollateralClaim,
                  db.Holding, db.FacilityBalance, db.Facility, db.Alias, db.Macro):
        session.execute(delete(model))
