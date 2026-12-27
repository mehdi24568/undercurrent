"""Source and connector registry: where data comes from, how fresh it is, and under what terms.

Connectors are the integration seam for market, event and disclosure data. One external connector is
implemented: read-only observation of public Ethereum contracts, used only when a person asks for it. The others are
listed as *not configured* with what they would need. Nothing fetches data on its own, and no source is presented as
real-time.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import db

SOURCE_META = {
    "registry": dict(label="Corporate registry", kind="file", licence="Synthetic (demo). Real registries: public record, terms vary by jurisdiction.", cadence="event-driven"),
    "reference": dict(label="Reference lists (sponsors, lenders)", kind="file", licence="Synthetic (demo)", cadence="ad hoc"),
    "macro": dict(label="Macro series (stylised)", kind="file", licence="Synthetic path, not real observations", cadence="quarterly"),
    "loan_system": dict(label="Loan system extract", kind="file", licence="Internal system of record", cadence="quarterly extract"),
    "fund_reports": dict(label="Fund look-through reports", kind="file", licence="Confidential, from financed funds", cadence="quarterly, ~30–45 days after quarter end"),
    "collateral_registry": dict(label="Collateral registry filings", kind="file", licence="Public record (synthetic in demo)", cadence="event-driven"),
    "borrower_reporting": dict(label="Borrower reporting packages", kind="file", licence="Confidential, under credit agreements", cadence="quarterly, due ~45 days after quarter end"),
    "trade": dict(label="Supply-chain dependency data", kind="file", licence="Third-party vendor estimate (synthetic in demo)", cadence="annual snapshot"),
    "market": dict(label="Closing FX rates", kind="file", licence="Synthetic path, not real observations", cadence="quarterly"),
    "treasury": dict(label="Treasury bond holdings", kind="file", licence="Internal system of record", cadence="quarterly extract"),
    "trade_finance": dict(label="Letters of credit and guarantees issued", kind="file", licence="Internal system of record", cadence="quarterly extract"),
    "derivatives": dict(label="Derivative netting sets", kind="file", licence="Internal system of record", cadence="quarterly extract"),
    "guarantees": dict(label="Guarantees received", kind="file", licence="Internal legal records", cadence="event-driven"),
    "collateral": dict(label="Collateral valuations", kind="file", licence="Internal collateral records", cadence="as revalued"),
    "digital_assets": dict(label="Digital-asset book and relationships", kind="file", licence="Synthetic (demo). Fictional issuers, addresses and protocols", cadence="quarterly extract"),
    "events": dict(label="Credit events log", kind="file", licence="Internal servicing + public notices", cadence="event-driven"),
}

CONNECTORS = [
    dict(key="ethereum_rpc", label="Public Ethereum contracts (read-only)", status="available on request",
         needs="Network access. Runs only when a user asks for a new reading on the Cross-market page. The node address can be changed or live reads switched off.",
         licence="Public ledger data. The default node's terms allow automated and production use, not resale of the data feed."),
    dict(key="sec_edgar", label="SEC EDGAR company facts (XBRL)", status="not configured",
         needs="A declared User-Agent (SEC_USER_AGENT) and network access; ≤ 10 requests/s. Covers US public filers only.",
         licence="Public domain (US government data)"),
    dict(key="market_data", label="Market prices and spreads", status="not configured",
         needs="A licensed market-data feed and credentials. No feed is bundled.", licence="Vendor licence required"),
    dict(key="news_events", label="Company announcements and news", status="not configured",
         needs="A licensed news or filings API; events would be attributed to source with timestamps.", licence="Vendor licence required"),
    dict(key="lien_search", label="Lien-search API", status="not configured",
         needs="A registry search provider account.", licence="Per-search fees typical"),
]


def registry(s: Session, state) -> dict:
    docs = s.execute(select(db.SourceDocument).order_by(db.SourceDocument.id)).scalars().all()
    b = state.book
    fresh = {
        "borrower_reporting": b.statements["received_date"].dropna().max() if "received_date" in b.statements.columns and len(b.statements) else None,
        "fund_reports": b.holdings["report_date"].dropna().max() if "report_date" in b.holdings.columns and len(b.holdings) else None,
        "collateral_registry": b.claims["filed_date"].max() if len(b.claims) else None,
        "events": b.events["event_date"].max() if len(b.events) else None,
        "loan_system": b.balances["period"].max() if len(b.balances) else None,
        "trade": b.trade["as_of"].dropna().max() if "as_of" in b.trade.columns and b.trade["as_of"].notna().any() else None,
    }
    out = []
    for d in docs:
        # source families are folders of the raw extract; the stored path may have the data folder in front
        folder = next((x for x in d.path.replace("\\", "/").split("/") if x in SOURCE_META), None)
        top = "import" if d.source_type.startswith("import:") else folder or d.source_type
        meta = SOURCE_META.get(top, dict(label=d.source_type, kind="import" if d.source_type.startswith("import:") else "file",
                                         licence="As provided by the importing user", cadence="ad hoc"))
        out.append(dict(id=d.id, type=d.source_type, label=meta["label"], kind=meta["kind"], path=d.path, rows=d.rows, sha256=d.sha256,
                        synthetic=d.synthetic, ingested_at=d.ingested_at.isoformat(), licence=meta["licence"], cadence=meta["cadence"],
                        latest_record=str(fresh.get(top)) if fresh.get(top) is not None else None, description=d.description))
    uploads = s.execute(select(func.count()).select_from(db.Upload).where(db.Upload.status == "committed")).scalar_one()
    last = s.execute(select(func.max(db.ChainObservation.observed_at)).where(db.ChainObservation.mode == "live")).scalar_one_or_none()
    connectors = [dict(c, last_used=last.isoformat() if last and c["key"] == "ethereum_rpc" else None) for c in CONNECTORS]
    return dict(sources=out, connectors=connectors, knowledge_date=b.knowledge_date, as_of=b.as_of, committed_uploads=int(uploads),
                note="Freshness is the latest recorded date in each source. The platform analyses imported data; it does not stream live feeds.")
