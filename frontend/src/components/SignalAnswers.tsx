import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { money, pct, periodLabel, stamp } from "../lib/format";

const BASIS: Record<string, string> = {
  observed: "Observed in a source record.", calculated: "Calculated from source records.", model: "Estimated by a statistical model.",
  reconciliation: "Found by comparing independent sources.",
};

/** How often this kind of alert was right in the backtest, in words. */
export function reliabilityText(r: any): string {
  if (!r) return "Not measured: this rule never fired in the backtest quarters.";
  if (r.against_planted_cases) {
    const p = r.against_planted_cases;
    return `Right in ${p.correct} of ${p.alerts} alerts on hidden financing placed in the test data; it found ${pct(p.recall, 0)} of the affected quarters.`;
  }
  if (!String(r.target).startsWith("default")) return `Not judged on defaults: it points to ${r.target}, which the backtest cannot score.`;
  if (r.verdict === "too few cases to judge") return `Too few cases to judge: ${r.alerts} alerts on ${r.companies} companies.`;
  const base = `${pct(r.precision, 0)} of ${r.alerts} alerts were followed by default within four quarters (95% range ${pct(r.precision_ci?.[0], 0)} to ${pct(r.precision_ci?.[1], 0)})`;
  if (r.verdict.startsWith("informative")) return `${base}, ${r.lift.toFixed(1)} times the average rate.`;
  return `${base}. That cannot be told apart from the average rate, so treat it as a prompt to look, not as a warning of default.`;
}

export function evidenceLink(e: any, gid: number): string {
  if (e.type === "ledger") return `/exposure?group_id=${gid}&line=${e.id}`;
  if (e.type === "trade" || e.type === "holdings" || e.type === "holding") return `/entities?node=G${gid}`;
  if (e.type === "model") return "/models";
  if (e.type === "facility_balances" || e.type === "facility") return `/obligor/${gid}?tab=exposure`;
  if (e.type === "statement") return `/obligor/${gid}?tab=financials`;
  return `/obligor/${gid}?tab=evidence`;
}

/** The questions every alert has to answer before it deserves an analyst's time. */
export function SignalAnswers({ s, gid, who, ead }: { s: any; gid: number; who: string; ead: number | null | undefined }) {
  const since = s.first_seen || s.since;
  const row = (q: string, a: ReactNode) => <><dt>{q}</dt><dd>{a}</dd></>;
  return (
    <dl className="answers">
      {row("What changed", s.detail || s.title)}
      {row("When", <>First raised {periodLabel(since)}; latest information dated {stamp(s.observed_at, false)}.</>)}
      {row("Who", <>{who}{ead ? <>, our exposure {money(ead)}</> : null}.</>)}
      {row("Why it matters", s.why)}
      {row("Evidence", <>{BASIS[s.basis] || ""}{s.rule ? <> Rule: {s.rule}.</> : null} {s.evidence?.length ? s.evidence.slice(0, 6).map((e: any, i: number) => <span key={`${e.type}${e.id}${i}`}>{i > 0 && "; "}<Link className="ext" to={evidenceLink(e, gid)}>{e.label}</Link></span>) : "No record is attached."}</>)}
      {row("Reliability", <>{reliabilityText(s.reliability)} {s.uncertainty}</>)}
      {row("Look into", s.next)}
    </dl>
  );
}
