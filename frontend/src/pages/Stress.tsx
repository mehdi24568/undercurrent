import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { ExceedanceChart } from "../components/charts";
import { Provenance } from "../components/evidence";
import { DriverSteps, LossShift, ShiftRows, TailList } from "../components/LossShift";
import { Drawer, Empty, ErrorBox, Fig, Kind, Loading, PanelHead } from "../components/ui";
import { BUCKET_LABELS, isNum, money, mult, pct, pdPct, signed, stamp } from "../lib/format";
import type { Drivers, TailContributor } from "../types";

interface Params {
  ebitda_shock_all: number; ebitda_shock: Record<string, number>; group_ebitda_shock: Record<string, number>; rate_shock_bp: number; spread_shock_bp: number; gdp_shock: number;
  lgd_addon: number; corr_mult: number; kappa: number; drawdown: number; collateral_shock: number; fund_nav_shock: number; fx_shock: number; default_groups: number[]; copula: string; df: number; seed: number;
}
export const START: Params = {
  ebitda_shock_all: -0.1, ebitda_shock: {}, group_ebitda_shock: {}, rate_shock_bp: 100, spread_shock_bp: 150, gdp_shock: -1, lgd_addon: 0, corr_mult: 1, kappa: 0.6, drawdown: 0.5,
  collateral_shock: 0, fund_nav_shock: 0, fx_shock: 0, default_groups: [], copula: "gaussian", df: 5, seed: 2026,
};
type Field = { k: keyof Params; label: string; lo: number; hi: number; step: number; f: (v: number) => string; off: number };
const p0 = (v: number) => pct(v, 0);
const bp = (v: number) => `${signed(v, 0)} bp`;
const FIELDS: [string, Field[]][] = [
  ["Borrowers and economy", [
    { k: "ebitda_shock_all", label: "EBITDA, all sectors", lo: -0.5, hi: 0.2, step: 0.01, f: p0, off: 0 },
    { k: "gdp_shock", label: "GDP growth", lo: -8, hi: 2, step: 0.5, f: (v) => signed(v, 1, " points"), off: 0 },
  ]],
  ["Markets", [
    { k: "rate_shock_bp", label: "Interest rates", lo: -300, hi: 500, step: 25, f: bp, off: 0 },
    { k: "spread_shock_bp", label: "Credit spreads", lo: -200, hi: 1000, step: 25, f: bp, off: 0 },
    { k: "fx_shock", label: "Foreign currencies against the dollar", lo: -0.4, hi: 0.4, step: 0.01, f: (v) => signed(v * 100, 0, "%"), off: 0 },
    { k: "fund_nav_shock", label: "Fund values fall by", lo: 0, hi: 0.6, step: 0.01, f: p0, off: 0 },
  ]],
  ["Protection and liquidity", [
    { k: "collateral_shock", label: "Collateral values fall by", lo: 0, hi: 0.8, step: 0.01, f: p0, off: 0 },
    { k: "lgd_addon", label: "Added loss given default", lo: 0, hi: 0.3, step: 0.01, f: (v) => signed(v * 100, 0, " points"), off: 0 },
    { k: "drawdown", label: "Unused credit lines drawn", lo: 0.5, hi: 1, step: 0.05, f: p0, off: 0.5 },
  ]],
  ["How trouble spreads", [
    { k: "corr_mult", label: "Correlation multiplier", lo: 0.5, hi: 2, step: 0.05, f: (v) => `×${v.toFixed(2)}`, off: 1 },
    { k: "kappa", label: "Contagion strength κ", lo: 0, hi: 1, step: 0.05, f: (v) => v.toFixed(2), off: 0.6 },
  ]],
];

/** Settings that differ from "nothing happens", in words. */
export function describeParams(p: any, sectors: Record<string, string> = {}): string[] {
  const out: string[] = [];
  for (const [, fields] of FIELDS) for (const x of fields) if (isNum(p[x.k]) && Math.abs(p[x.k] - x.off) > 1e-9) out.push(`${x.label}: ${x.f(p[x.k])}`);
  for (const [s, v] of Object.entries(p.ebitda_shock || {})) out.push(`EBITDA, ${sectors[s] || s}: ${p0(v as number)}`);
  const own = Object.entries(p.group_ebitda_shock || {});
  if (own.length) out.push(`EBITDA of ${own.length} chosen compan${own.length > 1 ? "ies" : "y"}: ${own.map(([, v]) => p0(v as number)).join(", ")}`);
  if (p.default_groups?.length) out.push(`${p.default_groups.length} chosen compan${p.default_groups.length > 1 ? "ies default" : "y defaults"}`);
  if (p.copula === "student_t") out.push(`Student t copula with ${p.df} degrees of freedom`);
  return out.length ? out : ["No shock"];
}

