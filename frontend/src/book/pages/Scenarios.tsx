// "What if?" on reported positions: chosen markdowns, plain arithmetic, no probabilities. The result never mixes with the record.
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronDown, Plus, RotateCcw, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../../api";
import { useSettled } from "../../lib/hooks";
import { ErrorBox, Loading } from "../../components/ui";
import { CompanyPicker } from "../CompanyPicker";
import { useBook } from "../context";
import { Num } from "../evidence";
import { COMPANY_KINDS, day, pct, plural, shortName, money, type Figure, type Filing } from "../model";
import { PageHead } from "../parts";

export interface Assume { kinds: Record<string, number>; industry: string; industryCut: number; company: { key: string; name: string } | null; companyCut: number; due: string; dueCut: number; venture: boolean; shift: number }
export const NONE: Assume = { kinds: {}, industry: "", industryCut: 0, company: null, companyCut: 0, due: "", dueCut: 0, venture: true, shift: 0 };
interface Result {
  baseline: Record<"investments" | "net_assets" | "leverage", Figure>; result: Record<"investments" | "change" | "net_assets" | "leverage", Figure>; names: number; positions: number;
  contributors: { key: string | null; name: string; change: number; direct: number; venture: number }[]; by_kind: { kind: string; label: string; change: number }[];
  venture: { available: boolean; included: boolean; share: number | null; loss_inside: number }; income: { shift: number; change: Figure; covered: number | null; loans: number; left_out: number }; limits: string[]; filing: Filing; dated: boolean; industries: string[]; kinds: { kind: string; label: string; value: number }[];
}
const DEBT = ["first_lien", "second_lien", "junior"];

/** What is sent to the calculation. Anything left at zero is not an assumption and is not sent. */
export function body(a: Assume, period: string) {
  return {
    period, markdown: Object.fromEntries(Object.entries(a.kinds).filter(([, v]) => v > 0)), venture: a.venture, rate_shift: a.shift,
    ...(a.industry && a.industryCut ? { industry: a.industry, industry_markdown: a.industryCut } : {}), ...(a.company && a.companyCut ? { issuer: a.company.key, issuer_markdown: a.companyCut } : {}),
    ...(a.due && a.dueCut ? { due_before: a.due, due_markdown: a.dueCut } : {}),
  };
}
const inAYear = (period: string) => `${Number(period.slice(0, 4)) + 1}${period.slice(4)}`;

