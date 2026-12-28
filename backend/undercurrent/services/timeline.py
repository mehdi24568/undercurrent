"""How one company's credit risk developed, as a sequence of dated evidence.

Three kinds of entry, never mixed:

* **observed**: a source record says so (accounts received, a filing, an event, a fund's mark);
* **calculated**: arithmetic on those records crossed a stated rule;
* **model**: an estimate. It is not an outcome.

Every entry has up to three dates: ``happened_on`` (the day or quarter it describes), ``reported_on`` (when the source
gave it to us) and ``known_on`` (the first decision date on which the system could use it). A date that no source states is
None, with the reason in ``date_note``.

Model history. Scores stored for past quarters come from today's model, which has since been trained on those quarters.
They describe the past; they do not show what was known then. The question "when did the model begin to see it" is
therefore answered only with the evaluation model, trained on decisions up to 2022 and never updated.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..analytics.book import period_end, shift_period
from ..analytics.signal_catalog import describe

LEVELS = ((0.05, "watch"), (0.10, "high"), (0.20, "critical"))
MARK_FALL = 3.0  # points within one quarter
EBITDA_FALL = 0.10  # against the same quarter a year earlier
EVENT_TITLES = {"covenant_breach": "Covenant breach recorded", "covenant_waiver": "Covenant waiver granted", "default": "Default recorded", "management_change": "Management change", "late_reporting": "Late reporting", "pik_toggle": "Interest switched to payment in kind",
                "revolver_full_draw": "Revolver fully drawn", "equity_injection": "Equity injected"}
EVENT_SEVERITY = {"default": "critical", "covenant_breach": "high", "revolver_full_draw": "high", "pik_toggle": "high", "covenant_waiver": "watch", "late_reporting": "watch", "management_change": "watch", "equity_injection": "watch"}
HINDSIGHT = "Worked out with today's model, which has since learned from this period. It shows how the period looks now, not what was known then."
RESTATED_ITEMS = (("revenue", "Revenue"), ("ebitda", "Reported EBITDA"), ("adjusted_ebitda", "Adjusted EBITDA"), ("cash", "Cash"), ("total_debt", "Total debt"), ("equity", "Equity"), ("receivables", "Receivables"), ("operating_cash_flow", "Operating cash flow"))


def _f(v) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or math.isinf(v) else v


def _s(v) -> str | None:
    return v if isinstance(v, str) and v else None


def decision_date(state, period: str) -> str:
    """The day a quarter's assessment was made: its last day, or the knowledge date for the current quarter."""
    return state.book.knowledge_date if period == state.as_of and state.book.knowledge_date else period_end(period)


def _first_decision(state, day: str | None) -> str | None:
    """First decision date on or after ``day``."""
    if not day:
        return None
    return next((d for d in (decision_date(state, p) for p in state.book.periods) if d >= day), None)


def _statements(state, gid: int) -> pd.DataFrame:
    st = state.book.statements
    return st[st["group_id"] == gid].sort_values("period").set_index("period")


