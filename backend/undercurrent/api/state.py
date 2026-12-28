"""Application state: the analytics working set held in memory for the API.

Loaded lazily from the database and model artifacts; ``refresh_exposures`` recomputes the
cheap views (exposures, groups, graph, queue) after data edits; a full analytics re-run
(models, signals) is a separate background job.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import select

from .. import db
from ..analytics import exposure as expo
from ..analytics.book import Book, load_book, shift_period
from ..analytics.models import FEATURE_LABELS, model_frame
from ..analytics.network import build_graph, centrality, debtrank, ego, network_analytics
from ..analytics.portfolio import ENGINE_VERSION, simulate
from ..analytics.signal_catalog import describe
from ..analytics.signals import priority_queue
from ..config import Settings
from ..ingest.taxonomy import COUNTRY_NAMES, SECTORS

log = logging.getLogger("undercurrent.state")

RATIO_SERIES = ["lev_adj", "lev_rep", "icr", "icr_rep", "margin", "rev_growth_yoy", "dso", "addback_share", "ocf_conversion",
                "cash_bridge_gap", "headroom_min", "headroom_reported", "cov_max_lev", "cov_min_icr", "mark_min", "mark_mean",
                "mark_dispersion", "n_holders", "direct_ead", "rcf_utilization", "cash_icr", "unreported_claims_ratio",
                "unexplained_secured_parties", "customer_distress", "ltm_revenue", "ltm_ebitda", "ltm_adjusted_ebitda",
                "net_debt", "total_debt", "cash", "internal_grade"]


class NotReady(RuntimeError):
    pass


class AppState:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.lock = threading.RLock()
        self.loaded = False
        self.analytics_job: dict = dict(status="idle")

    # ------------------------------------------------------------------ loading
    def ensure(self) -> AppState:
        if not self.loaded:
            with self.lock:
                if not self.loaded:
                    self.load()
        return self

    def load(self) -> None:
        s = self.settings
        with db.get_engine().connect() as conn:
            self.book: Book = load_book(conn)
            info = dict(conn.execute(select(db.SchemaInfo.key, db.SchemaInfo.value)).all())
            self.info = info
            sc = pd.read_sql(select(db.Score.group_id, db.Score.period, db.Score.pd_12m, db.Score.pd_term, db.Score.drivers,
                                    db.Score.anomaly_score, db.Score.anomaly_drivers, db.Score.model_version), conn)
            sig = pd.read_sql(select(db.Signal), conn)
        if "model_artifact" not in info:
            raise NotReady("Analytics have not been run. Run `python -m undercurrent bootstrap`.")
        panel_path = s.artifact_dir / "panel.pkl"
        digest = hashlib.sha256(panel_path.read_bytes()).hexdigest()
        if digest != info.get("panel_sha256"):
            raise NotReady("Panel artifact checksum mismatch; re-run analytics.")
        self.panel: pd.DataFrame = pd.read_pickle(panel_path)  # noqa: S301 - integrity verified above (own artifact)
        eff_path = s.artifact_dir / "panel_effective.pkl"
        self.panel_effective = self.panel
        if eff_path.exists() and hashlib.sha256(eff_path.read_bytes()).hexdigest() == info.get("panel_effective_sha256"):
            self.panel_effective = pd.read_pickle(eff_path)  # noqa: S301 - integrity verified (own artifact)
        self.scores = sc.set_index(["group_id", "period"]).sort_index()
        art = Path(info["model_artifact"])
        if not art.exists():  # relocated data directory (desktop install, restore): resolve by file name
            art = s.artifact_dir / art.name
        self.prod = joblib.load(art)
        self.model_version = info.get("model_version", "")
        recon = json.loads((s.artifact_dir / "reconciliation.json").read_text(encoding="utf-8"))
        self.recon = {(int(k.split("|")[0]), k.split("|")[1]): v for k, v in recon.items()}
        self.layout = json.loads((s.artifact_dir / "layout.json").read_text(encoding="utf-8"))
        self.evaluation = json.loads((s.artifact_dir / "evaluation.json").read_text(encoding="utf-8"))
        self.frozen: dict | None = None  # PDs of the evaluation model, trained only on earlier data; absent in data sets built before v0.4
        frozen_path = s.artifact_dir / "eval_scores.json"
        if frozen_path.exists():
            f = json.loads(frozen_path.read_text(encoding="utf-8"))
            if f.get("model_version") == self.model_version:
                f["scores"] = {(int(k.split("|")[0]), k.split("|")[1]): v for k, v in f["scores"].items()}
                self.frozen = f
        self.signals_df = sig
        self.mframe = model_frame(self.panel)
        self._derive()
        self.loaded = True
        log.info("State loaded: %d groups, %d exposures, as of %s", len(self.book.groups), len(self.exposures), self.book.as_of)

    def _derive(self) -> None:
        b = self.book
        self._history: dict[str, pd.DataFrame] = {}
        self._net: dict | None = None
        self._loss: dict | None = None
        self.ledger = expo.exposure_ledger(b)
        self.exposures = expo.current_exposures(b, lines=self.ledger)
        self.cgroups = expo.connected_groups(b, self.exposures)
        self.cg_by_member = {m: g for g in self.cgroups for m in g["members"]}
        self.concentrations = expo.concentrations(b, self.exposures)
        asof = b.as_of
        self.pd_asof = self.scores.xs(asof, level=1)["pd_12m"] if asof in self.scores.index.get_level_values(1) else pd.Series(dtype=float)
        self.summary = expo.summary(b, self.exposures, self.pd_asof.to_frame(), lines=self.ledger)
        sig_now = self.signals_df[self.signals_df["period"] == asof]
        if b.merges:  # alerts raised on a merged group belong to the surviving group
            sig_now = sig_now.assign(group_id=sig_now["group_id"].map(lambda g: b.merges.get(int(g), int(g)))).sort_values("severity").drop_duplicates(["group_id", "code"])
        rel = (self.evaluation.get("alert_backtest") or {}).get("by_code", {})
        self.signals_asof = [dict(x, reliability=signal_reliability(rel.get(x["code"]))) for x in sig_now.to_dict("records") if int(x["group_id"]) in b.groups.index]
        self.queue = priority_queue(self.signals_asof, self.exposures[self.exposures["status"] != "default"], self.pd_asof, asof)
        self.queue_by_group = {q["group_id"]: q for q in self.queue}
        self.G = build_graph(b, self.exposures, self.pd_asof)
        self.centrality = centrality(self.G)
        self.reconciliation = expo.book_reconciliation(b, self.exposures, lines=self.ledger)
        self._rel = None

    def relationships(self) -> list[dict]:
        if getattr(self, "_rel", None) is None:
            from ..services.relationships import build_registry
            with db.session_scope() as s:
                aliases = {a.id: dict(status=a.status, confidence=a.confidence, raw_name=a.raw_name)
                           for a in s.execute(select(db.Alias)).scalars()}
                stated = list(s.execute(select(db.RelationshipRecord)).scalars())
            self._rel = build_registry(self.book, aliases, self.cgroups, stated)
        return self._rel

    def exposures_at(self, period: str) -> pd.DataFrame:
        """Exposure by obligor at an earlier period end, from the same ledger rules (computed once, then kept)."""
        if period == self.as_of:
            return self.exposures
        if period not in self._history:
            self._history[period] = expo.current_exposures(self.book, period)
        return self._history[period]

    def portfolio_history(self, n: int = 12) -> list[dict]:
        """Book trend. Every point uses the same exposure rules as the headline figures."""
        out, prev = [], None
        for p in [shift_period(self.as_of, -k) for k in range(n - 1, -1, -1)]:
            if p not in self.book.periods:
                continue
            e = self.exposures_at(p)
            tot = e["total_ead"]
            cur = set(int(x) for x in tot.index)
            pdp = self.scores.xs(p, level=1)["pd_12m"] if p in self.scores.index.get_level_values(1) else pd.Series(dtype=float)
            common = tot.index.intersection(pdp.index)
            out.append(dict(period=p, direct_ead=float(e["direct_ead"].sum()), lt_ead=float(e["lt_ead"].sum()), loan_ead=float(e["loan_ead"].sum()),
                            other_direct_ead=float((e["direct_ead"] - e["loan_ead"]).sum()), total_ead=float(tot.sum()), obligors=len(cur),
                            new_obligors=len(cur - prev) if prev is not None else None, exited_obligors=len(prev - cur) if prev is not None else None,
                            ewpd=float((tot[common] * pdp[common]).sum() / tot[common].sum()) if tot[common].sum() else None,
                            top10_share=float(tot.sort_values(ascending=False).head(10).sum() / tot.sum()) if tot.sum() else None))
            prev = cur
        return out

    def group_exposure_history(self, gid: int, n: int = 20) -> list[dict]:
        out = []
        for p in [shift_period(self.as_of, -k) for k in range(n - 1, -1, -1)]:
            if p not in self.book.periods:
                continue
            e = self.exposures_at(p)
            r = e.loc[gid] if gid in e.index else None
            out.append(dict(period=p, direct_ead=float(r["direct_ead"]) if r is not None else 0.0, lt_ead=float(r["lt_ead"]) if r is not None else 0.0))
        return out

    def network(self) -> dict:
        if self._net is None:
            self._net = network_analytics(self.book, self.G, self.exposures, self.pd_asof)
        return self._net

    @property
    def engine_outdated(self) -> bool:
        """True if the stored results come from an earlier version of the calculations, for example after an upgrade from v0.2."""
        return ((self.evaluation.get("portfolio_baseline") or {}).get("params") or {}).get("engine_version") != ENGINE_VERSION

    @property
    def analytics_stale(self) -> bool:
        """True if the stored PDs, alerts and losses describe an earlier book or come from an earlier version of the calculations."""
        return self.info.get("analytics_stale") == "true" or self.engine_outdated

    def loss_baseline(self) -> dict:
        """Simulated losses of the book as it stands now.

        The analytics run stores this result. Once a name decision, merge, upload or import has changed the book, the stored
        result describes an earlier book, so it is simulated again with the same seed and settings and kept until the next change.
        """
        with self.lock:
            if self._loss is None:
                self._loss = simulate(self.book, self.exposures, self.pd_asof) if self.analytics_stale else self.evaluation["portfolio_baseline"]
            return self._loss

    def invalidate(self) -> None:
        with self.lock:
            self.loaded = False

    def refresh_exposures(self) -> None:
        """Recompute exposure-derived views after an entity-resolution or data edit (no model retraining)."""
        with self.lock:
            with db.get_engine().connect() as conn:
                self.book = load_book(conn)
                self.info = dict(conn.execute(select(db.SchemaInfo.key, db.SchemaInfo.value)).all())
            self._derive()

    # ------------------------------------------------------------------ helpers
    @property
    def as_of(self) -> str:
        return self.book.as_of

    def sector_name(self, code: str | None) -> str:
        return SECTORS.get(code or "", "Unclassified")

    def entity_name(self, eid) -> str | None:
        if eid is None or (isinstance(eid, float) and np.isnan(eid)):
            return None
        eid = int(eid)
        return str(self.book.entities.at[eid, "name"]) if eid in self.book.entities.index else None

    def group_card(self, gid: int) -> dict:
        g = self.book.groups.loc[gid]
        e = self.exposures.loc[gid] if gid in self.exposures.index else None
        q = self.queue_by_group.get(gid)
        return dict(group_id=int(gid), name=g["name"], sector=g["sector"], sector_name=self.sector_name(g["sector"]), country=g["country"],
                    sponsor=self.entity_name(g["sponsor_id"]), status=g["status"], default_period=g["default_period"],
                    pd_12m=float(self.pd_asof.get(gid)) if gid in self.pd_asof.index else None,
                    direct_ead=float(e["direct_ead"]) if e is not None else 0.0, lt_ead=float(e["lt_ead"]) if e is not None else 0.0,
                    total_ead=float(e["total_ead"]) if e is not None else 0.0, priority=q["priority"] if q else None,
                    rank=q["rank"] if q else None, bank_direct=bool(g["bank_direct"]), lookthrough=bool(g["lookthrough"]))

    def metric(self, gid: int, period: str, col: str):
        key = (gid, period)
        if key not in self.panel.index or col not in self.panel.columns:
            return None
        v = self.panel.at[key, col]
        try:
            v = float(v)
        except (TypeError, ValueError):
            return v
        return None if np.isnan(v) else v

    # ------------------------------------------------------------------ dossier
    def group_profile(self, gid: int) -> dict:
        b = self.book
        if gid not in b.groups.index:
            raise KeyError(gid)
        g = b.groups.loc[gid]
        asof = self.as_of
        ents = b.entities[b.entities["group_id"] == gid]
        legal = [dict(entity_id=int(i), ref=e["ref"], name=e["name"], legal_form=e["legal_form"], kind=e["kind"], country=e["country"],
                      city=e["city"], parent_id=int(e["parent_id"]) if pd.notna(e["parent_id"]) else None,
                      ownership_pct=e["ownership_pct"] if pd.notna(e["ownership_pct"]) else None) for i, e in ents.iterrows()]
        fac = b.facilities[(b.facilities["group_id"] == gid) & b.facilities["is_ours"]]
        bal = b.balances[(b.balances["facility_id"].isin(fac.index)) & (b.balances["period"] == asof)].set_index("facility_id")
        facilities = []
        for fid, f in fac.iterrows():
            bb = bal.loc[fid] if fid in bal.index else None
            facilities.append(dict(facility_id=int(fid), ref=f["facility_ref"], type=f["facility_type"], seniority=f["seniority"],
                                   collateral=f["collateral"], borrower=self.entity_name(f["borrower_entity_id"]),
                                   commitment=float(bb["commitment"]) if bb is not None else None, drawn=float(bb["drawn"]) if bb is not None else None,
                                   status=bb["status"] if bb is not None else "closed", spread_bps=f["spread_bps"], maturity=f["maturity"],
                                   covenants=f["covenants"], our_share=(f["attributes"] or {}).get("our_share"),
                                   syndicate=(f["attributes"] or {}).get("syndicate", []), internal_grade=int(bb["internal_grade"]) if (bb is not None and pd.notna(bb["internal_grade"])) else None))
        e = self.exposures.loc[gid] if gid in self.exposures.index else None
        exposure = None
        if e is not None:
            exposure = dict({k: float(e[k]) for k in ("loan_ead", "securities_ead", "contingent_ead", "derivative_ead", "ff_ead", "fi_ead", "gross", "contingent", "secured", "unsecured",
                                                      "unvalued", "guaranteed", "guarantees_given", "net", "lex_ead")},
                            direct_ead=float(e["direct_ead"]), direct_drawn=float(e["direct_drawn"]), direct_commitment=float(e["direct_commitment"]),
                            lt_ead=float(e["lt_ead"]), lt_par=float(e["lt_par"]), total_ead=float(e["total_ead"]), lgd=float(e["lgd"]),
                            funds=e["funds"], multiple_of_direct=float(e["total_ead"] / e["direct_ead"]) if e["direct_ead"] > 0 else None)
        cg = self.cg_by_member.get(gid)
        if cg:
            cg = dict(cg, links=[dict(lk, supplier_name=b.group_name(lk["supplier"]), customer_name=b.group_name(lk["customer"])) for lk in cg["links"]],
                      member_names=[b.group_name(m) for m in cg["members"]])
        # model
        pd_hist = []
        if gid in self.scores.index.get_level_values(0):
            sub = self.scores.loc[gid]
            pd_hist = [dict(period=p, pd_12m=float(r["pd_12m"]), anomaly=float(r["anomaly_score"]) if pd.notna(r["anomaly_score"]) else None) for p, r in sub.iterrows()]
        key = (gid, asof)
        sc = self.scores.loc[key] if key in self.scores.index else None
        prev_key = (gid, shift_period(asof, -4))
        model = None
        if sc is not None:
            model = dict(version=sc["model_version"], pd_12m=float(sc["pd_12m"]), pd_term=sc["pd_term"], drivers=sc["drivers"],
                         pd_12m_4q_ago=float(self.scores.at[prev_key, "pd_12m"]) if prev_key in self.scores.index else None,
                         anomaly_score=float(sc["anomaly_score"]) if pd.notna(sc["anomaly_score"]) else None,
                         anomaly_drivers=sc["anomaly_drivers"], rank=self.queue_by_group.get(gid, {}).get("rank"),
                         percentile=float((self.pd_asof < sc["pd_12m"]).mean()) if len(self.pd_asof) else None)
        sigs = [s for s in self.signals_asof if s["group_id"] == gid]
        hist = self.signals_df[self.signals_df["group_id"] == gid]
        first_seen = {}
        for code, sub in hist.groupby("code"):
            # first period of the *current* uninterrupted run of this signal
            periods = sorted(sub["period"].unique())
            run_start = periods[-1]
            for p in reversed(periods[:-1]):
                if shift_period(p, 1) == run_start:
                    run_start = p
                else:
                    break
            first_seen[code] = run_start
        for s in sigs:
            s["since"] = first_seen.get(s["code"], asof)
            s.update({k: v for k, v in describe(s["code"]).items() if k in ("why", "next", "basis", "rule", "uncertainty")})
        timeline = hist.groupby("period")["severity"].apply(lambda x: dict(critical=int((x == "critical").sum()), high=int((x == "high").sum()),
                                                                             watch=int((x == "watch").sum()))).unstack(fill_value=0).reset_index().to_dict("records") if len(hist) else []
        events = b.events[b.events["group_id"] == gid].sort_values("period")
        ev = [dict(id=int(r["id"]), period=r["period"], date=r["event_date"], type=r["event_type"], description=r["description"], source=r["source"],
                   source_document_id=int(r["source_document_id"]) if pd.notna(r["source_document_id"]) else None) for _, r in events.iterrows()]
        claims = b.claims[b.claims["group_id"] == gid]
        cl = [dict(id=int(r["id"]), filing_no=r["filing_no"], debtor=self.entity_name(r["debtor_entity_id"]), secured_party=self.entity_name(r["secured_party_entity_id"]) or r["secured_party_raw"],
                   party_kind=b.entities.at[int(r["secured_party_entity_id"]), "kind"] if pd.notna(r["secured_party_entity_id"]) else None,
                   collateral=r["collateral"], filed=r["filed_date"]) for _, r in claims.iterrows()]
        sched = b.schedules[(b.schedules["group_id"] == gid)]
        last_sched_p = sched["period"].max() if len(sched) else None
        sched_lines = [dict(instrument=r["instrument"], lender_or_agent=r["lender_or_agent"], borrower_entity=r["borrower_entity"], outstanding=float(r["outstanding"]))
                       for _, r in sched[sched["period"] == last_sched_p].iterrows()] if last_sched_p else []
        tl = b.trade
        customers, suppliers = [], []
        for _, r in tl[tl["supplier_group_id"] == gid].iterrows():
            if pd.notna(r["customer_group_id"]):
                c = int(r["customer_group_id"])
                customers.append(dict(self.group_card(c), share=float(r["share"]), confidence=r["confidence"]))
        for _, r in tl[tl["customer_group_id"] == gid].iterrows():
            if pd.notna(r["supplier_group_id"]):
                sgid = int(r["supplier_group_id"])
                suppliers.append(dict(self.group_card(sgid), share=float(r["share"]), confidence=r["confidence"]))
        latest = {c: self.metric(gid, asof, c) for c in RATIO_SERIES}
        prev = {c: self.metric(gid, shift_period(asof, -4), c) for c in RATIO_SERIES}
        info_basis = dict(reported_period=self.metric(gid, asof, "reported_period"), reported_at=self.metric(gid, asof, "reported_at"),
                          info_age_q=self.metric(gid, asof, "info_age_q"), knowledge_date=b.knowledge_date)
        with db.session_scope() as s:
            issues = [dict(id=i.id, period=i.period, severity=i.severity, type=i.issue_type, item=i.item, detail=i.detail, status=i.status)
                      for i in s.execute(select(db.DataIssue).where(db.DataIssue.group_id == gid).order_by(db.DataIssue.period.desc())).scalars()]
            cases = [dict(id=c.id, title=c.title, status=c.status, created_at=c.created_at.isoformat(), created_by=c.created_by)
                     for c in s.execute(select(db.Case).where(db.Case.group_id == gid).order_by(db.Case.id.desc())).scalars()]
        cent = self.centrality.get(f"G{gid}", {})
        return dict(
            card=self.group_card(gid), as_of=asof, sector_name=self.sector_name(g["sector"]), country_name=COUNTRY_NAMES.get(g["country"], g["country"]),
            obligor_ids=g["obligor_ids"], legal_entities=legal, facilities=facilities, exposure=exposure,
            connected_group=cg, model=model, pd_history=pd_hist, signals=sigs, signal_timeline=timeline, events=ev,
            claims=cl, debt_schedule=dict(period=last_sched_p, lines=sched_lines),
            reconciliation=self.recon.get((gid, info_basis["reported_period"])) if info_basis.get("reported_period") else self.recon.get(key),
            customers=customers, suppliers=suppliers, latest=latest, year_ago=prev, info_basis=info_basis, data_issues=issues[:50], cases=cases,
            centrality=cent, queue=self.queue_by_group.get(gid), tier1_capital=b.tier1_capital,
            data_basis="borrower package" if latest.get("ltm_revenue") is not None else ("fund look-through" if gid in self.exposures.index and self.exposures.at[gid, "lt_ead"] > 0 else "none"),
        )

    def financials(self, gid: int) -> dict:
        b = self.book
        st = b.statements[b.statements["group_id"] == gid].sort_values("period")
        items = db.FIN_ITEMS
        periods = st["period"].tolist()
        table = {it: [None if pd.isna(v) else float(v) for v in st[it].tolist()] if it in st else [None] * len(periods) for it in items}
        quality = st["quality_status"].tolist() if len(st) else []
        docs = st["source_document_id"].tolist() if len(st) else []
        ratios = {}
        pe = self.panel_effective  # statement-period history (effective time)
        if gid in pe.index.get_level_values(0):
            sub = pe.loc[gid]
            for c in RATIO_SERIES:
                if c in sub.columns:
                    ratios[c] = [dict(period=p, value=None if pd.isna(v) else float(v)) for p, v in sub[c].items()]
        hist = self.group_exposure_history(gid, 24)
        ratios["lt_ead"] = [dict(period=h["period"], value=h["lt_ead"]) for h in hist]
        ratios["direct_ead"] = [dict(period=h["period"], value=h["direct_ead"]) for h in hist]
        holdings = b.holdings[b.holdings["group_id"] == gid]
        marks = {}
        for (fid, inst), sub in holdings.groupby(["fund_entity_id", "instrument"]):
            marks[f"{self.entity_name(fid)} · {inst}"] = [dict(period=r["period"], mark=float(r["mark"]), par=float(r["par"])) for _, r in sub.sort_values("period").iterrows()]
        mapping = None
        with db.session_scope() as s:
            row = s.execute(select(db.FinancialStatement).where(db.FinancialStatement.group_id == gid).order_by(db.FinancialStatement.period.desc()).limit(1)).scalar_one_or_none()
            if row is not None:
                mapping = dict(period=row.period, unit=row.unit_reported, items=row.mapping.get("items", []))
        return dict(group_id=gid, periods=periods, items=items, table=table, quality=quality, source_documents=docs, ratios=ratios,
                    marks=marks, latest_mapping=mapping, feature_labels=FEATURE_LABELS)

    def ego_graph(self, gid: int, depth: int = 2) -> dict:
        nodes, edges = ego(self.G, f"G{gid}", depth=depth)
        return self._graph_payload(nodes, edges, center=f"G{gid}")

    def book_graph(self) -> dict:
        nodes = [n for n in self.G.nodes if n in self.layout]
        keep = set(nodes)
        edges = [(u, v, d) for u, v, d in self.G.edges(data=True) if u in keep and v in keep and d.get("type") not in ("claims", "guarantees")]
        return self._graph_payload(nodes, edges, center=None)

    def _graph_payload(self, nodes: list[str], edges: list, center: str | None) -> dict:
        out_nodes = []
        crit = {s["group_id"] for s in self.signals_asof if s["severity"] == "critical"}
        for n in nodes:
            d = dict(self.G.nodes[n])
            gid = d.get("group_id")
            x, y = self.layout.get(n, (None, None))
            out_nodes.append(dict(id=n, kind=d.get("kind"), label=d.get("label"), group_id=gid, sector=d.get("sector"),
                                  pd=d.get("pd") if d.get("pd") is not None and not (isinstance(d.get("pd"), float) and np.isnan(d.get("pd"))) else None,
                                  total_ead=d.get("total_ead"), direct_ead=d.get("direct_ead"), lt_ead=d.get("lt_ead"), status=d.get("status"),
                                  in_book=d.get("in_book"), critical=gid in crit if gid is not None else False, x=x, y=y,
                                  connected_group=self.cg_by_member.get(gid, {}).get("lead_group_id") if gid is not None else None))
        out_edges = [dict(source=u, target=v, type=d.get("type"), weight=d.get("weight"), lt_ead=d.get("lt_ead"), mark=d.get("mark"),
                          collateral=d.get("collateral"), instruments=d.get("instruments")) for u, v, d in edges]
        return dict(center=center, nodes=out_nodes, edges=out_edges)

    def contagion(self, gids: list[int], severity: float, kappa: float) -> dict:
        return debtrank(self.book, self.exposures, gids, severity=severity, kappa=kappa)

    def asof_rows(self) -> pd.DataFrame:
        return self.mframe[self.mframe.index.get_level_values(1) == self.as_of]

    def search(self, q: str, limit: int = 12) -> list[dict]:
        from rapidfuzz import fuzz, process, utils
        names = {gid: str(n) for gid, n in self.book.groups["name"].items()}
        ent_names = {int(i): (str(e["name"]), int(e["group_id"])) for i, e in self.book.entities.iterrows() if pd.notna(e["group_id"])}
        res = process.extract(q, names, scorer=fuzz.WRatio, processor=utils.default_process, limit=limit)
        out, seen = [], set()
        for name, score, gid in res:
            if score < 55:
                continue
            seen.add(gid)
            out.append(dict(self.group_card(int(gid)), score=round(score), match=name, kind="group"))
        res2 = process.extract(q, {k: v[0] for k, v in ent_names.items()}, scorer=fuzz.WRatio, processor=utils.default_process, limit=limit)
        for name, score, eid in res2:
            gid = ent_names[eid][1]
            if score >= 70 and gid not in seen:
                seen.add(gid)
                out.append(dict(self.group_card(gid), score=round(score), match=name, kind="legal_entity"))
        out.sort(key=lambda r: (-r["score"], -(r["total_ead"] or 0)))
        return out[:limit]


def signal_reliability(r: dict | None) -> dict | None:
    """How this alert performed on unseen quarters, in the form shown next to it."""
    if not r:
        return None
    return dict(verdict=r["verdict"], target=r["target"], precision=r["precision"], precision_ci=r["precision_ci"], recall=r["recall"], alerts=r["alerts"], companies=r["companies"],
                lift=r["lift"], median_lead_quarters=r["lead_time"]["median_quarters"], against_planted_cases=r.get("against_planted_cases"), basis="backtest on synthetic data, unseen quarters")


_state: AppState | None = None


def get_state_singleton(settings: Settings) -> AppState:
    global _state
    if _state is None:
        _state = AppState(settings)
    return _state


def reset_state() -> None:
    global _state
    _state = None