function Migration({ m }: { m: { labels: string[]; matrix: number[][] } }) {
  const max = Math.max(1, ...m.matrix.flat());
  return (
    <table className="t heat compact" aria-label="PD band migration: rows baseline, columns stressed">
      <thead><tr><th>PD today</th>{m.labels.map((l) => <th key={l} className="r">{l}</th>)}</tr></thead>
      <tbody>{m.matrix.map((row, i) => (
        <tr key={i}><td className="name">{m.labels[i]}</td>{row.map((v, j) => {
          const s = v ? Math.min(7, Math.floor(Math.sqrt(v / max) * 7.99)) : -1;
          return <td key={j} className="cell"><div style={{ background: s < 0 ? "transparent" : `var(--seq-${s})`, color: s >= 6 ? "var(--on-seq)" : s === 5 ? "#fff" : "var(--ink)", outline: i === j ? "1px solid var(--rule-2)" : undefined }}>{v || "·"}</div></td>;
        })}</tr>
      ))}</tbody>
    </table>
  );
}

function CompanyPicker({ p, set }: { p: Params; set: (p: Params) => void }) {
  const [q, setQ] = useState("");
  const [names, setNames] = useState<Record<string, string>>({});
  const hits = useQuery({ queryKey: ["search", q], queryFn: () => api.get(`/api/search?q=${encodeURIComponent(q)}`), enabled: q.trim().length >= 2 });
  const chosen = [...p.default_groups.map(String), ...Object.keys(p.group_ebitda_shock)];
  const setMode = (g: string, mode: "default" | "fall" | null, v = -0.3) => {
    const own = { ...p.group_ebitda_shock }; delete own[g];
    const def = p.default_groups.filter((x) => String(x) !== g);
    if (mode === "default") def.push(Number(g));
    if (mode === "fall") own[g] = v;
    set({ ...p, group_ebitda_shock: own, default_groups: def });
  };
  return (
    <>
      <div className="row">
        <input className="input" placeholder="Add a company" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Add a company to the scenario" />
        {q.trim().length >= 2 && ((hits.data?.results || []) as any[]).filter((r) => r.group_id && !chosen.includes(String(r.group_id))).slice(0, 5).map((r) => (
          <button key={r.group_id} className="tag" onClick={() => { setNames({ ...names, [r.group_id]: r.name }); setMode(String(r.group_id), "fall"); setQ(""); }}>{r.name}</button>
        ))}
      </div>
      {chosen.length > 0 && <table className="t compact mt8"><tbody>{chosen.map((g) => {
        const def = p.default_groups.includes(Number(g));
        return (
          <tr key={g}><td className="name">{names[g] || `Company ${g}`}</td>
            <td><select className="select" value={def ? "default" : "fall"} onChange={(e) => setMode(g, e.target.value as any)} aria-label={`What happens to ${names[g] || g}`}><option value="fall">EBITDA falls</option><option value="default">Defaults</option></select></td>
            <td>{!def && <label className="row small"><input type="range" min={-0.95} max={0.5} step={0.05} value={p.group_ebitda_shock[g]} onChange={(e) => setMode(g, "fall", Number(e.target.value))} aria-label="EBITDA change" /><span className="num">{p0(p.group_ebitda_shock[g])}</span></label>}</td>
            <td className="r"><button className="btn sm ghost" onClick={() => setMode(g, null)}>Remove</button></td></tr>
        );
      })}</tbody></table>}
    </>
  );
}