def _series(state, gid: int, periods: list[str]) -> list[dict]:
    b, st = state.book, _statements(state, gid)
    eff = state.panel_effective.loc[gid] if gid in state.panel_effective.index.get_level_values(0) else pd.DataFrame()
    h = b.holdings[b.holdings["group_id"] == gid]
    marks = h.groupby("period")["mark"].min() if len(h) else pd.Series(dtype=float)
    h_date = h.groupby("period")["report_date"].max() if len(h) else pd.Series(dtype=object)
    received = st["received_date"].to_dict() if len(st) else {}
    out = []

    def add(key: str, label: str, cls: str, unit: str, values: dict, known: dict, source: str, bad: str, **kw) -> None:
        pts = [dict(period=p, period_end=period_end(p), value=_f(values.get(p)), known_on=_s(known.get(p))) for p in periods]
        if any(x["value"] is not None for x in pts):
            out.append(dict(key=key, label=label, kind=cls, unit=unit, source=source, worse_when=bad, points=pts, **kw))
    if len(st):
        add("ebitda", "Reported EBITDA", "observed", "usd_m", st["ebitda"].to_dict(), received, "Quarterly accounts from the borrower", "lower")
        add("cash", "Cash", "observed", "usd_m", st["cash"].to_dict(), received, "Quarterly accounts from the borrower", "lower")
        add("total_debt", "Total debt", "observed", "usd_m", st["total_debt"].to_dict(), received, "Quarterly accounts from the borrower", "higher")
    elif len(h):
        ltm = h.groupby("period")["ltm_ebitda"].median()
        add("ltm_ebitda", "EBITDA, last 12 months", "observed", "usd_m", ltm.to_dict(), h_date.to_dict(), "Reported by the funds that hold the loan, not by the borrower", "lower")
    if len(marks):
        add("mark_min", "Lowest fund mark", "observed", "price", marks.to_dict(), h_date.to_dict(), "Valuation reported by the fund manager", "lower")
    reported_at = eff["reported_at"].to_dict() if len(eff) and "reported_at" in eff else received
    col = lambda k: eff[k].to_dict() if len(eff) and k in eff.columns else {}  # noqa: E731
    lev = col("lev_adj_stmt") if len(st) else col("lev_adj")
    icr = col("icr_stmt") if len(st) else col("icr")
    limits = [_f(v) for v in col("cov_max_lev").values() if _f(v) is not None]
    add("leverage", "Net debt / EBITDA", "calculated", "multiple", lev, reported_at, "Net debt ÷ adjusted EBITDA of the last 12 months", "higher", limit=dict(value=limits[-1], label="covenant maximum") if limits else None)
    add("interest_cover", "Interest cover", "calculated", "multiple", icr, reported_at, "Adjusted EBITDA ÷ interest, last 12 months", "lower", limit=dict(value=1.0, label="earnings equal interest"))
    add("cash_quarters", "Cash ÷ quarterly interest", "calculated", "multiple", col("cash_icr"), reported_at, "Cash ÷ interest of the latest quarter", "lower")
    add("headroom", "Covenant headroom", "calculated", "share", col("headroom_min"), reported_at, "Smallest distance to a covenant, as a share of its limit", "lower", limit=dict(value=0.0, label="breach"))
    add("unlisted_debt", "Debt not in the schedule", "calculated", "share", col("unreported_claims_ratio"), reported_at, "Fund-held loans missing from the debt schedule ÷ scheduled debt", "higher")
    decided = {p: decision_date(state, p) for p in periods}
    sc = state.scores.loc[gid]["pd_12m"].to_dict() if gid in state.scores.index.get_level_values(0) else {}
    if state.frozen:
        fz = {p: v for (g, p), v in state.frozen["scores"].items() if g == gid}
        add("pd_then", "Default probability, model of the time", "model", "share", fz, decided, f"Evaluation model, trained on decisions up to {state.frozen['trained_to']} and not updated since", "higher", role="as_known")
    add("pd_now", "Default probability, today's model", "model", "share", sc, decided, f"Production model {state.model_version}, applied to past quarters", "higher", role="restated", note=HINDSIGHT)
    return out


class _Events:
    def __init__(self, state, gid: int, start: str):
        self.state, self.gid, self.start, self.rows = state, gid, start, []

    def add(self, key: str, kind: str, category: str, title: str, detail: str, happened_on: str | None, reported_on: str | None, known_on: str | None, severity: str | None = None, period: str | None = None, evidence: list[dict] | None = None, **kw) -> None:
        when = happened_on or reported_on or known_on
        if not when or when < self.start:
            return
        self.rows.append(dict(id=f"{key}", kind=kind, category=category, title=title, detail=detail, happened_on=happened_on, reported_on=reported_on, known_on=known_on, severity=severity, period=period, evidence=evidence or [], **kw))