export function Scenarios() {
  const { pid, period, known, company, jv } = useBook();
  const [params] = useSearchParams();
  const start = params.get("company");
  const [a, setA] = useState<Assume>(() => (start ? { ...NONE, company: { key: start, name: company?.key === start ? company.name : "The chosen company" }, companyCut: 0.5 } : NONE));
  const [more, setMore] = useState<string[]>(start ? ["company"] : []);
  const [split, setSplit] = useState(false);
  useEffect(() => { if (start && company?.key === start) setA((o) => (o.company?.key === start ? { ...o, company } : o)); }, [start, company]);
  const send = useSettled(useMemo(() => body(a, period), [a, period]), 180);
  const q = useQuery({ queryKey: ["book", pid, "scenario", known, send], queryFn: () => api.post<Result>(`/api/portfolios/${pid}/scenario${known ? `?known=${known}` : ""}`, send), placeholderData: keepPreviousData });
  const since = useQuery({ queryKey: ["markets", "since", period], queryFn: () => api.get<{ rows: { id: string; change: number; now: { at: string } }[] }>(`/api/markets/since?day=${period}`), staleTime: 300_000 });
  const sofr = since.data?.rows.find((r) => r.id === "sofr");
  const set = (p: Partial<Assume>) => setA((o) => ({ ...o, ...p }));
  const d = q.data, loans = Math.max(...DEBT.map((k) => a.kinds[k] || 0)), held = d?.kinds || [];
  const cutLoans = (v: number) => set({ kinds: { ...a.kinds, ...Object.fromEntries(DEBT.map((k) => [k, v])) } });
  const any = !!d && (d.positions > 0 || a.shift !== 0), drop = (k: string, p: Partial<Assume>) => { setMore((m) => m.filter((x) => x !== k)); set(p); };
  const presets: [string, Assume, string[]][] = [
    ["Every loan 5% lower", { ...NONE, kinds: Object.fromEntries(DEBT.map((k) => [k, 0.05])) }, []],
    // only what this portfolio has: some lenders hold no equity, and some reports print no maturities
    ...((d?.kinds || []).some((k) => k.kind === "equity") ? [["Equity written off", { ...NONE, kinds: { equity: 1 } }, []] as [string, Assume, string[]]] : []),
    ...(d?.dated ? [["Loans due within a year lose 25%", { ...NONE, due: inAYear(period), dueCut: 0.25 }, ["due"]] as [string, Assume, string[]]] : []),
    ["Reference rates 1 point lower", { ...NONE, shift: -0.01 }, []],
    // the move that really happened after the balance date, read from the stored SOFR history
    ...(sofr && Math.abs(sofr.change) >= 0.05 && Math.abs(sofr.change) <= 5 ? [[`SOFR as it moved since: ${sofr.change > 0 ? "+" : "−"}${Math.abs(sofr.change).toFixed(2)} pt`, { ...NONE, shift: Number((sofr.change / 100).toFixed(4)) }, []] as [string, Assume, string[]]] : []),
  ];
  return (
    <div className="page">
      <PageHead title="What if values fell?">Choose markdowns and see what they would do to the positions reported at {day(period)}. This is arithmetic on your assumptions. It is not a forecast and carries no probability.</PageHead>
      <div className="studio">
        <section className="assume" aria-label="Assumptions">
          <div className="panel-head"><h2>Assumptions</h2>{(any || more.length > 0) && <button type="button" className="btn sm ghost" onClick={() => { setA(NONE); setMore([]); setSplit(false); }}><RotateCcw size={12} aria-hidden="true" />Reset</button>}</div>
          <div className="presets" role="group" aria-label="Starting points">{presets.map(([label, v, open]) => <button key={label} type="button" className="tag" onClick={() => { setA(v); setMore(open); setSplit(false); }}>{label}</button>)}</div>
          {!split ? <Cut label="All loans" value={loans} onChange={cutLoans} /> : DEBT.filter((k) => held.some((x) => x.kind === k)).map((k) => <Cut key={k} label={COMPANY_KINDS[k]} note={money(held.find((x) => x.kind === k)?.value)} value={a.kinds[k] || 0} onChange={(v) => set({ kinds: { ...a.kinds, [k]: v } })} />)}
          <Cut label="Equity" note={money(held.find((x) => x.kind === "equity")?.value)} value={a.kinds.equity || 0} onChange={(v) => set({ kinds: { ...a.kinds, equity: v } })} />
          <button type="button" className="more-btn" aria-expanded={split} onClick={() => setSplit((v) => !v)}>{split ? "One value for all loans" : "Separate loan types"}<ChevronDown size={14} className={split ? "up" : ""} aria-hidden="true" /></button>
          {more.includes("industry") && (
            <Cut label="One industry" value={a.industryCut} onChange={(v) => set({ industryCut: v })} onRemove={() => drop("industry", { industry: "", industryCut: 0 })}>
              <select className="select" aria-label="Industry" value={a.industry} onChange={(e) => set({ industry: e.target.value, industryCut: a.industryCut || 0.2 })}><option value="">Choose an industry</option>{(d?.industries || []).map((x) => <option key={x}>{x}</option>)}</select>
            </Cut>
          )}
          {more.includes("company") && (
            <Cut label={a.company ? shortName(a.company.name) : "One company"} value={a.companyCut} onChange={(v) => set({ companyCut: v })} onRemove={() => drop("company", { company: null, companyCut: 0 })}>
              {!a.company && <CompanyPicker heldOnly placeholder="Choose a company" onPick={(c) => set({ company: c, companyCut: a.companyCut || 0.5 })} />}
            </Cut>
          )}
          {more.includes("due") && (
            <Cut label="Loans due by" value={a.dueCut} onChange={(v) => set({ dueCut: v })} onRemove={() => drop("due", { due: "", dueCut: 0 })}>
              <input className="input" type="date" aria-label="Due by" value={a.due} min={period} onChange={(e) => set({ due: e.target.value })} />
            </Cut>
          )}
          <div className="adders">
            {[["industry", "One industry"], ["company", "One company"], ["due", "Loans due soon"]].filter(([k]) => !more.includes(k) && (k !== "industry" || !!d?.industries.length) && (k !== "due" || d?.dated)).map(([k, label]) => (
              <button key={k} type="button" className="btn sm ghost" onClick={() => { setMore((m) => [...m, k]); if (k === "due") set({ due: inAYear(period), dueCut: 0.2 }); }}><Plus size={12} aria-hidden="true" />{label}</button>
            ))}
          </div>
          <div className="assume-row">
            <span id="shift">Reference rates</span>
            <div className="seg" role="group" aria-labelledby="shift">{[...new Set([-0.02, -0.01, 0, 0.01, 0.02, a.shift])].sort((x, y) => x - y).map((v) => <button key={v} type="button" className={a.shift === v ? "on" : ""} aria-pressed={a.shift === v} onClick={() => set({ shift: v })}>{v === 0 ? "Same" : `${v > 0 ? "+" : "−"}${Number(Math.abs(v * 100).toFixed(2))} pt`}</button>)}</div>
          </div>
          {jv && <label className="assume-row check"><span>Include loans inside the joint venture</span><input type="checkbox" checked={a.venture} onChange={(e) => set({ venture: e.target.checked })} /></label>}
        </section>
        <section className={`outcome${q.isPlaceholderData ? " stale" : ""}`} aria-label="Result" aria-live="polite">
          {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !d ? <Loading lines={6} height={20} /> : <Outcome d={d} any={any} />}
        </section>
      </div>
    </div>
  );
}

