"""Answers for the real-data workspace, computed from stored records.

Every figure leaves here as an object that carries its own evidence: what kind of statement it is, how it was obtained,
from which filing, and what went into it. The interface shows the number and keeps the rest one click away.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime
from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import reading as rd
from .ingest import Profile, profile_of, stale_after
from .sec import CATALOGUE, README, covers, order
from .store import (
    Artifact,
    Candidate,
    Check,
    Fact,
    Filer,
    Filing,
    Issuer,
    Position,
    RawRow,
    Refresh,
    SourceColumn,
)

REPORTED, NORMALIZED, CALCULATED, INFERRED, MODELLED, UNAVAILABLE = "reported", "normalized", "calculated", "inferred", "modelled", "unavailable"


class NotFound(Exception):
    pass


def fig(value, unit: str, kind: str, label: str, how: str = "", *, filing: Filing | None = None, inputs: list | None = None, source: str = "", note: str = "") -> dict:
    if value is None:
        kind = UNAVAILABLE
    return dict(value=value, unit=unit, kind=kind, label=label, how=how, source=source, note=note, inputs=inputs or [],
                filing=None if filing is None else dict(accession=filing.accession, form=filing.form, period=filing.period, url=filing.url, available=_z(filing.available)))


def _z(d: datetime | None) -> str | None:
    return None if d is None else d.isoformat() + "Z"


def total(ps, attr: str = "fair_value") -> float:
    return sum(getattr(p, attr) for p in ps if getattr(p, attr) is not None)


def _add_months(d: str, n: int) -> str:
    y, m, day = map(int, d.split("-"))
    k = y * 12 + m - 1 + n
    y2, m2 = divmod(k, 12)
    last = [31, 29 if y2 % 4 == 0 and (y2 % 100 or y2 % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m2]
    return f"{y2:04d}-{m2 + 1:02d}-{min(day, last):02d}"


class Report:
    """One filing with its positions, and the names needed to read it."""

    def __init__(self, s: Session, filing: Filing, profile: Profile, names: dict[str, str]):
        self.s, self.filing, self.profile, self.names = s, filing, profile, names
        ps = s.execute(select(Position).where(Position.accession == filing.accession, Position.current, Position.schedule != "repeat")).scalars().all()
        self.own = [p for p in ps if p.schedule == "own"]
        self.jv = [p for p in ps if p.schedule == "venture"]
        self.own_direct = [p for p in self.own if p.kind != "venture"]
        self.stake = [p for p in self.own if p.kind == "venture"]
        self.facts = {f.concept: f.value for f in s.execute(select(Fact).where(Fact.accession == filing.accession, Fact.as_of == filing.period, Fact.dimension == "")).scalars()}
        self.nav = self.facts.get("StockholdersEquity", self.facts.get("AssetsNet"))
        self.stake_value, self.jv_value = total(self.stake), total(self.jv)
        own = s.execute(select(Fact).where(Fact.accession == filing.accession, Fact.concept == "EquityMethodInvestmentOwnershipPercentage")).scalars().all()
        mine = [f for f in own if f.as_of == filing.period and f.value > 0.5]
        self.ownership = mine[0] if mine else None
        self._issuers: list[dict] | None = None

    @property
    def share(self) -> float | None:
        """The lender's invested amount in its joint venture for each dollar of the venture's loans."""
        return self.stake_value / self.jv_value if self.jv_value else None

    def through(self, p: Position) -> float | None:
        return None if p.fair_value is None or self.share is None else p.fair_value * self.share

    def name(self, key: str | None) -> str:
        return self.names.get(key or "", "Company not named")

    def issuers(self) -> list[dict]:
        """Read only; computed once for each report."""
        if self._issuers is None:
            self._issuers = self._add_up()
        return self._issuers

    def _add_up(self) -> list[dict]:
        """Each company once, with what is held directly and what is held through the venture. The venture itself is
        replaced by its borrowers, so the amounts add up to total investments and nothing is counted twice."""
        g: dict[str, dict] = {}
        for p in self.own_direct:
            e = g.setdefault(p.issuer_key or p.identifier, self._blank(p))
            e["direct"] += p.fair_value or 0.0
            e["cost"] += p.cost or 0.0
            e["positions"] += 1
            e["kinds"].add(p.kind)
            e["priced"] += p.fair_value is not None
            if p.fair_value is not None and p.cost:
                e["mv"] += p.fair_value
                e["mc"] += p.cost
        for p in self.jv:
            e = g.setdefault(p.issuer_key or p.identifier, self._blank(p))
            e["through"] += self.through(p) or 0.0
            e["venture_total"] += p.fair_value or 0.0
            e["venture_positions"] += 1
            if p.fair_value is not None and p.cost:
                e["mv"] += p.fair_value
                e["mc"] += p.cost
        out = []
        for e in g.values():
            e["total"] = e["direct"] + e["through"]
            e["mark"] = e["mv"] / e["mc"] if e["mc"] else None
            e["pct_net_assets"] = e["total"] / self.nav if self.nav else None
            e["kinds"] = sorted(e["kinds"])
            out.append(e)
        out.sort(key=lambda e: (-e["total"], e["name"]))
        return out

    def _blank(self, p: Position) -> dict:
        return dict(key=p.issuer_key or p.identifier, name=self.name(p.issuer_key), industry=p.industry, direct=0.0, through=0.0, cost=0.0, positions=0, venture_total=0.0,
                    venture_positions=0, kinds=set(), priced=0, mv=0.0, mc=0.0)


class Reader:
    """Everything the interface asks, for one filer, as it was known at a chosen moment."""

    def __init__(self, s: Session, known: str | None = None):
        self.s, self.filer = s, s.execute(select(Filer)).scalars().first()
        if self.filer is None:
            raise NotFound("This portfolio holds no records")
        self.cik = cik = self.filer.cik
        self.profile, self.is_file = profile_of(s, cik), (self.filer.detail or {}).get("doc") == "file"
        self.doc, self.short = self.profile.doc, self.profile.short
        self.names = {i.key: i.name for i in s.execute(select(Issuer).where(Issuer.cik == cik)).scalars()}
        self.filings = list(s.execute(select(Filing).where(Filing.cik == cik).order_by(Filing.available, Filing.accession)).scalars())
        self.known = known
        self.currency = (self.filer.detail or {}).get("currency", "USD")
        limit = datetime.fromisoformat(f"{known}T23:59:59") if known else None
        self.visible = [f for f in self.filings if limit is None or f.available <= limit]
        self._reports: dict[str, Report] = {}

    # ------------------------------------------------------------------ choosing a report
    def versions(self, period: str) -> list[Filing]:
        return [f for f in self.visible if f.period == period]

    def periods(self) -> list[str]:
        return sorted({f.period for f in self.visible})

    def report(self, period: str | None = None, accession: str | None = None) -> Report:
        if accession:
            f = next((x for x in self.visible if x.accession == accession), None)
        else:
            ps = self.periods()
            if not ps:
                raise NotFound(f"Nothing about this company had been published by {self.known}")
            v = self.versions(period or ps[-1])
            f = v[-1] if v else None
        if f is None:
            raise NotFound(f"No filing for {period or accession} was available" + (f" on {self.known}" if self.known else ""))
        return self._reports.setdefault(f.accession, Report(self.s, f, self.profile, self.names))

    def previous(self, period: str) -> Report | None:
        earlier = [p for p in self.periods() if p < period]
        return self.report(earlier[-1]) if earlier else None

    # ------------------------------------------------------------------ context for every page
    def context(self) -> dict:
        s = self.s
        if self.is_file:
            return self._file_context()
        last = s.execute(select(func.max(Artifact.retrieved_at)).where(Artifact.kind == "bdc_data_set")).scalar_one()
        sets = sorted(self.dataset_names(), key=order)
        by_text = sum(k.split(":", 1)[-1].startswith("name:") for k in self.names)
        runs = s.execute(select(Refresh).order_by(Refresh.id.desc()).limit(1)).scalar_one_or_none()
        lei = s.execute(select(Candidate).where(Candidate.issuer_key == f"filer:{self.cik}")).scalars().first()
        latest = self.filings[-1]
        return dict(
            kind="sec", doc="filing", currency="USD", studied=self.profile.studied, names_from="text" if by_text else "tags",
            filer=dict(cik=self.cik, name=self.filer.name, short=self.profile.short, tickers=self.filer.detail.get("tickers") or [], state=self.filer.detail.get("stateOfIncorporation"),
                       lei=lei.target if lei and lei.confirmed else None, lei_basis=lei.basis if lei else None, venture=self.profile.venture, venture_text=self.profile.venture_text),
            periods=[dict(period=p, versions=[self._filing(f) for f in self.versions(p)]) for p in reversed(self.periods())],
            latest=self._filing(latest), known=self.known, origin=s.execute(select(Artifact.origin).where(Artifact.id == latest.artifact_id)).scalar_one(),
            retrieved_at=_z(last), datasets=dict(count=len(sets), latest=sets[-1], covers=covers(sets[-1])), next_due=stale_after(latest.period),
            stale=stale_after(latest.period) < date.today().isoformat(),
            last_refresh=None if runs is None else dict(at=_z(runs.finished or runs.started), status=runs.status, message=runs.message))

    def dataset_names(self) -> set[str]:
        return set(self.s.execute(select(Artifact.name).where(Artifact.kind == "bdc_data_set")).scalars())

    def _file_context(self) -> dict:
        d, latest = self.filer.detail, self.filings[-1]
        files = self.s.execute(select(Artifact).where(Artifact.kind == "file").order_by(Artifact.id)).scalars().all()
        return dict(kind="file", doc="file", currency=self.currency, studied=False, names_from="column",
                    filer=dict(cik=self.cik, name=self.filer.name, short=self.short, tickers=[], state=None, lei=None, lei_basis=None, venture="", venture_text=""),
                    periods=[dict(period=p, versions=[self._filing(f) for f in self.versions(p)]) for p in reversed(self.periods())], latest=self._filing(latest), known=self.known, origin="file",
                    retrieved_at=_z(files[-1].retrieved_at), datasets=dict(count=len(files), latest=files[-1].name, covers="a file you imported"), next_due=None, stale=False, last_refresh=None, mapping=d.get("mapping"))

    def _filing(self, f: Filing) -> dict:
        return dict(accession=f.accession, form=f.form, period=f.period, fiscal=f.fiscal, filed=f.filed, accepted=_z(f.accepted), available=_z(f.available), available_basis=f.available_basis,
                    amends=f.amends, url=f.url)

    # ------------------------------------------------------------------ A. portfolio
    def portfolio(self, period: str | None = None) -> dict:
        r = self.report(period)
        f, prev = r.filing, self.previous(r.filing.period)
        iss = r.issuers()
        debt = [p for p in r.own_direct if p.kind in rd.DEBT]
        fv, cost = total(r.own), total(r.own, "cost")
        both = [e for e in iss if e["direct"] and e["through"]]
        top10 = sum(e["total"] for e in iss[:10])
        borrowed = r.facts.get("LongTermDebt")
        return dict(
            filing=self._filing(f), previous=None if prev is None else self._filing(prev.filing),
            reconciled=self._reconciled(f.accession),
            figures=dict(
                investments=self._reported_total(r, fv, "own_fair_value", "Investments at fair value", "InvestmentOwnedAtFairValue"),
                net_assets=fig(r.nav, "money", REPORTED, "Net assets", "Entered when the file was imported" if self.is_file else "Stockholders' equity in the balance sheet", filing=f, source="" if self.is_file else "EDGAR company facts: StockholdersEquity"),
                mark=fig(fv / cost if cost else None, "ratio", CALCULATED, "Fair value over cost", "Fair value of all own positions divided by their cost", filing=f,
                         inputs=[["Fair value", fv, "money"], ["Cost", cost, "money"]], note="" if self.is_file else "Fair values are the company's own estimates; most rest on inputs that cannot be observed in a market."),
                leverage=fig(borrowed / r.nav if borrowed and r.nav else None, "x", CALCULATED, "Borrowings over net assets", "Reported debt divided by net assets", filing=f,
                             inputs=[["Debt", borrowed, "money"], ["Net assets", r.nav, "money"]]),
                borrowers=fig(len(iss), "count", CALCULATED, "Companies behind the portfolio", "Distinct issuers held directly or through the joint venture; the venture itself is not counted" if r.jv else "Distinct companies in the schedule", filing=f)),
            findings=self._findings(r, prev, iss, debt, both, top10),
            top=[self._row(r, e) for e in iss[:12]], others=dict(count=max(len(iss) - 12, 0), total=sum(e["total"] for e in iss[12:])),
            mix=[dict(kind=k, label=rd.KINDS[k], value=total([p for p in r.own if p.kind == k]), count=sum(p.kind == k for p in r.own)) for k in rd.KINDS if any(p.kind == k for p in r.own)],
            maturity=self._maturity(r, debt), changes=self.changes(r.filing.period)["summary"] if prev else None,
            history=[dict(period=p, fair_value=total((x := self.report(p)).own), cost=total(x.own, "cost"), net_assets=x.nav) for p in self.periods()])

    def _reported_total(self, r: Report, value: float, code: str, label: str, concept: str) -> dict:
        c = self.s.execute(select(Check).where(Check.accession == r.filing.accession, Check.code == code)).scalar_one_or_none()
        ok = c is not None and c.status == "agrees"
        if concept not in r.facts:
            return fig(value, "money", CALCULATED, label, f"Sum of the {len(r.own)} positions. The {self.doc} gives no total to compare with." if c is None or c.reported is None else f"Sum of the {len(r.own)} positions.", filing=r.filing,
                       inputs=[["Sum of positions", value, "money"]])
        return fig(r.facts.get(concept, value), "money", REPORTED, label, f"Total stated in the filing. The {len(r.own)} positions of the schedule add up to "
                   + ("the same amount." if ok else f"{value:,.0f}, which differs."), filing=r.filing, source=f"EDGAR company facts: {concept}", inputs=[["Sum of positions", value, "money"]],
                   note="" if ok else (c.note if c else "This total has not been reconciled."))

    def _reconciled(self, accession: str) -> dict:
        cs = {c.code: c for c in self.s.execute(select(Check).where(Check.accession == accession)).scalars()}
        core = [cs[k] for k in ("own_fair_value", "own_cost", "venture_fair_value", "venture_cost") if k in cs and (cs[k].status != "not_reported" or k == "own_fair_value")]
        v, n = cs.get("own_fair_value"), cs.get("reading")
        gap = v.extracted - v.reported if v and v.reported is not None and v.extracted is not None else None
        return dict(ok=bool(core) and all(c.status == "agrees" for c in core), gap=gap, gap_share=gap / v.reported if gap is not None and v.reported else None, stated=v is not None and v.reported is not None, how=n.note if n else None, agree=sum(c.status == "agrees" for c in core), of=len(core),
                    open=[c.label for c in core if c.status != "agrees"], original=cs["original"].status if "original" in cs else "outstanding")

    def _row(self, r: Report, e: dict) -> dict:
        return {k: e[k] for k in ("key", "name", "industry", "direct", "through", "total", "mark", "pct_net_assets", "positions", "venture_positions", "kinds")}

    def _maturity(self, r: Report, debt: list[Position]) -> list[dict]:
        start, out = r.filing.period, []
        for i in range(6):
            lo, hi = _add_months(start, 12 * i), _add_months(start, 12 * (i + 1))
            ps = [p for p in debt if p.maturity and (lo < p.maturity <= hi if i else p.maturity <= hi)]
            out.append(dict(label=f"Within {i + 1} year{'s' if i else ''}" if i == 0 else f"Year {i + 1}", until=hi, value=total(ps), count=len(ps)))
        rest = [p for p in debt if p.maturity and p.maturity > _add_months(start, 72)]
        if rest:
            out.append(dict(label="Later", until=None, value=total(rest), count=len(rest)))
        none = [p for p in debt if not p.maturity]
        if none:
            out.append(dict(label="No date stated", until=None, value=total(none), count=len(none)))
        return out

    def _findings(self, r: Report, prev: Report | None, iss: list[dict], debt: list[Position], both: list[dict], top10: float) -> list[dict]:
        """Where to look first. Each statement is arithmetic on the filing, worded without judgement of credit quality."""
        f, fv, out = r.filing, total(r.own), []
        if not iss or not fv:
            return out
        firm = [e for e in iss if e["key"] in self.names]
        doc, unit = self.doc, self.currency_sign()

        def say(code, title, text, value, link, attention=False):
            out.append(dict(code=code, title=title, text=text, figure=value, link=link, attention=attention))

        accrual = r.facts.get("FinancingReceivableRecordedInvestmentNonaccrualStatus")
        fair = self.s.execute(select(Fact).where(Fact.accession == f.accession, Fact.as_of == f.period, Fact.dimension == "",
                                                 Fact.concept == "FinancingReceivablesRecordedInvestmentNonAccrualStatusFairValueDisclosure")).scalars().first()
        if r.stake and r.nav:
            say("venture", f"One holding is {r.stake_value / r.nav:.0%} of net assets",
                f"The joint venture is the largest position by far. Behind it stand {len({p.issuer_key for p in r.jv})} borrowers and loans of ${r.jv_value / 1e6:,.0f}m, listed in the same filing.",
                fig(r.stake_value, "money", REPORTED, "Invested in the joint venture", "Equity and subordinated notes of the venture, at fair value", filing=f,
                    inputs=[[p.identifier, p.fair_value, "money"] for p in r.stake]), "exposure", True)
        if both:
            say("overlap", f"{len(both)} borrowers are held twice",
                f"They appear in {self.short}'s own schedule and again inside the joint venture, so the direct position understates the exposure.",
                fig(sum(e["total"] for e in both), "money", CALCULATED, "Exposure to borrowers held both ways", f"Direct positions plus {self.short}'s share of the venture's positions", filing=f,
                    inputs=[[e["name"], e["total"], "money"] for e in both]), "exposure?held=both")
        if accrual:
            say("accrual", "Loans that no longer accrue interest",
                "The filing states the amount but the data set does not say which loans they are." + (f" They are carried at ${fair.value / 1e6:,.1f}m." if fair else ""),
                fig(accrual, "money", REPORTED, "Loans on non-accrual, at cost", "Stated in the notes of the filing", filing=f, source="EDGAR company facts: FinancingReceivableRecordedInvestmentNonaccrualStatus",
                    inputs=[["Their fair value", fair.value, "money"]] if fair else []), "positions?sort=mark", True)
        low = [p for p in debt if p.fair_value is not None and p.cost and p.fair_value / p.cost < 0.8]
        if low:
            gap = total(low, "cost") - total(low)
            say("marks", f"{len(low)} loan{'s are' if len(low) > 1 else ' is'} valued below 80% of cost",
                f"{'Together they are' if len(low) > 1 else 'It is'} carried {unit}{gap / 1e6:,.1f}m under cost. The largest is {r.name(max(low, key=lambda p: p.cost - p.fair_value).issuer_key).rstrip('.')}.",
                fig(total(low), "money", CALCULATED, "Fair value of these loans", "Loans whose fair value is under 80% of their cost", filing=f,
                    inputs=[[p.identifier, p.fair_value, "money"] for p in sorted(low, key=lambda p: p.fair_value - p.cost)], note="A low valuation is the holder's own estimate, not a default."), "positions?mark=low", True)
        hi = _add_months(f.period, 12)
        soon = [p for p in debt if p.maturity and p.maturity <= hi]
        if soon and total(debt):
            say("maturity", f"{total(soon) / total(debt):.0%} of {'direct ' if r.jv else ''}loans fall due within a year",
                f"{len(soon)} loans to {len({p.issuer_key for p in soon})} borrowers mature by {date.fromisoformat(hi):%B %Y}.",
                fig(total(soon), "money", CALCULATED, "Due within twelve months", f"Direct loans with a stated maturity on or before {hi}", filing=f,
                    inputs=[[p.identifier, p.fair_value, "money"] for p in sorted(soon, key=lambda p: -(p.fair_value or 0))]), "positions?sort=maturity")
        pik = [p for p in debt if p.pik_rate]
        if pik:
            say("pik", f"{len(pik)} loans may pay interest in kind",
                "Part of their interest can be added to the loan instead of being paid in cash.",
                fig(total(pik), "money", CALCULATED, "Loans with an in-kind rate", f"Loans for which the {doc} states a paid-in-kind rate", filing=f, inputs=[[p.identifier, p.fair_value, "money"] for p in pik]),
                "positions?pik=1")
        if len(firm) > 10:
            say("top10", f"The ten largest names are {top10 / fv:.0%} of investments",
                f"Counted by company{', looking through the joint venture' if r.jv else ''}. The largest is {iss[0]['name']} at {iss[0]['total'] / fv:.1%}.",
                fig(top10, "money", CALCULATED, "Ten largest companies", "Direct positions plus the share held through the venture" if r.jv else "Sum of their positions", filing=f, inputs=[[e["name"], e["total"], "money"] for e in iss[:10]]), "exposure")
        sectors: dict[str, float] = defaultdict(float)
        for p in r.own_direct:
            if p.industry and p.fair_value:
                sectors[p.industry] += p.fair_value
        if sectors and sum(sectors.values()) > 0.6 * fv and (big := max(sectors, key=lambda k: sectors[k])) and sectors[big] > 0.15 * fv:
            say("sector", f"{sectors[big] / fv:.0%} of the portfolio is in one industry", f"{big} is the largest of {len(sectors)} industries.",
                fig(sectors[big], "money", CALCULATED, big, "Sum of the positions in this industry", filing=f, inputs=[[k, v, "money"] for k, v in sorted(sectors.items(), key=lambda kv: -kv[1])[:10]]), "positions?industry=" + quote(big))
        odd = [p for p in debt if p.fair_value is not None and p.cost and p.cost > 0 and p.fair_value / p.cost > 1.1]
        if self.is_file and odd:
            say("check", f"{len(odd)} loans are valued above 110% of cost", "That is unusual for a loan. Check the columns chosen for value and cost.", fig(total(odd), "money", CALCULATED, "Value of these loans", "Loans whose value is over 110% of cost", filing=f,
                inputs=[[p.identifier, p.fair_value, "money"] for p in odd[:20]]), "positions?sort=mark")
        rank = {"check": -1, "venture": 0, "accrual": 1, "marks": 2, "overlap": 3, "maturity": 4, "pik": 5, "top10": 6, "sector": 7}
        return sorted(out, key=lambda x: rank[x["code"]])

    def currency_sign(self) -> str:
        return {"USD": "$", "EUR": "€", "GBP": "£"}.get(self.currency, self.currency + " ")

    # ------------------------------------------------------------------ positions
    def positions(self, period: str | None = None) -> dict:
        r = self.report(period)
        cand = {c.issuer_key for c in self.s.execute(select(Candidate).where(Candidate.scheme == "issuer")).scalars()}
        rows = [self._position(r, p) for p in r.own + r.jv]
        return dict(filing=self._filing(r.filing), rows=rows, kinds=rd.KINDS, share=self._share(r), reviewed=sorted(cand),
                    missing=dict(fair_value=sum(p.fair_value is None for p in r.own), cost=sum(p.cost is None for p in r.own)))

    def _position(self, r: Report, p: Position) -> dict:
        return dict(id=p.id, issuer=p.issuer_key, name=r.name(p.issuer_key), identifier=p.identifier, schedule=p.schedule, instrument=p.instrument, kind=p.kind, industry=p.industry,
                    affiliation=p.affiliation, fair_value=p.fair_value, cost=p.cost, principal=p.principal, shares=p.shares, mark=p.fair_value / p.cost if p.fair_value is not None and p.cost else None,
                    pct_net_assets=p.fair_value / r.nav if p.fair_value is not None and r.nav and p.schedule == "own" else None, rate=p.rate, spread=p.spread, floor=p.floor, pik_rate=p.pik_rate,
                    base_rate=p.base_rate, maturity=p.maturity, acquired=p.acquired, through=r.through(p) if p.schedule == "venture" else None, problems=p.problems)

    def _share(self, r: Report) -> dict:
        me = self.short
        return fig(r.share, "ratio", CALCULATED, f"{me}'s money behind each dollar of venture loans", f"Fair value of {me}'s equity and notes in the venture, divided by the fair value of the venture's loans",
                   filing=r.filing, inputs=[[f"{me}'s investment in the venture", r.stake_value, "money"], ["Loans of the venture", r.jv_value, "money"]],
                   note="The venture also borrows from a bank, which is why the share is lower than the ownership percentage.")

    def position(self, pid: int) -> dict:
        """The full record of one position: every source line, every cell, and what became of it."""
        p = self.s.get(Position, pid)
        if p is None:
            raise NotFound("No such position")
        f = self.s.get(Filing, p.accession)
        if f not in self.visible:
            raise NotFound(f"The filing that states this position was published after {self.known}" if self.known else "No such position")
        r = self._reports.setdefault(f.accession, Report(self.s, f, self.profile, self.names))
        raws = self.s.execute(select(RawRow).where(RawRow.id.in_(p.raw_ids)).order_by(RawRow.line_no)).scalars().all()
        arts = {a.id: a for a in self.s.execute(select(Artifact).where(Artifact.id.in_({x.artifact_id for x in raws}))).scalars()}
        fields, extra = [], []
        meaning = rd.FIELDS
        if self.is_file:  # the person who imported the file said what each column is
            text = {"instrument", "industry", "region", "base_rate", "identifier", "company"}
            meaning = {col: ({"company": "issuer", "value": "fair_value"}.get(role, role), "text" if role in text else "number") for role, col in ((self.filer.detail or {}).get("mapping") or {}).items()}
        for raw in raws:
            for col, v in raw.cells.items():
                if col in rd.HEAD:
                    continue
                known = meaning.get(col)
                shown = getattr(p, known[0], None) if known and known[0] != "issuer" else r.name(p.issuer_key) if known else None
                item = dict(column=col, original=v, line=raw.line_no, field=known[0] if known else None, value=shown,
                            state=REPORTED if not known or known[1] in ("number", "date") else NORMALIZED)
                (fields if known else extra).append(item)
        history = []
        for x in self.visible:
            q = self.s.execute(select(Position).where(Position.accession == x.accession, Position.current, Position.identifier == p.identifier, Position.schedule == p.schedule)).scalars().first()
            if q is not None:
                history.append(dict(period=x.period, available=_z(x.available), form=x.form, fair_value=q.fair_value, cost=q.cost, principal=q.principal))
        return dict(position=self._position(r, p), filing=self._filing(f), fields=fields, other=extra, history=history,
                    sources=[dict(id=a.id, dataset=a.name, file=a.member, url=a.url, last_modified=a.last_modified, checksum=a.checksum, retrieved_at=_z(a.retrieved_at), origin=a.origin,
                                  lines=[dict(line=x.line_no, sha256=x.sha256) for x in raws if x.artifact_id == a.id]) for a in arts.values()])

    # ------------------------------------------------------------------ B. connected exposure
    def exposures(self, period: str | None = None) -> dict:
        r = self.report(period)
        iss = r.issuers()
        return dict(filing=self._filing(r.filing), rows=[self._row(r, e) for e in iss], share=self._share(r), net_assets=r.nav, total=total(r.own), direct=total(r.own_direct), through=r.stake_value,
                    venture=dict(name=self.profile.venture, text=self.profile.venture_text, loans=r.jv_value, borrowers=len({p.issuer_key for p in r.jv})) if r.jv else None)

    def exposure(self, key: str, period: str | None = None) -> dict:
        r = self.report(period)
        e = next((x for x in r.issuers() if x["key"] == key), None)
        name = self.names.get(key)
        if name is None:
            raise NotFound("This company is not in the stored filings")
        own = [p for p in r.own_direct if p.issuer_key == key]
        jv = [p for p in r.jv if p.issuer_key == key]
        loans, equity = [p for p in own if p.kind != "equity"], [p for p in own if p.kind == "equity"]
        f, steps = r.filing, []
        for code, label, ps, text in (("loans", "Loans held directly", loans, f"Debt of this company in {self.short}'s own schedule, at fair value."),
                                      ("equity", "Equity held directly", equity, f"Shares, units and warrants in {self.short}'s own schedule, at fair value.")):
            if ps:
                steps.append(dict(code=code, value=fig(total(ps), "money", REPORTED if len(ps) == 1 else CALCULATED, label, text + (" Sum of the positions listed." if len(ps) > 1 else ""), filing=f,
                                                       inputs=[[p.identifier, p.fair_value, "money"] for p in ps]), positions=[p.id for p in ps], certainty="Stated in the file you imported" if self.is_file else "Stated by the company in its filing"))
        if jv:
            steps.append(dict(code="venture", value=fig(sum(r.through(p) or 0 for p in jv), "money", CALCULATED, "Through the joint venture",
                                                        f"Fair value of the venture's loans to this company, multiplied by {self.short}'s invested share of the venture's loans.", filing=f,
                                                        inputs=[*[[p.identifier, p.fair_value, "money"] for p in jv], [f"{self.short}'s share", r.share, "ratio"]],
                                                        note="An economic share, not a claim on the borrower: the lender of record is the venture."), positions=[p.id for p in jv],
                              certainty="The venture's loans are stated in the same filing; the share is arithmetic"))
        cands = self._candidates(key)
        sums = {x["key"]: x for x in r.issuers()}
        for c in cands["issuers"]:
            c["exposure"] = sums[c["key"]]["total"] if c["key"] in sums else None
        maximum = None
        if jv and r.ownership:
            maximum = fig(total(own) + sum((p.fair_value or 0) * r.ownership.value for p in jv), "money", CALCULATED, "If every loan to this company became worthless",
                          "Direct positions plus the ownership share of the venture's loans. Losses of the venture reach its owners in full, before its bank.", filing=f,
                          inputs=[["Direct", total(own), "money"], ["Venture loans to this company", total(jv), "money"], ["Ownership share", r.ownership.value, "ratio"]],
                          note="An upper bound on the accounting loss at the reported values, not a forecast.")
        return dict(filing=self._filing(f), key=key, name=name, industry=e["industry"] if e else None, held=e is not None, steps=steps, share=self._share(r),
                    total=fig(e["total"] if e else None, "money", CALCULATED, "Connected exposure", "Sum of the parts above, each counted once", filing=f, inputs=[[x["value"]["label"], x["value"]["value"], "money"] for x in steps]),
                    pct_net_assets=fig(e["pct_net_assets"] if e else None, "ratio", CALCULATED, "Share of net assets", "Connected exposure divided by net assets", filing=f, inputs=[["Connected exposure", e["total"] if e else None, "money"], ["Net assets", r.nav, "money"]]),
                    worst=maximum, positions=[self._position(r, p) for p in own + jv], candidates=cands, history=self._history(key), rank=next((i for i, x in enumerate(r.issuers(), 1) if x["key"] == key), None),
                    not_included=[c for c in cands["issuers"] if c["exposure"]])

    def _history(self, key: str, first: bool = False) -> list[dict]:
        """Exposure at every balance date: as it stands today, or as the first version of each report had it."""
        out = []
        for p in self.periods():
            r = self.report(accession=self.versions(p)[0].accession) if first else self.report(p)
            own, jv = [x for x in r.own_direct if x.issuer_key == key], [x for x in r.jv if x.issuer_key == key]
            if own or jv:
                both = [x for x in own + jv if x.fair_value is not None and x.cost]
                out.append(dict(period=p, available=_z(r.filing.available), form=r.filing.form, direct=total(own), through=sum(r.through(x) or 0 for x in jv), venture_total=total(jv),
                                cost=total(own, "cost"), mark=total(both) / total(both, "cost") if both and total(both, "cost") else None))
        return out

    def _candidates(self, key: str) -> dict:
        s = self.s
        iss = []
        for c in s.execute(select(Candidate).where(Candidate.scheme == "issuer", (Candidate.issuer_key == key) | (Candidate.target == key))).scalars():
            other = c.target if c.issuer_key == key else c.issuer_key
            iss.append(dict(key=other, name=self.names.get(other, other), basis=c.basis))
        lei = [dict(lei=c.target, name=c.target_name, basis=c.basis, confirmed=c.confirmed, detail=c.detail, url=f"https://search.gleif.org/#/record/{c.target}")
               for c in s.execute(select(Candidate).where(Candidate.scheme == "lei", Candidate.issuer_key == key)).scalars()]
        return dict(issuers=iss, lei=lei)

    # ------------------------------------------------------------------ C. relationships
    def relationships(self, focus: str | None = None, period: str | None = None, limit: int = 14) -> dict:
        """The neighbourhood of one entity. Solid links are stated in the filing; dashed ones are candidates for review."""
        r = self.report(period)
        f, me, jv = r.filing, f"filer:{self.cik}", f"venture:{self.cik}"
        focus = focus or me
        nodes: dict[str, dict] = {}
        links: list[dict] = []
        iss = {e["key"]: e for e in r.issuers()}

        def node(nid, kind, name, **kw):
            nodes.setdefault(nid, dict(id=nid, kind=kind, name=name, **kw))
            return nid

        def link(a, b, kind, label, basis, evidence, value=None, positions=None, since=None):
            links.append(dict(id=f"{a}>{b}:{kind}", source=a, target=b, kind=kind, label=label, basis=basis, evidence=evidence, value=value, positions=positions or [], since=since))

        def filer():
            return node(me, "filer", self.filer.name, value=total(r.own))

        def venture():
            node(jv, "venture", self.profile.venture_name, value=r.jv_value)
            share = f" It owns {r.ownership.value:.2%}." if r.ownership else ""
            link(filer(), jv, "owns", "invests in", "stated", f"{self.short} holds equity and subordinated notes of the venture.{share}", r.stake_value, [p.id for p in r.stake])

        def hold(key, src):
            ps = [p for p in (r.own_direct if src == me else r.jv) if p.issuer_key == key]
            if not ps:
                return False
            e = iss[key]
            node(key, "issuer", e["name"], value=e["total"], industry=e["industry"], both=bool(e["direct"] and e["through"]))
            kinds = sorted({rd.KINDS[p.kind] for p in ps}, key=list(rd.KINDS.values()).index)
            since = min((p.acquired for p in ps if p.acquired), default=None)
            link(src, key, "holds", "holds" if src == me else "lends to", "stated", f"{len(ps)} position{'s' if len(ps) > 1 else ''}: {', '.join(k.lower() for k in kinds)}.", total(ps), [p.id for p in ps], since)
            return True

        hidden = 0
        if focus == me:
            filer()
            if r.jv:
                venture()
            top = sorted((e for e in iss.values() if e["direct"]), key=lambda e: -e["direct"])
            for e in top[:limit]:
                hold(e["key"], me)
            hidden = max(len(top) - limit, 0)
            title = f"What does {self.profile.short} hold directly?"
        elif focus == jv and r.jv:
            venture()
            top = sorted((e for e in iss.values() if e["venture_total"]), key=lambda e: (-(e["direct"] > 0), -e["venture_total"]))
            for e in top[:limit]:
                hold(e["key"], jv)
                hold(e["key"], me)
            hidden = max(len(top) - limit, 0)
            title = "Whom does the joint venture lend to, and who is also held directly?"
        elif focus in self.names:
            node(focus, "issuer", self.names[focus], value=iss[focus]["total"] if focus in iss else None, industry=iss[focus]["industry"] if focus in iss else None)
            hold(focus, me) and filer()
            if hold(focus, jv):
                venture()
            c = self._candidates(focus)
            for o in c["issuers"]:
                node(o["key"], "issuer", o["name"], value=iss[o["key"]]["total"] if o["key"] in iss else None)
                link(focus, o["key"], "maybe", "may belong with", "candidate", o["basis"])
                if o["key"] in iss:
                    hold(o["key"], me) and filer()
                    hold(o["key"], jv) and venture() is None
            for x in c["lei"]:
                node(f"lei:{x['lei']}", "register", x["name"], lei=x["lei"], detail=x["detail"], url=x["url"])
                link(focus, f"lei:{x['lei']}", "registered", "may be registered as", "confirmed" if x["confirmed"] else "candidate", x["basis"])
            title = f"How is {self.names[focus]} connected to {self.profile.short}?"
        else:
            raise NotFound("This entity is not in the stored filings")
        if focus == me and (x := self.s.execute(select(Candidate).where(Candidate.issuer_key == me)).scalars().first()):
            node(f"lei:{x.target}", "register", x.target_name, lei=x.target, detail=x.detail, url=f"https://search.gleif.org/#/record/{x.target}")
            link(me, f"lei:{x.target}", "registered", "is registered as", "confirmed" if x.confirmed else "candidate", x.basis)
        seen, unique = set(), []
        for ln in links:
            if ln["id"] not in seen and ln["source"] in nodes and ln["target"] in nodes:
                seen.add(ln["id"])
                unique.append(ln)
        everyone = [dict(id=me, name=self.filer.name, kind="filer"), *([dict(id=jv, name=self.profile.venture_name, kind="venture")] if r.jv else [])] + [dict(id=e["key"], name=e["name"], kind="issuer") for e in iss.values()]
        return dict(filing=self._filing(f), focus=focus, title=title, nodes=list(nodes.values()), links=unique, hidden=hidden, directory=everyone,
                    has_venture=bool(r.jv), note="A link is drawn only when a stored record supports it. Sponsors, owners and guarantors are not in this data, so their absence here says nothing.")

    # ------------------------------------------------------------------ D. monitoring
    def changes(self, period: str | None = None) -> dict:
        r = self.report(period)
        prev = self.previous(r.filing.period)
        if prev is None:
            return dict(filing=self._filing(r.filing), previous=None, summary=None, rows=[])
        a, b = {e["key"]: e for e in prev.issuers()}, {e["key"]: e for e in r.issuers()}
        rows = []
        for k in a.keys() | b.keys():
            x, y = a.get(k), b.get(k)
            state = "new" if x is None else "gone" if y is None else "held"
            before, after = (x or {}).get("total", 0.0), (y or {}).get("total", 0.0)
            m0, m1 = (x or {}).get("mark"), (y or {}).get("mark")
            valued = (y["direct"] - y["cost"]) - (x["direct"] - x["cost"]) if x and y and x["positions"] and y["positions"] else None
            rows.append(dict(key=k, name=(y or x)["name"], state=state, before=before, after=after, change=after - before, mark_before=m0, mark_after=m1, mark_change=m1 - m0 if m0 is not None and m1 is not None else None,
                             invested=(y["cost"] - x["cost"]) if x and y else None, revalued=valued, direct=bool((y or x)["direct"]), through=bool((y or x)["through"])))
        rows.sort(key=lambda z: -abs(z["change"]))
        self._renames(rows)
        held = [z for z in rows if z["mark_change"] is not None and max(z["before"], z["after"]) > 5e5]
        down, up = sorted((z for z in held if z["mark_change"] < -0.02), key=lambda z: z["mark_change"]), sorted((z for z in held if z["mark_change"] > 0.02), key=lambda z: -z["mark_change"])
        summary = dict(since=prev.filing.period, new=[z for z in rows if z["state"] == "new"], gone=[z for z in rows if z["state"] == "gone"], down=down, up=up,
                       fair_value=total(r.own) - total(prev.own), cost=total(r.own, "cost") - total(prev.own, "cost"))
        return dict(filing=self._filing(r.filing), previous=self._filing(prev.filing), summary=summary, rows=rows,
                    note=("Companies are matched by the name in the file." if self.is_file else "Companies are matched by the filer's issuer tag and printed name.") + (" Amounts look through the joint venture." if r.jv else ""))

    def _pairs(self) -> dict[str, list[tuple[str, str]]]:
        """Companies that may belong together, by either name, with the reason."""
        out: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for c in self.s.execute(select(Candidate).where(Candidate.scheme == "issuer")).scalars():
            out[c.issuer_key].append((c.target, c.basis))
            out[c.target].append((c.issuer_key, c.basis))
        return out

    def _renames(self, rows: list[dict]) -> None:
        """A name that leaves while a related name arrives may be the same company under another name. Said, not assumed."""
        pairs, by = self._pairs(), {z["key"]: z for z in rows}
        for z in rows:
            want = {"gone": "new", "new": "gone"}.get(z["state"])
            z["maybe"] = [dict(key=o, name=by[o]["name"], basis=why) for o, why in pairs.get(z["key"], []) if want and o in by and by[o]["state"] == want]

    def timeline(self, key: str | None = None) -> dict:
        """What happened, and when anyone could have known. An event is never dated earlier than its filing in the second column."""
        out = []
        kin = self._pairs().get(key, []) if key else []
        for i, p in enumerate(self.periods()):
            versions = self.versions(p)
            r = self.report(accession=versions[0].accession)
            if key is None:
                for f in versions:
                    x = self.report(accession=f.accession)
                    out.append(dict(kind="amendment" if f.amends else "filing", title=f"{f.form} for {date.fromisoformat(p):%d %B %Y}".replace(" 0", " "), occurred=p, occurred_label="Balance date", available=_z(f.available), basis=f.available_basis,
                                    accession=f.accession, url=f.url, text=f"Investments {self.currency_sign()}{total(x.own) / 1e6:,.0f}m" + (f", net assets {self.currency_sign()}{x.nav / 1e6:,.0f}m." if x.nav else ".") + (f" Replaces {f.amends}; the positions are {'the same' if abs(total(x.own) - total(r.own)) < 1 else 'different'}." if f.amends else ""),
                                    figures=dict(fair_value=total(x.own), net_assets=x.nav), positions=[]))
                continue
            own, jv = [x for x in r.own_direct if x.issuer_key == key], [x for x in r.jv if x.issuer_key == key]
            prev = self.report(self.periods()[i - 1]) if i else None
            then = [x for x in prev.own_direct + prev.jv if x.issuer_key == key] if prev else []
            f = r.filing
            base = dict(available=_z(f.available), basis=f.available_basis, accession=f.accession, url=f.url, form=f.form)
            if not own and not jv:
                if then:
                    before = {x.issuer_key for x in prev.own_direct + prev.jv}
                    came = [self.names[o] for o, _ in kin if o not in before and any(x.issuer_key == o for x in r.own_direct + r.jv)]
                    out.append(dict(kind="gone", title="Not listed under this name", occurred=None, occurred_label=f"Between {prev.filing.period} and {p}", positions=[],
                                    text=f"The same filing lists {came[0]} for the first time, which may be the same company." if came else "The filing lists no position under this name. It does not say why.", **base))
                continue
            old = {x.identifier: x for x in then}
            fresh = [x for x in own + jv if x.identifier not in old]
            if i and fresh:
                for d in sorted({x.acquired for x in fresh if x.acquired and x.acquired > prev.filing.period}):
                    ps = [x for x in fresh if x.acquired == d]
                    out.append(dict(kind="acquired", title="New position" if len(ps) == 1 else f"{len(ps)} new positions", occurred=d, occurred_label="Acquired", text="; ".join(x.identifier for x in ps[:3]), positions=[x.id for x in ps], **base))
            both = [x for x in own + jv if x.fair_value is not None and x.cost]
            was = [x for x in then if x.fair_value is not None and x.cost]
            m1, m0 = total(both) / total(both, "cost") if both and total(both, "cost") else None, total(was) / total(was, "cost") if was and total(was, "cost") else None
            if m1 is not None:
                move = None if m0 is None else m1 - m0
                title = f"Valued at {m1:.1%} of cost" + ("" if move is None or abs(move) < 0.005 else f", {'up' if move > 0 else 'down'} from {m0:.1%}")
                out.append(dict(kind="mark", title=title, occurred=p, occurred_label="Balance date", text="", mark=m1, change=move, fair_value=total(own), venture=total(jv), cost=total(own, "cost"), positions=[x.id for x in both], **base))
            for x in own + jv:
                q = old.get(x.identifier)
                if q and x.maturity and q.maturity and x.maturity != q.maturity:
                    out.append(dict(kind="terms", title=f"Maturity moved from {q.maturity} to {x.maturity}", occurred=None, occurred_label=f"Between {prev.filing.period} and {p}", text=x.identifier, positions=[x.id], **base))
                if q and x.spread and q.spread and abs(x.spread - q.spread) >= 0.0001:
                    out.append(dict(kind="terms", title=f"Spread changed from {q.spread:.2%} to {x.spread:.2%}", occurred=None, occurred_label=f"Between {prev.filing.period} and {p}", text=x.identifier, positions=[x.id], **base))
                if q and bool(x.pik_rate) != bool(q.pik_rate):
                    out.append(dict(kind="terms", title="In-kind interest now stated" if x.pik_rate else "In-kind interest no longer stated", occurred=None, occurred_label=f"Between {prev.filing.period} and {p}", text=x.identifier, positions=[x.id], **base))
        out.sort(key=lambda e: (e["available"], e["occurred"] or ""), reverse=True)
        lags = [] if self.is_file else [(f.available.date() - date.fromisoformat(f.period)).days for f in self.visible if not f.amends]
        return dict(key=key, name=self.names.get(key) if key else self.filer.name, events=out, lag=dict(shortest=min(lags), longest=max(lags), median=sorted(lags)[len(lags) // 2]) if lags else None,
                    history=self._history(key, first=True) if key else None)

    # ------------------------------------------------------------------ sources
    def sources(self) -> dict:
        s = self.s
        arts = s.execute(select(Artifact)).scalars().all()
        sets: dict[str, dict] = {}
        for a in sorted((a for a in arts if a.kind in ("bdc_data_set", "file")), key=lambda a: a.id):
            d = sets.setdefault(a.name, dict(name=a.name, covers=a.note if a.kind == "file" else covers(a.name), url=a.url, last_modified=a.last_modified, size=a.size, retrieved_at=_z(a.retrieved_at), origin=a.origin, files=[]))
            d["files"].append(dict(file=a.member, checksum=a.checksum, total=a.lines_total, kept=a.lines_kept, note=a.note))
        checks = defaultdict(list)
        for c in s.execute(select(Check).order_by(Check.id)).scalars():
            checks[c.accession].append(dict(code=c.code, label=c.label, status=c.status, extracted=c.extracted, reported=c.reported, unit="money" if c.unit == "USD" else c.unit, against=c.against, note=c.note))
        counts = {a: n for a, n in s.execute(select(Position.accession, func.count()).where(Position.current, Position.schedule != "repeat").group_by(Position.accession))}
        cols = s.execute(select(SourceColumn)).scalars().all()
        newest = "" if self.is_file else max((c.last_seen for c in cols), key=order, default="")
        return dict(
            catalogue=CATALOGUE, readme=README, datasets=list(reversed(sets.values())) if self.is_file else sorted(sets.values(), key=lambda d: order(d["name"]), reverse=True),
            other=[dict(name=a.name, provider=a.provider, url=a.url, retrieved_at=_z(a.retrieved_at), origin=a.origin, note=a.note, checksum=a.checksum) for a in arts if a.kind not in ("bdc_data_set", "file")],
            filings=[dict(self._filing(f), positions=counts.get(f.accession, 0), checks=checks[f.accession], reconciled=self._reconciled(f.accession)) for f in reversed(self.visible)],
            schema=dict(columns=len(cols), used=sum(c.field is not None for c in cols), unknown=[dict(name=c.name, first=c.first_seen, last=c.last_seen, values=c.values) for c in sorted(cols, key=lambda c: -c.values) if c.field is None and c.values][:40],
                        added=[c.name for c in cols if c.first_seen == newest][:20]),
            refreshes=[dict(started=_z(x.started), finished=_z(x.finished), status=x.status, message=x.message) for x in s.execute(select(Refresh).order_by(Refresh.id.desc()).limit(10)).scalars()])

    def search(self, q: str) -> list[dict]:
        r, q = self.report(), re.sub(r"\s+", " ", q.strip().lower())
        iss = {e["key"]: e for e in r.issuers()}
        hits = [dict(key=k, name=n, total=iss[k]["total"] if k in iss else None, held=k in iss) for k, n in self.names.items() if q in n.lower()]
        return sorted(hits, key=lambda h: (not h["held"], -(h["total"] or 0), h["name"]))[:12]