def _observed(ev: _Events, st: pd.DataFrame, periods: list[str]) -> None:
    state, gid, b = ev.state, ev.gid, ev.state.book
    for r in b.events[b.events["group_id"] == gid].to_dict("records"):
        ev.add(f"event:{int(r['id'])}", "observed", "event", EVENT_TITLES.get(r["event_type"], str(r["event_type"]).replace("_", " ").capitalize()), str(r["description"]), r["event_date"], None, _first_decision(state, r["event_date"]), EVENT_SEVERITY.get(r["event_type"], "watch"),
               r["period"], [dict(type="event", id=int(r["id"]), label=f"{r['source']}, {r['event_date']}", source_document_id=_int(r["source_document_id"]))], event_type=r["event_type"], date_note="The source gives the day of the event, not the day it was reported.")
    claims = b.claims[(b.claims["group_id"] == gid) & (b.claims["filed_date"] >= ev.start)]
    unexplained = {f["claim_id"] for (g, _), v in state.recon.items() if g == gid for f in v.get("unexplained", [])}
    for r in claims.to_dict("records"):
        odd = int(r["id"]) in unexplained
        ev.add(f"filing:{int(r['id'])}", "observed", "filing", f"{str(r['secured_party_raw']).replace(', as agent', '')} registered security", f"Collateral: {r['collateral']}. " + ("The borrower's debt schedule lists no facility that explains it." if odd else "Matches a lender or a facility the borrower lists."), r["filed_date"], None,
               _first_decision(state, r["filed_date"]), "high" if odd else None, None, [dict(type="filing", id=int(r["id"]), label=str(r["filing_no"]), source_document_id=_int(r["source_document_id"]))], date_note="Registry filings are public on the day they are filed.")
    h = b.holdings[b.holdings["group_id"] == gid].sort_values("period")
    cuts: dict[tuple, list[tuple[dict, dict]]] = defaultdict(list)
    for (fund, _), sub in h.groupby(["fund_entity_id", "instrument"]):
        prev = None
        for r in sub.to_dict("records"):
            if prev and shift_period(prev["period"], 1) == r["period"] and prev["mark"] - r["mark"] >= MARK_FALL:
                cuts[(int(fund), r["period"])].append((prev, r))
            prev = r
    for (fund, p), pairs in cuts.items():  # one entry per fund and quarter, however many positions it cut
        name = state.entity_name(fund)
        low = min(pairs, key=lambda x: x[1]["mark"])[1]
        got = max((d for d in (_s(r["report_date"]) for _, r in pairs) if d), default=None)
        ev.add(f"mark:{fund}:{p}", "observed", "mark", f"{name} cut its mark to {low['mark']:.1f}", "; ".join(f"{r['instrument']} {a['mark']:.1f} → {r['mark']:.1f}" for a, r in pairs) + ". The mark is the manager's own valuation, in % of par.", period_end(p), got, _first_decision(state, got or period_end(p)),
               "high" if low["mark"] < 80 else "watch", p, [dict(type="holding", id=int(r["id"]), label=f"{name}: {r['instrument']}, report of {_s(r['report_date']) or 'unknown date'}", source_document_id=_int(r["source_document_id"]), period=p) for _, r in pairs], fund_entity_id=fund)
    for p in periods:
        if p in st.index and p > periods[0]:
            r, y = st.loc[p], shift_period(p, -4)
            rec = _s(r.get("received_date"))
            now, was = _f(r["ebitda"]), _f(st.at[y, "ebitda"]) if y in st.index else None
            if now is not None and was and was > 0 and now / was - 1 <= -EBITDA_FALL:
                ev.add(f"ebitda:{p}", "calculated", "change", f"Reported EBITDA {now / was - 1:.0%} on the year", f"{now:,.1f}m in {p} against {was:,.1f}m in {y}, both as reported.", period_end(p), rec, _first_decision(state, rec), "watch" if now / was - 1 > -0.25 else "high", p,
                       [dict(type="statement", id=_int(r["id"]), label=f"{q} accounts", source_document_id=_int(st.at[q, "source_document_id"]), period=q) for q in (p, y)])