function Designer({ sectors, onDone, onCancel }: { sectors: Record<string, string>; onDone: (key: string) => void; onCancel: () => void }) {
  const qc = useQueryClient();
  const [params, setParams] = useState<Params>(START);
  const [name, setName] = useState("");
  const [why, setWhy] = useState("");
  const create = useMutation({
    mutationFn: () => api.post("/api/scenarios", { name: name.trim(), description: why.trim() || describeParams(params, sectors).join(". "), params }),
    onSuccess: (r: any) => { qc.invalidateQueries({ queryKey: ["scenarios"] }); onDone(r.key); },
  });
  const set = (k: keyof Params, v: any) => setParams({ ...params, [k]: v });
  return (
    <>
      <PanelHead title="Design a scenario" tools={<button className="btn sm ghost" onClick={onCancel}>Cancel</button>} />
      <div className="grid" style={{ gap: 14 }}>
        <label className="field c4">Name<input className="input" value={name} placeholder="For example: auto suppliers under pressure" onChange={(e) => setName(e.target.value)} maxLength={120} /></label>
        <label className="field c8">Why this scenario<input className="input" value={why} onChange={(e) => setWhy(e.target.value)} maxLength={500} /></label>
      </div>
      {FIELDS.map(([title, fields]) => (
        <div key={title}><h3 className="subhead">{title}</h3><div className="grid" style={{ gap: 14 }}>{fields.map((x) => (
          <label key={x.k} className="field c4">{x.label} · {x.f(params[x.k] as number)}<input type="range" min={x.lo} max={x.hi} step={x.step} value={params[x.k] as number} onChange={(e) => set(x.k, Number(e.target.value))} /></label>
        ))}</div></div>
      ))}
      <h3 className="subhead">Single companies</h3>
      <CompanyPicker p={params} set={setParams} />
      <details className="mt16"><summary className="small">Sector EBITDA and simulation settings</summary>
        <div className="grid mt8" style={{ gap: 10 }}>
          {Object.entries(sectors).map(([code, label]) => (
            <label key={code} className="field c3">{label} · {params.ebitda_shock[code] !== undefined ? p0(params.ebitda_shock[code]) : "as above"}
              <input type="range" min={-0.6} max={0.2} step={0.01} value={params.ebitda_shock[code] ?? params.ebitda_shock_all} onChange={(e) => set("ebitda_shock", { ...params.ebitda_shock, [code]: Number(e.target.value) })} /></label>
          ))}
          <label className="field c4">Dependence between defaults<select className="select" value={params.copula} onChange={(e) => set("copula", e.target.value)}><option value="gaussian">Gaussian copula</option><option value="student_t">Student t copula (more joint defaults)</option></select></label>
          {params.copula === "student_t" && <label className="field c4">Degrees of freedom · {params.df}<input type="range" min={3} max={30} step={1} value={params.df} onChange={(e) => set("df", Number(e.target.value))} /></label>}
          <label className="field c4">Random seed<input className="input num" type="number" min={1} max={999999} value={params.seed} onChange={(e) => set("seed", Math.max(1, Number(e.target.value) || 1))} /></label>
        </div>
      </details>
      <p className="panel-note">{describeParams(params, sectors).join(" · ")}</p>
      <div className="row mt8"><button className="btn primary" onClick={() => create.mutate()} disabled={create.isPending || name.trim().length < 3}>{create.isPending ? "Saving…" : "Save and run"}</button>{name.trim().length < 3 && <span className="muted small">Give it a name first.</span>}</div>
      {create.isError && <div className="mt8"><ErrorBox error={create.error} /></div>}
    </>
  );
}

