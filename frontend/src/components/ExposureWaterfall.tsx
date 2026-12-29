// Connected exposure as a ledger: one row per step, all on one money scale, each step beginning where the last one ended.
import { scaleLinear } from "d3-scale";
import { ChevronDown, ChevronRight, TriangleAlert } from "lucide-react";
import { useRef, useState } from "react";
import { money, pct, tick } from "../lib/format";
import type { ConnectedGroup, Limits, Waterfall, WaterfallComponent, WaterfallStep } from "../types";
import { LimitTag } from "./evidence";

export interface Pick { step: string; component?: string }

const FILL: Record<string, string> = { direct: "direct", other: "direct soft", lookthrough: "fund", unlinked: "fund soft", connected: "conn" };

/** Right-hand end of the scale. The limits are drawn only when they are near enough to compare with the bars. */
export function scaleEnd(total: number, limits: Limits, scope: "book" | "company"): { max: number; lines: { at: number; label: string; kind: "threshold" | "limit" }[] } {
  if (scope === "book") return { max: total * 1.03 || 1, lines: [] };
  const { threshold: t, limit: l } = limits;
  const near = total >= l.amount * 0.3;
  const max = Math.max(total, near ? l.amount : total >= t.amount * 0.3 ? t.amount : 0) * 1.05 || 1;
  return { max, lines: [{ at: t.amount, label: `${pct(t.pct, 0)} threshold ${money(t.amount, 0)}`, kind: "threshold" as const }, { at: l.amount, label: `${pct(l.pct, 0)} limit ${money(l.amount, 0)}`, kind: "limit" as const }].filter((x) => x.at <= max) };
}

function Axis({ max, lines }: { max: number; lines: { at: number; label: string; kind: string }[] }) {
  const ticks = scaleLinear().domain([0, max]).ticks(6).filter((t) => t > 0);
  return (
    <div className="wf-cell wf-axis" aria-hidden="true">
      {ticks.map((t) => <span key={t} className="tick" style={{ left: `${(t / max) * 100}%` }}>{tick(t)}</span>)}
      {lines.map((l) => <span key={l.label} className={`lim ${l.kind}`} style={{ left: `${(l.at / max) * 100}%` }}><b>{l.label}</b></span>)}
    </div>
  );
}

function Guides({ max, lines }: { max: number; lines: { at: number; kind: string }[] }) {
  return <>{scaleLinear().domain([0, max]).ticks(6).filter((t) => t > 0).map((t) => <i key={t} className="guide" style={{ left: `${(t / max) * 100}%` }} />)}{lines.map((l) => <i key={l.kind} className={`guide ${l.kind}`} style={{ left: `${(l.at / max) * 100}%` }} />)}</>;
}