def _restatements(ev: _Events, s: Session) -> int:
    n = 0
    for fs in s.execute(select(db.FinancialStatement).where(db.FinancialStatement.group_id == ev.gid, db.FinancialStatement.upload_id.is_not(None))).scalars():
        versions = (fs.mapping or {}).get("restatements") or []
        chain = [*versions, dict(values=fs.values, upload_id=fs.upload_id)]
        for i, old in enumerate(versions):
            new = chain[i + 1]
            changes = [dict(item=k, label=lab, before=_f(old["values"].get(k)), after=_f(new["values"].get(k))) for k, lab in RESTATED_ITEMS]
            changes = [c for c in changes if c["before"] != c["after"] and (c["before"] is not None or c["after"] is not None)]
            day = str(old["replaced_at"])[:10]
            text = "; ".join(f"{c['label']} {c['before']:,.1f}m → {c['after']:,.1f}m" for c in changes if c["before"] is not None and c["after"] is not None) or "No headline figure changed"
            ev.add(f"restate:{fs.id}:{i}", "observed", "restatement", f"Accounts for {fs.period} restated", f"{text}. The earlier version, received on {old.get('received_date') or 'an unrecorded date'}, is kept. Once the analytics are run again, the curves use the new figures for this quarter.", period_end(fs.period), day, _first_decision(ev.state, day) or day, "high", fs.period,
                   [dict(type="upload", id=old.get("replaced_by_upload"), label=f"Upload #{old.get('replaced_by_upload')}"), dict(type="statement", id=fs.id, label=f"{fs.period} accounts, current version", period=fs.period)], changes=changes, previously_received=old.get("received_date"))
            n += 1
    return n


def _int(v) -> int | None:
    try:
        return None if v is None or pd.isna(v) else int(v)
    except (TypeError, ValueError):
        return None


def _rules_and_model(ev: _Events, periods: list[str]) -> None:
    """The first quarter of each uninterrupted run of a rule. Rules are stored for the last eight quarters only."""
    state, gid = ev.state, ev.gid
    sig = state.signals_df[(state.signals_df["group_id"] == gid)]
    stored = sorted(state.signals_df["period"].unique())
    for r in sig[sig["period"] == sig["first_seen"]].sort_values("period").to_dict("records"):
        cat, p = describe(r["code"]), r["period"]
        basis = cat["basis"]
        if r["code"] in ("PD_ELEVATED", "PD_RISING") and state.frozen:
            continue  # answered by the frozen model below, which cannot see the future
        lag = basis != "observed" and r["code"] not in ("LARGE_EXPOSURE", "PROTECTION_GAP", "CONTAGION_HUB", "KEY_CUSTOMER_DISTRESS", "SPONSOR_STRESS", "EXPOSURE_RISE")
        rp, ra = (_s(state.metric(gid, p, "reported_period")), _s(state.metric(gid, p, "reported_at"))) if lag else (None, None)
        if r["code"] in ("LOW_MARK", "MARK_DISPERSION"):  # the rule reads the newest fund reports that had arrived by then
            rp, ra = _marks_known(state, gid, decision_date(state, p))
        late = [d for d in (_report_date(state, e) for e in r["evidence"] or []) if d]
        if late and ra:
            ra = max(ra, *late)
        opening = p == stored[0]
        last = sig[(sig["code"] == r["code"])]["period"].max()
        ev.add(f"signal:{r['code']}:{p}", "model" if basis == "model" else "observed" if basis == "observed" else "calculated", "signal", r["title"], r["detail"], period_end(rp) if rp else period_end(p), ra, decision_date(state, p), r["severity"], rp or p, r["evidence"] or [], code=r["code"], rule=cat["rule"], still_on=last == state.as_of,
               hindsight=basis == "model" and p != state.as_of, limit=cat["uncertainty"], date_note="Stored rules start in this quarter, so the condition may be older." if opening else None)