function Compare({ keys, sectors, onRun, running }: { keys: string[]; sectors: Record<string, string>; onRun: (k: string) => void; running: boolean }) {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["compare", ...keys], queryFn: () => api.get(`/api/scenarios/compare?keys=${keys.join(",")}`), enabled: keys.length > 0 });
  if (!keys.length) return <Empty title="Choose scenarios to compare">Tick two or more in the list.</Empty>;
  if (q.isError) return <ErrorBox error={q.error} retry={() => q.refetch()} />;
  if (!q.data) return <Loading lines={6} />;
  const S = q.data.scenarios as any[];
  const done = S.filter((s) => s.result);
  const base = done[0]?.result;
  const row = (label: string, b: ReactNode, f: (r: any) => ReactNode, note?: string) => <tr><td className="name">{label}{note && <span className="sub">{note}</span>}</td><td className="r num">{b}</td>{S.map((s) => <td key={s.key} className="r num">{s.result ? f(s.result) : "—"}</td>)}</tr>;
  return (
    <>
      <PanelHead title="Side by side" tools={<span className="muted tiny">same book, same random draws</span>} />
      {done.length > 0 && <div className="surface" style={{ marginBottom: 18 }}><ShiftRows rows={done.map((s) => ({ key: s.key, name: s.name, d: s.result.distribution, base: s.result.base, stressed: s.result.stressed }))} /></div>}
      <div className="tablewrap"><table className="t">
        <thead><tr><th>Measure</th><th className="r">Baseline</th>{S.map((s) => <th key={s.key} className="r" style={{ whiteSpace: "normal", minWidth: 110 }}>{s.name}</th>)}</tr></thead>
        <tbody>
          {row("Average PD", base ? pdPct(base.summary.ewpd_base) : "—", (r) => pdPct(r.summary.ewpd_stressed), "weighted by exposure")}
          {row("Expected loss", base ? money(base.base.el) : "—", (r) => <>{money(r.stressed.el)}<span className="sub">± {money(1.96 * r.stressed.el_se)}</span></>, "simulated, twelve months")}
          {row("Loss in the worst 1% of years", base ? money(base.base.es_99) : "—", (r) => <>{money(r.stressed.es_99)}<span className="sub">± {money(1.96 * r.stressed.es_99_se)}</span></>, "average of those years")}
          {row("Added by contagion", "", (r) => `+${pct(r.contagion_addon.es_99_pct, 0)}`, "to the worst 1% of years")}
          {row("Companies newly in breach", "", (r) => `${r.summary.new_covenant_breaches} · ${money(r.summary.new_breach_ead)}`)}
          {row("Change in exposure", "", (r) => signed(r.exposures.ead_change, 1, "m"))}
          {row("Cash we would have to fund", "", (r) => money(r.exposures.funding_need))}
          {row("Change in market value", "", (r) => signed(r.mark_to_market.total, 1, "m"), "bonds and fund units, apart from credit losses")}
          <tr><td className="name">Settings</td><td className="r">No shock</td>{S.map((s) => <td key={s.key} className="small ink2" style={{ verticalAlign: "top" }}>{describeParams(s.params, sectors).map((x) => <div key={x}>{x}</div>)}</td>)}</tr>
          <tr><td className="name">Run</td><td />{S.map((s) => <td key={s.key} className="r small">{s.result ? <>#{s.run_id}<span className="sub">{s.current ? stamp(s.run_at) : "on older data, run again"}</span></> : can("run_scenarios") ? <button className="btn sm" disabled={running} onClick={() => onRun(s.key)}>{running ? "Running…" : "Run"}</button> : "not run"}</td>)}</tr>
        </tbody>
      </table></div>
    </>
  );
}

function Reproduce({ runId }: { runId: number }) {
  const m = useMutation({ mutationFn: () => api.post(`/api/scenario-runs/${runId}/reproduce`) });
  useEffect(() => { m.reset(); }, [runId]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <>
      <button className="btn sm" onClick={() => m.mutate()} disabled={m.isPending}>{m.isPending ? "Running it again…" : "Run it again and compare"}</button>
      {m.isError && <div className="mt8"><ErrorBox error={m.error} /></div>}
      {m.data && <div className={`callout mt8${m.data.identical ? " info" : ""}`} role="status">
        <b>{m.data.identical ? "Identical." : m.data.same_data ? "The results differ." : "The data has changed since this run."}</b>
        <table className="t compact mt8"><thead><tr><th>Measure</th><th className="r">Stored</th><th className="r">Now</th><th className="r">Difference</th></tr></thead>
          <tbody>{m.data.checks.map((c: any) => <tr key={c.measure}><td>{c.measure}</td><td className="r num">{money(c.stored, 3)}</td><td className="r num">{money(c.rerun, 3)}</td><td className="r num">{c.difference === 0 ? "0" : c.difference.toExponential(1)}</td></tr>)}</tbody></table>
      </div>}
    </>
  );
}

function Contributor({ c, res, onClose }: { c: TailContributor; res: any; onClose: () => void }) {
  const row = (label: string, a: ReactNode, b: ReactNode) => <tr><td>{label}</td><td className="r">{a}</td><td className="r">{b}</td></tr>;
  return (
    <Drawer label="Tail contributor" eyebrow={<>No. {c.rank} in the worst {pct(1 - res.tail.confidence, 0)} of years · {res.name}</>} title={c.name} onClose={onClose}>
      <p>In the {res.tail.years} worst of {res.distribution.years.toLocaleString("en-US")} simulated years, {c.name} costs <b className="num">{money(c.contribution)}</b> on average: {pct(c.share)} of the loss in those years. It defaults in {pct(c.default_rate_in_tail, 0)} of them. <Kind k="model" /></p>
      <table className="recon"><thead><tr><th /><th className="r">Today</th><th className="r">Under stress</th></tr></thead><tbody>
        {row("Default probability, 12 months", pdPct(c.base_pd), pdPct(c.pd))}
        {row("Exposure", money(c.base_ead), money(c.ead))}
        {row("Loss in the worst years", money(c.base_contribution), money(c.contribution))}
        {row("Share of that loss", pct(c.base_share), pct(c.share))}
      </tbody></table>
      <h3 className="subhead">How the loss reaches us</h3>
      <table className="recon"><tbody>
        <tr><td>On our own claims</td><td className="r">{money(c.direct)}</td></tr><tr><td>Through funds, after their own equity has absorbed its part</td><td className="r">{money(c.through_funds)}</td></tr>
      </tbody></table>
      <p className="panel-note">The two parts are simulated, so they can differ from the total by rounding. A large contribution comes from exposure, default probability and links to other companies together. It is not a prediction that this company will default.</p>
      <div className="row mt16">
        <Link className="btn" to={`/obligor/${c.group_id}`}>Dossier</Link><Link className="btn" to={`/connected/${c.group_id}`}>Connected exposure</Link>
        <Link className="btn" to={`/relationships?node=G${c.group_id}`}>Relationships</Link><Link className="btn" to={`/timeline/${c.group_id}`}>Timeline</Link>
      </div>
    </Drawer>
  );
}

function DriversPanel({ runId }: { runId: number }) {
  const { can } = useAuth();
  const m = useMutation({ mutationFn: (id: number) => api.post<Drivers>(`/api/scenario-runs/${id}/drivers`) });
  const d = m.variables === runId ? m.data : undefined;
  return (
    <section className="panel c12">
      <PanelHead as="h3" title="Which shock does the damage" tools={!d && can("run_scenarios") && <button className="btn sm" onClick={() => m.mutate(runId)} disabled={m.isPending}>{m.isPending ? "Simulating one shock at a time…" : "Work it out"}</button>} />
      {m.isError && m.variables === runId && <ErrorBox error={m.error} />}
      {d ? <DriverSteps d={d} /> : <p className="panel-note" style={{ marginTop: 0 }}>Applies each shock alone to today's book, with the same random draws, and measures how far the loss moves. {can("run_scenarios") ? "It takes a second or so for each shock." : "Your role cannot run simulations."}</p>}
    </section>
  );
}

function Result({ res, sectors, stale, focus }: { res: any; sectors: Record<string, string>; stale: boolean; focus: number | null }) {
  const nav = useNavigate();
  const [open, setOpen] = useState<TailContributor | null>(null);
  const S = res.stress.summary;
  const B = res.portfolio_base.with_contagion;
  const X = res.portfolio_stressed.with_contagion;
  const E = res.exposures;
  const M = res.mark_to_market;
  const chk = res.portfolio_stressed.checks;
  const P = res.portfolio_stressed.params;
  const people = (res.contributors || []) as TailContributor[];
  const mine = focus !== null ? people.find((p) => p.group_id === focus) : undefined;
  return (
    <div className={stale ? "stale" : ""}>
      <div className="surface" style={{ marginBottom: 18 }}>
        {res.distribution ? <LossShift d={res.distribution} base={B} stressed={X} /> : <Empty title="This run has no stored loss curve">It was made before curves were kept. The figures below are complete. Run the scenario again to draw it.</Empty>}
        <Provenance items={[
          ["Run", <span key="r">#{res.run_id}, {stamp(res.run_at)}, by {res.run_by}</span>], ["Kind", <span key="k"><Kind k="model" /> simulation</span>], ["Shocks", <Kind key="s" k="assumption" />],
          ["Simulated years", <span key="n" className="num">{P.n_sims.toLocaleString("en-US")}</span>], ["Seed", <span key="e" className="num">{P.seed}</span>], ["Data", <span key="d" className="num">{String(res.data_hash || "").slice(0, 10)}</span>],
        ]} />
      </div>
      <div className="grid" style={{ marginBottom: 22 }}>
        <section className="panel c7">
          <PanelHead as="h3" title="Who the worst 1% of years are made of" tools={people.length > 0 && <span className="muted tiny">{people.length} companies in all</span>} />
          {people.length ? <TailList rows={people} focus={focus} onOpen={setOpen} limit={10} /> : <p className="panel-note">The full list was not stored with this run.</p>}
          {focus !== null && people.length > 0 && !mine && <p className="panel-note">The company in focus is not in this simulation: we have no performing exposure to it.</p>}
        </section>
        <section className="panel c5">
          <PanelHead as="h3" title="What was changed" tools={<Kind k="assumption" />} />
          <ul className="shocks">{describeParams(res.params, sectors).map((x) => { const [a, b] = x.split(": "); return <li key={x}><span>{a}</span><b className="num">{b || ""}</b></li>; })}</ul>
          <p className="panel-note">Chosen by hand to describe a bad year. Nobody has estimated how likely it is, and it is not a supervisory scenario.</p>
        </section>
      </div>
      {open && <Contributor c={open} res={res} onClose={() => setOpen(null)} />}
      <div className="strip s3">
        <Fig label="Average PD" value={pdPct(S.ewpd_stressed)} sub={`baseline ${pdPct(S.ewpd_base)} · ${S.obligors} scored companies`} />
        <Fig label="Expected loss" value={money(X.el)} sub={`± ${money(1.96 * X.el_se)} · baseline ${money(B.el)}`} />
        <Fig label="Loss in 1 year of 100" value={money(X.var_99)} sub={`range ${money(X.var_99_ci[0], 0)} to ${money(X.var_99_ci[1], 0)} · baseline ${money(B.var_99)}`} />
        <Fig label="Average of the worst 1%" value={money(X.es_99)} sub={`± ${money(1.96 * X.es_99_se)} · baseline ${money(B.es_99)}`} />
        <Fig label="Added by contagion" value={`+${pct(res.portfolio_stressed.contagion_addon.es_99_pct, 0)}`} sub="to the worst 1% of years" />
        <Fig label="Newly in breach" value={S.new_covenant_breaches} sub={`${money(S.new_breach_ead)} exposure`} alert={S.new_covenant_breaches > 0} />
      </div>
      <p className="panel-note" style={{ marginTop: -10, marginBottom: 20 }}>Ranges are 95% sampling error of the simulation only. They do not cover errors in PDs, correlation or recovery assumptions. Losses are after the funds' own equity absorbs its share; PD × EAD × LGD before that cushion is {money(S.el_stressed)}.</p>
      <div className="grid">
        <DriversPanel key={res.run_id} runId={res.run_id} />
        <section className="panel c6">
          <PanelHead as="h3" title="Chance of losing more than a given amount" />
          <ExceedanceChart format={money} series={[
            { label: "Today's book", color: "var(--base)", pts: B.exceedance },
            { label: "Under stress", color: "var(--stress)", pts: X.exceedance },
            { label: "Stress, no contagion", color: "var(--stress)", dashed: true, pts: res.portfolio_stressed.without_contagion.exceedance },
          ]} />
          <p className="panel-note">Twelve-month credit loss, log scale. The dashed line has the same stressed PDs, with defaults that do not spread along trade links.</p>
        </section>
        <section className="panel c6">
          <PanelHead as="h3" title="Moves between PD bands" />
          <div className="tablewrap"><Migration m={res.stress.migration} /></div>
          <p className="panel-note">Number of companies. Rows are today's band, columns the band under stress. {S.downgraded_buckets} move to a worse band.</p>
        </section>
        <section className="panel c6">
          <PanelHead as="h3" title="Companies that drive the increase" />
          <div className="tablewrap"><table className="t compact"><thead><tr><th>Company</th><th className="r">PD</th><th className="r">Leverage</th><th className="r">Added loss</th></tr></thead>
            <tbody>{res.top_movers.slice(0, 10).map((r: any) => <tr key={r.group_id} className="click" onClick={() => nav(`/obligor/${r.group_id}`)}><td className="name">{r.name}</td><td className="r num">{pdPct(r.base_pd)} → {pdPct(r.stressed_pd)}</td><td className="r num">{mult(r.base_lev, 1)} → {mult(r.stressed_lev, 1)}</td><td className="r num">+{money(r.delta_el)}</td></tr>)}</tbody></table></div>
        </section>
        <section className="panel c6">
          <PanelHead as="h3" title="By sector" />
          <div className="tablewrap"><table className="t compact"><thead><tr><th>Sector</th><th className="r">Exposure</th><th className="r">PD × EAD × LGD, base</th><th className="r">Stressed</th><th className="r">New breaches</th></tr></thead>
            <tbody>{res.stress.by_sector.map((r: any) => <tr key={r.sector}><td>{r.label}</td><td className="r num">{money(r.ead, 0)}</td><td className="r num">{money(r.base_el)}</td><td className="r num">{money(r.stressed_el)}</td><td className="r num">{r.new_breaches}</td></tr>)}</tbody></table></div>
        </section>
        <section className="panel c6">
          <PanelHead as="h3" title="Exposure, liquidity and market value" />
          <table className="recon"><tbody>
            <tr><td>Exposure at default<span className="sub">baseline {money(E.base.ead)}</span></td><td className="r">{money(E.stressed.ead)}</td></tr>
            <tr><td>Covered by collateral<span className="sub">baseline {money(E.base.secured)}</span></td><td className="r">{money(E.stressed.secured)}</td></tr>
            <tr><td>Net exposure<span className="sub">baseline {money(E.base.net)}</span></td><td className="r">{money(E.stressed.net)}</td></tr>
            <tr><td>Cash we would have to fund<span className="sub">{E.funding_need > 0 ? E.funding_rule : "only when more than half of unused lines is drawn"}</span></td><td className="r">{money(E.funding_need)}</td></tr>
            <tr><td>Change in value of {M.bond_positions} bond positions</td><td className="r">{signed(M.bonds, 1, "m")}</td></tr>
            <tr><td>Change in value of fund units</td><td className="r">{signed(M.fund_interests, 1, "m")}</td></tr>
          </tbody></table>
          <p className="panel-note">{M.rule}</p>
        </section>
        {res.new_breaches.length > 0 && (
          <section className="panel c12">
            <PanelHead as="h3" title="Companies that would breach a covenant" />
            <table className="t compact"><thead><tr><th>Company</th><th className="r">Exposure</th><th className="r">Headroom</th><th className="r">Interest cover</th></tr></thead>
              <tbody>{res.new_breaches.map((r: any) => <tr key={r.group_id} className="click" onClick={() => nav(`/obligor/${r.group_id}`)}><td className="name">{r.name}</td><td className="r num">{money(r.ead)}</td><td className="r num">{pct(r.base_headroom, 0)} → {pct(r.stressed_headroom, 0)}</td><td className="r num">{mult(r.base_icr, 1)} → {mult(r.stressed_icr, 1)}</td></tr>)}</tbody></table>
          </section>
        )}
        <section className="panel c12">
          <PanelHead as="h3" title="Assumptions and proof" tools={<span className="muted tiny mono">run #{res.run_id} · data {String(res.data_hash || "").slice(0, 10)}</span>} />
          <div className="grid" style={{ gap: 18 }}>
            <div className="c6"><h4 className="subhead" style={{ marginTop: 0 }}>What was assumed</h4><ul className="plain small">{res.stress.assumptions.map((x: string) => <li key={x}>{x}</li>)}<li>PD bands: {BUCKET_LABELS.join(", ")}</li></ul></div>
            <div className="c6"><h4 className="subhead" style={{ marginTop: 0 }}>How it was simulated</h4><p className="small ink2" style={{ margin: 0 }}>{P.n_sims.toLocaleString("en-US")} simulated years, {P.copula === "student_t" ? "Student t" : "Gaussian"} copula, correlation {P.rho.toFixed(3)}, seed {P.seed}. Without contagion and fund cushions the simulated mean must match a direct calculation: {money(chk.simulated_el_uncushioned)} against {money(chk.analytic_el_uncushioned)}, {Math.abs(chk.z).toFixed(1)} standard errors apart.</p>
              <div className="mt8"><Reproduce runId={res.run_id} /></div></div>
          </div>
        </section>
      </div>
    </div>
  );
}

/** How the stored result of a scenario relates to its settings and to today's data. */
const STATE: Record<string, [string, string?]> = {
  never_run: ["not run yet"], current: ["up to date"],
  settings_changed: ["Settings edited since the last run", "The result below belongs to the earlier settings, listed beside it. Run the scenario again to use the new ones."],
  data_changed: ["Data or method changed since the last run", "The result below was worked out on older data or with an earlier version of the calculation. Run the scenario again to bring it up to date."],
};

export function Stress() {
  const qc = useQueryClient();
  const { can } = useAuth();
  const [sp, setSp] = useSearchParams();
  const list = useQuery({ queryKey: ["scenarios"], queryFn: () => api.get("/api/scenarios") });
  const view = sp.get("view") || "one";
  const key = sp.get("key") || sp.get("run") || "severe_global";
  const picked = (sp.get("compare") || "").split(",").filter(Boolean);
  const focus = Number(sp.get("focus")) || null;
  const patch = (o: Record<string, string | null>) => setSp((old) => { const n = new URLSearchParams(old); for (const [k, v] of Object.entries(o)) { if (v) n.set(k, v); else n.delete(k); } return n; }, { replace: true });
  const latest = useQuery({ queryKey: ["scenario", key], queryFn: () => api.get(`/api/scenarios/${key}/latest`), enabled: view === "one" });
  const run = useMutation({
    mutationFn: (k: string) => api.post(`/api/scenarios/${k}/run`),
    onSuccess: (r: any) => { qc.setQueryData(["scenario", r.key], r); qc.invalidateQueries({ queryKey: ["scenarios"] }); qc.invalidateQueries({ queryKey: ["compare"] }); qc.invalidateQueries({ queryKey: ["entity-context"] }); },
  });
  const autoRan = useRef(false);
  const autoKey = sp.get("run");
  const mayRun = can("run_scenarios");
  const runMutate = run.mutate;
  useEffect(() => { if (autoKey && mayRun && !autoRan.current) { autoRan.current = true; runMutate(autoKey); } }, [autoKey, mayRun, runMutate]);
  // Everything on screen belongs to the scenario in the address. A run in progress, its result and its error are shown
  // only under the scenario that was started, even if the reader has moved to another one meanwhile.
  const res = latest.data?.stress && latest.data.key === key ? latest.data : null;
  const running = run.isPending && run.variables === key;
  const failed = run.isError && run.variables === key;
  const elsewhere = run.isPending && run.variables !== key;
  const nameOf = (k?: string) => (list.data?.scenarios || []).find((s: any) => s.key === k)?.name || k;
  const sc = (list.data?.scenarios || []).find((s: any) => s.key === key);
  const sectors = (list.data?.sectors || {}) as Record<string, string>;
  const toggle = (k: string) => patch({ compare: (picked.includes(k) ? picked.filter((x) => x !== k) : [...picked, k].slice(-6)).join(",") || null, view: "compare" });
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Scenario studio</div>
          <h1 className="page-title">What a bad year does <em>to this book</em></h1>
          <p className="lede">A scenario changes each company's latest figures, re-scores its PD, re-tests covenants and simulates losses again with defaults that spread along trade links. Scenarios are hypothetical. Losses are for a synthetic book and are not a forecast.</p>
        </div>
        <div className="head-actions">
          <div className="seg" role="tablist" aria-label="View">{[["one", "One scenario"], ["compare", "Compare"]].map(([k, l]) => <button key={k} role="tab" aria-selected={view === k} className={view === k ? "on" : ""} onClick={() => patch({ view: k })}>{l}</button>)}</div>
          {mayRun && <button className="btn primary" onClick={() => patch({ view: "design" })}>Design a scenario</button>}
        </div>
      </div>
      <div className="grid">
        <aside className="panel c3">
          <PanelHead title="Scenarios" />
          {list.isError ? <ErrorBox error={list.error} retry={() => list.refetch()} /> : !list.data ? <Loading /> : (
            <ul className="siglist">
              {list.data.scenarios.map((s: any) => (
                <li key={s.key} style={{ gridTemplateColumns: view === "compare" ? "22px 1fr" : "1fr", background: view === "one" && s.key === key ? "var(--select-wash)" : undefined, paddingLeft: 8 }}>
                  {view === "compare" && <input type="checkbox" checked={picked.includes(s.key)} onChange={() => toggle(s.key)} aria-label={`Compare ${s.name}`} />}
                  <div><button className="linkbtn t1" onClick={() => (view === "compare" ? toggle(s.key) : patch({ key: s.key, view: "one", run: null }))}>{s.name}</button><div className="t2 clamp2">{s.description}</div><div className="t3">{STATE[s.state]?.[0] || "not run yet"}{s.last_run ? ` · ${stamp(s.last_run, false)}` : ""}{s.builtin ? "" : ` · by ${s.created_by}`}{run.isPending && run.variables === s.key ? " · running now" : ""}</div>{s.same_settings_as && <div className="t3">same settings as {s.same_settings_as.name || nameOf(s.same_settings_as)}</div>}</div>
                </li>
              ))}
            </ul>
          )}
        </aside>
        <section className="panel c9">
          {view === "design" ? <Designer sectors={sectors} onCancel={() => patch({ view: "one" })} onDone={(k) => { patch({ key: k, view: "one", run: null }); run.mutate(k); }} />
            : view === "compare" ? <Compare keys={picked} sectors={sectors} onRun={(k) => run.mutate(k)} running={run.isPending} /> : (
              <>
                <PanelHead title={sc?.name || key} tools={mayRun && <button className="btn primary sm" onClick={() => run.mutate(key)} disabled={run.isPending}>{running ? "Simulating 40,000 years…" : elsewhere ? `Waiting for ${nameOf(run.variables)}` : res ? "Run again" : "Run scenario"}</button>} />
                <p className="small ink2" style={{ marginTop: 0 }}>{sc?.description}</p>
                {failed && <ErrorBox error={run.error} />}
                {res && STATE[sc?.state]?.[1] && <div className="callout warn" style={{ marginBottom: 14 }}><b>{STATE[sc.state][0]}.</b> {STATE[sc.state][1]}</div>}
                {latest.isError && <ErrorBox error={latest.error} retry={() => latest.refetch()} />}
                {res ? <Result res={res} sectors={sectors} stale={running} focus={focus} /> : running || latest.isLoading ? <Loading lines={8} /> : <Empty title="Not run yet">Run it to see new PDs, covenant breaches and simulated losses.</Empty>}
              </>
            )}
        </section>
      </div>
    </div>
  );
}