function Cut({ label, note, value, onChange, onRemove, children }: { label: string; note?: string; value: number; onChange: (v: number) => void; onRemove?: () => void; children?: React.ReactNode }) {
  return (
    <div className="cut">
      <div><span>{label}{note && <small className="num"> {note}</small>}</span><b className="num">{value ? `−${pct(value, 0)}` : "no change"}</b>{onRemove && <button type="button" className="iconbtn" aria-label={`Remove ${label}`} onClick={onRemove}><X size={13} /></button>}</div>
      {children}
      <input type="range" min={0} max={100} step={1} value={Math.round(value * 100)} aria-label={`${label}: markdown in percent`} style={{ "--at": `${value * 100}%` } as React.CSSProperties} onChange={(e) => onChange(Number(e.target.value) / 100)} />
    </div>
  );
}

function Outcome({ d, any }: { d: Result; any: boolean }) {
  const { me } = useBook();
  const [all, setAll] = useState(false);
  const known = d.baseline.net_assets.value !== null, base = known ? d.baseline.net_assets.value : d.baseline.investments.value, after = known ? d.result.net_assets.value : d.result.investments.value, change = d.result.change.value || 0, top = Math.max(base || 0, after || 0, 1), worst = Math.min(...d.contributors.map((c) => c.change), -1);
  const rows = all ? d.contributors : d.contributors.slice(0, 6);
  return (
    <>
      <div className="versus">
        <div><span>{known ? "Net assets as reported" : "Investments as reported"}</span><Num f={known ? d.baseline.net_assets : d.baseline.investments} /><i className="base" style={{ width: `${(100 * Math.max(base || 0, 0)) / top}%` }} /></div>
        <div><span>Under your assumptions</span><Num f={known ? d.result.net_assets : d.result.investments} /><i className="stress" style={{ width: `${(100 * Math.max(after || 0, 0)) / top}%` }} /></div>
        <dl>
          <div><dt>Change</dt><dd>{change ? <><Num f={d.result.change} text={money(change, { sign: true })} />{base && <small>{pct(change / base)} of {known ? "net assets" : "investments"}</small>}</> : "none"}</dd></div>
          {d.baseline.leverage.value !== null && <div><dt>Borrowings over net assets</dt><dd>{after !== null && after <= 0 ? "net assets used up" : <><Num f={d.baseline.leverage} /> <span className="muted">to</span> <Num f={d.result.leverage} /></>}</dd></div>}
          {d.income.shift !== 0 && <div><dt>Interest received in a year</dt><dd>{d.income.change.value === null ? "not available" : <Num f={d.income.change} text={money(d.income.change.value, { sign: true })} />}<small>{plural(d.income.loans, "loan")}, {pct(d.income.covered, 0)} of loan value; own borrowing costs left out</small></dd></div>}
        </dl>
      </div>
      {!any && <p className="muted">Nothing is assumed yet. Move a slider or take a starting point.</p>}
      {d.contributors.length > 0 && change !== 0 && (
        <section>
          <div className="panel-head"><h2>Where it comes from</h2><span className="muted small">{plural(d.names, "company", "companies")}, {plural(d.positions, "position")}</span></div>
          <ul className="contrib">{rows.map((c) => (
            <li key={c.key || c.name} title={c.venture ? `Direct ${money(c.direct)}, through the venture ${money(c.venture)}` : undefined}><span className="who">{shortName(c.name)}</span><span className="track" aria-hidden="true"><i className="direct" style={{ width: `${(100 * c.direct) / worst}%` }} /><i className="through" style={{ width: `${(100 * c.venture) / worst}%` }} /></span><span className="num">{money(c.change)}</span></li>
          ))}</ul>
          {d.contributors.length > 6 && <button type="button" className="more-btn" onClick={() => setAll((v) => !v)}>{all ? "Show fewer" : `Show the ${d.contributors.length} largest`}</button>}
          <p className="panel-note">{d.by_kind.map((k) => `${COMPANY_KINDS[k.kind] || k.label} ${money(k.change)}`).join(", ")}.</p>
        </section>
      )}
      <details className="more limits"><summary>What this leaves out</summary><ul>{d.limits.map((l) => <li key={l}>{l}</li>)}{d.venture.included && d.venture.share && <li>Losses inside the joint venture reach {me} at its ownership share of {pct(d.venture.share, 2)}, and never beyond what it has invested there.</li>}</ul></details>
    </>
  );
}