export function ExposureWaterfall({ w, picked, onPick, compact = false }: { w: Waterfall; picked?: Pick | null; onPick?: (p: Pick) => void; compact?: boolean }) {
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [tip, setTip] = useState<{ x: number; y: number; c: WaterfallComponent; s: WaterfallStep } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const total = w.headline.total, one = w.scope === "company";
  const { max, lines } = scaleEnd(total, w.limits, w.scope);
  const x = (v: number) => `${(v / max) * 100}%`;
  const hover = (e: React.MouseEvent, c: WaterfallComponent, s: WaterfallStep) => { const r = box.current!.getBoundingClientRect(); setTip({ x: Math.min(e.clientX - r.left, r.width - 260), y: e.clientY - r.top, c, s }); };
  const offLimit = w.scope === "company" && !lines.some((l) => l.kind === "limit");
  return (
    <div className={`wf ${w.scope}${compact ? " compact" : ""}`} ref={box} onMouseLeave={() => setTip(null)}>
      <div className="wf-row wf-head">
        <span>Step</span><Axis max={max} lines={lines} /><span className="r">Amount</span>{one && <span className="r">of Tier 1</span>}<span className="r">Records</span>
      </div>
      {w.steps.map((s, k) => {
        const flat = s.kind === "subtotal" || s.kind === "total";
        const isOpen = !!open[s.key];
        const can = !compact && s.components.length > 0;
        const next = w.steps[k + 1];
        let at = s.start;
        return (
          <div key={s.key} className={`wf-step${picked?.step === s.key ? " on" : ""}`}>
            <div className={`wf-row ${s.kind}`}>
              <div className="wf-label">
                {can ? <button className="twist" aria-expanded={isOpen} aria-label={`${isOpen ? "Hide" : "Show"} what makes up ${s.label}`} onClick={() => setOpen({ ...open, [s.key]: !isOpen })}>{isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}</button> : <span className="twist" />}
                {onPick && !flat ? <button className="linkbtn name" onClick={() => onPick({ step: s.key })}>{s.label}</button> : <b>{s.label}</b>}
                {s.basis === "inference" && !flat && <span className="kind inference" title="The amounts are records. That the companies belong together is an inference.">inferred</span>}
              </div>
              <div className="wf-cell" role="img" aria-label={`${s.label}: ${money(s.amount)}${flat ? "" : `, from ${money(s.start)} to ${money(s.end)}`}`}>
                <Guides max={max} lines={lines} />
                {k > 0 && !flat && <i className="link in" style={{ left: x(s.start) }} />}
                {next && <i className="link out" style={{ left: x(s.end) }} />}
                {flat ? <div className={`bar ${s.kind}`} style={{ left: 0, width: x(s.end) }} /> : s.components.map((c) => {
                  const left = at; at += c.amount;
                  return <div key={c.key} className={`bar ${FILL[s.key] || "fund"}${picked?.component === c.key ? " picked" : ""}`} style={{ left: x(left), width: `max(2px, calc(${x(c.amount)} - 1px))` }}
                    onMouseMove={(e) => hover(e, c, s)} onMouseLeave={() => setTip(null)} onClick={() => onPick?.({ step: s.key, component: c.key })} />;
                })}
                {!flat && s.attention.amount > 0 && <div className="att" style={{ left: x(s.start), width: x(s.attention.amount) }} title={`${money(s.attention.amount)} on ${s.attention.records} records that need a check`} />}
              </div>
              <span className="r num"><b>{s.kind === "add" ? "+" : ""}{money(s.amount)}</b></span>
              {one && <span className="r num">{pct(s.pct_tier1)}</span>}
              <span className="r num">{s.records.toLocaleString("en-US")}{!flat && s.attention.records > 0 && <span className="flagged" title={`${s.attention.records} records need a check`}><TriangleAlert size={11} aria-hidden="true" />{s.attention.records}<span className="sr-only"> need a check</span></span>}</span>
            </div>
            {isOpen && (() => { let c0 = s.start; return s.components.map((c) => {
              const left = c0; c0 += c.amount;
              return (
                <div key={c.key} className={`wf-row part${picked?.component === c.key ? " on" : ""}`}>
                  <div className="wf-label"><button className="linkbtn" onClick={() => onPick?.({ step: s.key, component: c.key })}>{c.label}</button></div>
                  <div className="wf-cell"><Guides max={max} lines={lines} /><div className={`bar ${FILL[s.key] || "fund"}`} style={{ left: x(left), width: `max(2px, ${x(c.amount)})` }} onMouseMove={(e) => hover(e, c, s)} onMouseLeave={() => setTip(null)} onClick={() => onPick?.({ step: s.key, component: c.key })} /></div>
                  <span className="r num">{money(c.amount)}</span>{one && <span className="r num muted">{s.amount ? pct(c.amount / s.amount, 0) : "—"} of step</span>}
                  <span className="r num">{c.records}{c.attention.records > 0 && <span className="flagged"><TriangleAlert size={11} aria-hidden="true" />{c.attention.records}<span className="sr-only"> need a check</span></span>}</span>
                </div>
              );
            }); })()}
          </div>
        );
      })}
      <div className="wf-foot">
        <span><i className="sw direct" />Direct</span><span><i className="sw fund" />Through funds</span>{w.scope === "company" && <span><i className="sw conn" />Connected companies</span>}<span><i className="sw att" />Records that need a check</span>{onPick && <span className="muted">Select a step to open the records behind it.</span>}
        {offLimit && <span className="muted">The {pct(w.limits.limit.pct, 0)} limit, {money(w.limits.limit.amount, 0)}, lies beyond this scale.</span>}
      </div>
      {tip && (
        <div className="tooltip" style={{ left: tip.x, top: tip.y }} role="status">
          <div className="tt-h">{tip.c.label}</div>
          <div className="tt-r"><span>Amount</span><b>{money(tip.c.amount)}</b></div>
          <div className="tt-r"><span>Share of the total</span><b>{total ? pct(tip.c.amount / total) : "—"}</b></div>
          <div className="tt-r"><span>Records</span><b>{tip.c.records}</b></div>
          {tip.c.attention.records > 0 && <div className="tt-r"><span>Need a check</span><b>{tip.c.attention.records}</b></div>}
        </div>
      )}
    </div>
  );
}