def _marks_known(state, gid: int, day: str) -> tuple[str | None, str | None]:
    """Quarter and receipt date of the newest fund marks on file at ``day``."""
    h = state.book.holdings
    h = h[(h["group_id"] == gid) & h["report_date"].notna()]
    h = h[h["report_date"] <= day]
    if not len(h):
        return None, None
    p = h["period"].max()
    return p, str(h.loc[h["period"] == p, "report_date"].max())


def _report_date(state, e: dict) -> str | None:
    """Receipt date of a fund position used as evidence."""
    if e.get("type") != "holding" or e.get("id") is None:
        return None
    r = state.book.holdings.loc[state.book.holdings["id"] == int(e["id"]), "report_date"]
    return _s(r.iloc[0]) if len(r) else None


def _model(ev: _Events, periods: list[str]) -> dict:
    """Crossings of the 5%, 10% and 20% levels by the model that never saw the period."""
    state, gid = ev.state, ev.gid
    if not state.frozen:
        return dict(available=False, reason="This data set was built before frozen model scores were stored. Run the analytics again to see when the model of the time first reacted.")
    fz = {p: v for (g, p), v in state.frozen["scores"].items() if g == gid}
    seq = [p for p in state.book.periods if p in fz]
    if not seq:
        return dict(available=False, reason="The evaluation model has no score for this company: it lacks the accounts or fund reports the model needs.")
    run: dict[float, str | None] = {}
    crossings: list[dict] = []
    for level, sev in LEVELS:
        start = None
        for i, p in enumerate(seq):
            up = fz[p] >= level
            if up and (i == 0 or fz[seq[i - 1]] < level):
                again = any(c["level"] == level for c in crossings)
                start = p
                crossings.append(dict(level=level, severity=sev, period=p, on=decision_date(state, p), value=fz[p], at_start=i == 0, held=False))
                rp, ra = _s(state.metric(gid, p, "reported_period")), _s(state.metric(gid, p, "reported_at"))
                before = fz[seq[i - 1]] if i else None
                ev.add(f"pd:{level}:{p}", "model", "prediction", f"Model puts default risk above {level:.0%}" + (" again" if again else ""), f"Estimated 12-month default probability {fz[p]:.1%}" + (f", from {before:.1%} a quarter earlier." if before is not None else ". Already above this level when the scores begin.") + " An estimate, not an outcome.",
                       decision_date(state, p), None, decision_date(state, p), sev, p, [dict(type="model", id=state.model_version, label="Evaluation model, frozen"), *([dict(type="statement", id=None, label=f"Accounts available that day: {rp}, received {ra or 'date not recorded'}", period=rp)] if rp else [])], level=level, value=fz[p], based_on=rp, based_on_received=ra,
                       date_note="The estimate used only what had been received by this date.")
            elif not up:
                start = None
        run[level] = start
        for c in crossings:
            c["held"] = c["held"] or c["level"] == level and c["period"] == start
    last = seq[-1]
    first = next((run[lv] for lv, _ in LEVELS if run[lv]), None)
    peak = max(seq, key=lambda p: fz[p])
    return dict(available=True, first_elevated=dict(period=first, on=decision_date(state, first), value=fz[first], level=LEVELS[0][0], based_on=_s(state.metric(gid, first, "reported_period")), received=_s(state.metric(gid, first, "reported_at"))) if first else None,
                crossings=sorted(crossings, key=lambda c: (c["on"], c["level"])), starts=dict(period=seq[0], on=decision_date(state, seq[0]), value=fz[seq[0]]), latest=dict(period=last, value=fz[last], on=decision_date(state, last)), peak=dict(period=peak, value=fz[peak]), trained_to=state.frozen["trained_to"], valid_from=state.frozen["valid_from"],
                note=f"Scores of a model trained on decisions up to {state.frozen['trained_to']} and calibrated on {state.frozen['calibrated_on'][0]} to {state.frozen['calibrated_on'][1]}. They begin in {state.frozen['valid_from']}.")


