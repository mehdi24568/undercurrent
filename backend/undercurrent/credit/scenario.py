"""What the reported portfolio would be worth under assumptions the user states.

Arithmetic only. A markdown is a percentage the user chooses, applied to reported fair values. There is no probability,
no loss estimate and no correlation in here, because the filings hold nothing such a model could be tested against.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from . import reading as rd
from .views import CALCULATED, MODELLED, Report, fig, total


@dataclass
class Assumptions:
    markdown: dict[str, float] = field(default_factory=dict)  # instrument class → share of fair value lost
    industry: str | None = None
    industry_markdown: float = 0.0
    issuer: str | None = None
    issuer_markdown: float = 0.0
    due_before: str | None = None
    due_markdown: float = 0.0
    venture: bool = True
    rate_shift: float = 0.0  # parallel move of reference rates, as a fraction (0.01 = one percentage point)


def run(r: Report, a: Assumptions) -> dict:
    pass_through = r.ownership.value if r.ownership else None
    use_jv = a.venture and bool(r.jv) and pass_through is not None
    rows, unpriced = [], 0

    def cut(p, kind) -> tuple[float, str | None]:
        """The largest assumption that applies. Assumptions do not stack, so no position is marked down twice."""
        options = [(a.markdown.get(kind, 0.0), rd.KINDS[kind])]
        if a.industry and p.industry == a.industry:
            options.append((a.industry_markdown, a.industry))
        if a.issuer and p.issuer_key == a.issuer:
            options.append((a.issuer_markdown, r.name(p.issuer_key)))
        if a.due_before and p.maturity and p.maturity <= a.due_before and kind in rd.DEBT:
            options.append((a.due_markdown, f"due by {a.due_before}"))
        best = max(options, key=lambda o: o[0])
        return best if best[0] > 0 else (0.0, None)

    for p in r.own_direct:
        share, why = cut(p, p.kind)
        if p.fair_value is None:
            unpriced += 1
            continue
        if share:
            rows.append(dict(id=p.id, issuer=p.issuer_key, name=r.name(p.issuer_key), identifier=p.identifier, kind=p.kind, held="direct", baseline=p.fair_value, share=share, why=why, change=-p.fair_value * share))
    inside = 0.0
    if use_jv:
        for p in r.jv:
            share, why = cut(p, p.kind)
            if share and p.fair_value is not None:
                loss = p.fair_value * share
                inside += loss
                rows.append(dict(id=p.id, issuer=p.issuer_key, name=r.name(p.issuer_key), identifier=p.identifier, kind=p.kind, held="venture", baseline=p.fair_value, share=share, why=why, change=-loss * pass_through))
        raw = sum(x["change"] for x in rows if x["held"] == "venture")
        if -raw > r.stake_value > 0:  # the owners cannot lose more than they have in the venture
            for x in rows:
                if x["held"] == "venture":
                    x["change"] *= r.stake_value / -raw
    if a.markdown.get("venture"):
        for p in r.stake:
            if p.fair_value:
                rows.append(dict(id=p.id, issuer=p.issuer_key, name=r.name(p.issuer_key), identifier=p.identifier, kind="venture", held="direct", baseline=p.fair_value, share=a.markdown["venture"],
                                 why=rd.KINDS["venture"], change=-p.fair_value * a.markdown["venture"]))
    fv, change = total(r.own), sum(x["change"] for x in rows)
    by_name: dict[str, dict] = defaultdict(lambda: dict(change=0.0, direct=0.0, venture=0.0))
    by_kind: dict[str, float] = defaultdict(float)
    for x in rows:
        g = by_name[x["issuer"] or x["identifier"]]
        g.update(key=x["issuer"], name=x["name"])
        g["change"] += x["change"]
        g["direct" if x["held"] == "direct" else "venture"] += x["change"]
        by_kind["through" if x["held"] == "venture" else x["kind"]] += x["change"]
    debt, f = r.facts.get("LongTermDebt"), r.filing
    after = r.nav + change if r.nav is not None else None
    base_lev, new_lev = (debt / r.nav if debt and r.nav else None), (debt / after if debt and after and after > 0 else None)
    how = "Reported fair values multiplied by the markdowns you chose"
    limits = ["Values are the holder's own estimates; the records give no market price for these loans.",
              "Every other asset and all borrowings are held constant. Taxes, fees and hedges are ignored.",
              "Markdowns do not stack: each position takes the largest one that applies to it.",
              "The amounts are not a forecast and carry no probability."]
    if unpriced:
        limits.append(f"{unpriced} positions have no stated fair value and stay out of the calculation.")
    if r.jv and not use_jv:
        limits.append("Losses inside the joint venture are left out" + ("." if pass_through else ": the ownership share for this date is not in the stored records."))
    return dict(
        baseline=dict(investments=fig(fv, "money", CALCULATED, "Investments at fair value", "Sum of the reported positions", filing=f), net_assets=fig(r.nav, "money", "reported", "Net assets", filing=f),
                      leverage=fig(base_lev, "x", CALCULATED, "Borrowings over net assets", filing=f)),
        result=dict(investments=fig(fv + change, "money", MODELLED, "Investments after the assumptions", how), change=fig(change, "money", MODELLED, "Change in value", how, inputs=[[x["identifier"], x["change"], "money"] for x in sorted(rows, key=lambda x: x["change"])[:12]]),
                    net_assets=fig(after, "money", MODELLED, "Net assets after the assumptions", "Reported net assets plus the change in value", inputs=[["Net assets", r.nav, "money"], ["Change", change, "money"]]),
                    leverage=fig(new_lev, "x", MODELLED, "Borrowings over net assets", "Reported debt over the changed net assets")),
        contributors=sorted(by_name.values(), key=lambda g: g["change"])[:12], names=len(by_name), positions=len(rows),
        by_kind=[dict(kind=k, label="Through the joint venture" if k == "through" else rd.KINDS[k], change=v) for k, v in sorted(by_kind.items(), key=lambda kv: kv[1])],
        venture=dict(available=pass_through is not None, included=use_jv, share=pass_through, loss_inside=inside,
                     source=None if not r.ownership else dict(as_of=r.ownership.as_of, line=r.ownership.line_no)),
        income=rates(r, a.rate_shift, use_jv, pass_through), dated=any(p.maturity and p.kind in rd.DEBT for p in r.own_direct + r.jv), limits=limits)


def rates(r: Report, shift: float, use_jv: bool, pass_through: float | None) -> dict:
    """Change of a year's contractual interest when reference rates move in parallel.

    Only for loans whose filing states principal, all-in rate and spread, and whose rate is a dollar rate. The reference
    rate is what remains of the all-in rate after the spread; where a floor is stated, it holds.
    """
    done, left, change, covered, whole = 0, 0, 0.0, 0.0, 0.0
    for ps, weight in ((r.own_direct, 1.0), (r.jv if use_jv else [], pass_through or 0.0)):
        for p in ps:
            if p.kind not in rd.DEBT or p.fair_value is None:
                continue
            whole += p.fair_value * weight
            if not (p.principal and p.rate and p.spread and p.base_rate) or p.base_rate in rd.FOREIGN or p.rate <= p.spread:
                left += 1
                continue
            base = p.rate - p.spread
            moved = max(base + shift, p.floor or 0.0, 0.0)
            change += p.principal * (moved - base) * weight
            covered += p.fair_value * weight
            done += 1
    return dict(shift=shift, change=fig(change if done else None, "money", MODELLED, "Change in yearly interest", "Principal times the move of the reference rate, never below the stated floor",
                                        note="Interest received only. The company's own borrowing costs would move too and are not in this figure."),
                covered=covered / whole if whole else None, loans=done, left_out=left)