/** Connected groups on the scale of the limit that applies to them. */
export function GroupLimits({ groups, limits, onOpen, max: rows, compact = false }: { groups: ConnectedGroup[]; limits: Limits; onOpen: (gid: number) => void; max?: number; compact?: boolean }) {
  const max = Math.max(limits.limit.amount, ...groups.map((g) => g.total)) * 1.04;
  const lines = [{ at: limits.threshold.amount, label: `${pct(limits.threshold.pct, 0)} threshold`, kind: "threshold" }, { at: limits.limit.amount, label: `${pct(limits.limit.pct, 0)} limit`, kind: "limit" }];
  return (
    <div className={`wf groups${compact ? " tight" : ""}`}>
      <div className="wf-row wf-head"><span>Connected group</span><Axis max={max} lines={lines} /><span className="r">Amount</span>{!compact && <><span className="r">of Tier 1</span><span className="r">Status</span></>}</div>
      {groups.slice(0, rows).map((g) => (
        <div key={g.lead_group_id} className="wf-step"><div className="wf-row">
          <div className="wf-label"><span><button className="linkbtn name" onClick={() => onOpen(g.lead_group_id)}>{g.members[0].name}</button><span className="sub" title={g.members.length > 1 ? g.members.map((m) => m.name).join(", ") : undefined}>{g.members.length > 1 ? `with ${g.members.slice(1).map((m) => m.name).join(", ")}` : "on its own"}</span></span></div>
          <div className="wf-cell" role="img" aria-label={`${g.name}: ${money(g.direct)} direct, ${money(g.through_funds)} through funds`}>
            <Guides max={max} lines={lines} />
            {g.direct > 0 && <div className="bar direct" style={{ left: 0, width: `calc(${(g.direct / max) * 100}% - 1px)` }} title={`Direct ${money(g.direct)}`} />}
            {g.through_funds > 0 && <div className="bar fund" style={{ left: `${(g.direct / max) * 100}%`, width: `${(g.through_funds / max) * 100}%` }} title={`Through funds ${money(g.through_funds)}`} />}
          </div>
          <span className="r num"><b>{money(g.total)}</b>{compact && <span className="sub">{pct(g.pct_tier1)} of Tier 1</span>}</span>{!compact && <><span className="r num">{pct(g.pct_tier1)}</span>
          <span className="r"><LimitTag s={g.status} title={g.hidden_by_direct_view ? `Only visible with look-through: direct claims are ${pct(g.direct_pct_tier1)} of Tier 1` : undefined} />{g.hidden_by_direct_view && <span className="sub">hidden in a direct view</span>}</span></>}
        </div></div>
      ))}
    </div>
  );
}