def build(s: Session, state, gid: int, quarters: int = 12) -> dict:
    b = state.book
    if gid not in b.groups.index:
        raise KeyError(gid)
    periods = [p for p in b.periods if p <= state.as_of][-quarters:]
    start = period_end(shift_period(periods[0], -1))
    st = _statements(state, gid)
    ev = _Events(state, gid, start)
    _observed(ev, st, periods)
    restated = _restatements(ev, s)
    _rules_and_model(ev, periods)
    detection = _model(ev, periods)
    order = {"observed": 0, "calculated": 1, "model": 2}
    rows = sorted(ev.rows, key=lambda e: (e["happened_on"] or e["reported_on"] or e["known_on"], order[e["kind"]], e["title"]))
    receipts = [dict(period=p, period_end=period_end(p), received_on=_s(st.at[p, "received_date"]), quality=st.at[p, "quality_status"], days=(date.fromisoformat(st.at[p, "received_date"]) - date.fromisoformat(period_end(p))).days if _s(st.at[p, "received_date"]) else None, statement_id=_int(st.at[p, "id"]),
                     source_document_id=_int(st.at[p, "source_document_id"])) for p in periods if p in st.index]
    serious = sorted((e for e in rows if e["severity"] in ("high", "critical") and e["kind"] != "model" and e["known_on"]), key=lambda e: (e["known_on"], e["happened_on"] or ""))
    outcome = next((e for e in rows if e.get("event_type") == "default"), None)
    first = detection.get("first_elevated")
    evidence_before = [e for e in serious if first and e["known_on"] <= first["on"]]
    gaps = []
    if not len(st):
        gaps.append(dict(item="No accounts from the borrower", why="We do not lend to this company directly, so figures come from fund reports and carry no debt schedule or covenant terms."))
    if not len(b.events[b.events["group_id"] == gid]):
        gaps.append(dict(item="No credit event on record", why="No breach, waiver, default or management change is on file. That is an absence of records, not proof that nothing happened."))
    if not restated:
        gaps.append(dict(item="No restated accounts", why="Every quarter shown is the first version received. A restatement would appear here with both versions."))
    gaps.append(dict(item="Rules cover eight quarters", why=f"Calculated and model alerts are stored from {sorted(state.signals_df['period'].unique())[0]} on. Earlier crossings are visible in the curves only."))
    pd_now = float(state.pd_asof[gid]) if gid in state.pd_asof.index else None
    return dict(group_id=gid, name=b.group_name(gid), periods=[dict(period=p, period_end=period_end(p), decided_on=decision_date(state, p)) for p in periods], as_of=state.as_of, knowledge_date=b.knowledge_date, start=start, series=_series(state, gid, periods), events=rows, receipts=receipts,
                counts={k: sum(e["kind"] == k for e in rows) for k in order}, restatements=restated, gaps=gaps,
                detection=dict(detection, first_evidence=dict(id=serious[0]["id"], title=serious[0]["title"], kind=serious[0]["kind"], on=serious[0]["known_on"], happened_on=serious[0]["happened_on"]) if serious else None, evidence_at_detection=[e["id"] for e in evidence_before],
                               outcome=dict(id=outcome["id"], title=outcome["title"], on=outcome["happened_on"]) if outcome else None),
                prediction=dict(value=pd_now, made_on=b.knowledge_date, horizon_ends=period_end(shift_period(state.as_of, 4)), model_version=state.model_version, note="An estimate for the next 12 months. The outcome is not known.") if pd_now is not None and str(b.groups.at[gid, "status"]) != "default" else None,
                kinds=dict(observed="A source record says so.", calculated="Arithmetic on source records crossed a stated rule.", model="An estimate by a statistical model. Not an outcome."))
