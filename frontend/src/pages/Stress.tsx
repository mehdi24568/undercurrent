import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { ExceedanceChart } from "../components/charts";
import { Empty, ErrorBox, Fig, Loading, PanelHead } from "../components/ui";
import { BUCKET_LABELS, money, mult, pct, pdPct, signed } from "../lib/format";

const DEFAULT_PARAMS = { ebitda_shock_all: -0.1, ebitda_shock: {} as Record<string, number>, rate_shock_bp: 100, spread_shock_bp: 150, gdp_shock: -1, lgd_addon: 0.05, corr_mult: 1.1, kappa: 0.6 };

function Migration({ m }: { m: { labels: string[]; matrix: number[][] } }) {
  const max = Math.max(1, ...m.matrix.flat());
  return (
    <table className="t heat compact" aria-label="PD band migration: rows baseline, columns stressed">
      <thead><tr><th>Baseline ↓ · stressed →</th>{m.labels.map((l) => <th key={l} className="r">{l}</th>)}</tr></thead>
      <tbody>{m.matrix.map((row, i) => (
        <tr key={i}><td className="name">{m.labels[i]}</td>{row.map((v, j) => {
          const s = v ? Math.min(7, Math.floor(Math.sqrt(v / max) * 7.99)) : -1;
          return <td key={j} className="cell"><div style={{ background: s < 0 ? "transparent" : `var(--seq-${s})`, color: s >= 5 ? "#fff" : "var(--ink)", outline: i === j ? "1px solid var(--rule-2)" : undefined }}>{v || "·"}</div></td>;
        })}</tr>
      ))}</tbody>
    </table>
  );
}

export function Stress() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const { can } = useAuth();
  const [sp] = useSearchParams();
  const list = useQuery({ queryKey: ["scenarios"], queryFn: () => api.get("/api/scenarios") });
  const [key, setKey] = useState<string>(sp.get("run") || "severe_global");
  const [custom, setCustom] = useState(false);
  const [params, setParams] = useState(DEFAULT_PARAMS);
  const [name, setName] = useState("Custom scenario");
  const latest = useQuery({ queryKey: ["scenario", key], queryFn: () => api.get(`/api/scenarios/${key}/latest`), enabled: !custom });
  const run = useMutation({
    mutationFn: (k: string) => api.post(`/api/scenarios/${k}/run`),
    onSuccess: (r: any) => { qc.setQueryData(["scenario", r.key], r); qc.invalidateQueries({ queryKey: ["scenarios"] }); },
  });
  const create = useMutation({
    mutationFn: () => api.post("/api/scenarios", { name, description: "Analyst-defined scenario", params }),
    onSuccess: (r: any) => { setCustom(false); setKey(r.key); qc.invalidateQueries({ queryKey: ["scenarios"] }); run.mutate(r.key); },
  });
  const autoRan = useRef(false);
  const autoKey = sp.get("run");
  const mayRun = can("run_scenarios");
  const runMutate = run.mutate;
  useEffect(() => {
    if (autoKey && mayRun && !autoRan.current) { autoRan.current = true; runMutate(autoKey); }
  }, [autoKey, mayRun, runMutate]);
  const res = run.data?.key === key ? run.data : latest.data?.stress ? latest.data : null;
  const sc = (list.data?.scenarios || []).find((s: any) => s.key === key);
  const sectors = list.data?.sectors || {};
  const S = res?.stress?.summary;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Stress testing</div>
          <h1 className="page-title">What a bad year does <em>to this book</em></h1>
          <p className="lede">Shocks flow through each obligor's latest figures (EBITDA, floating-rate interest, marks, macro inputs), PDs are re-scored with the production model, covenants are re-tested, and losses are re-simulated with contagion. Scenarios are hypothetical, not forecasts.</p>
        </div>
      </div>
      <div className="grid">
        <aside className="panel c3">
          <PanelHead title="Scenarios" />
          {!list.data ? <Loading /> : (
            <ul className="siglist">
              {list.data.scenarios.map((s: any) => (
                <li key={s.key} style={{ gridTemplateColumns: "1fr", cursor: "pointer", background: !custom && s.key === key ? "var(--select-wash)" : undefined, paddingLeft: 8 }} onClick={() => { setCustom(false); setKey(s.key); }}>
                  <div><div className="t1">{s.name}</div><div className="t2 clamp2">{s.description}</div><div className="t3">{s.builtin ? "built-in" : `by ${s.created_by}`}{s.last_run ? " · run" : " · not run yet"}</div></div>
                </li>
              ))}
            </ul>
          )}
          {can("run_scenarios") && <button className="btn mt16 w100" onClick={() => setCustom(true)}>+ Design a scenario</button>}
        </aside>
        <section className="panel c9">
          {custom ? (
            <>
              <PanelHead title="Design a scenario" />
              <div className="grid" style={{ gap: 14 }}>
                <label className="field c6">Name<input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} /></label>
                {([["ebitda_shock_all", "EBITDA shock (all sectors)", -0.5, 0.2, 0.01, (v: number) => pct(v, 0)], ["rate_shock_bp", "Base-rate shock", -300, 500, 25, (v: number) => `${signed(v, 0)}bp`],
                  ["spread_shock_bp", "Credit-spread shock", 0, 800, 25, (v: number) => `+${v}bp`], ["gdp_shock", "GDP growth shock", -8, 2, 0.5, (v: number) => `${signed(v, 1)}pp`],
                  ["lgd_addon", "Recovery haircut (LGD add-on)", 0, 0.3, 0.01, (v: number) => `+${pct(v, 0)}`], ["corr_mult", "Correlation multiplier", 0.8, 2, 0.05, (v: number) => `×${v.toFixed(2)}`],
                  ["kappa", "Contagion transmission κ", 0, 1, 0.05, (v: number) => v.toFixed(2)]] as const).map(([k, label, lo, hi, st, f]) => (
                  <label key={k} className="field c4">{label} · {f((params as any)[k])}<input type="range" min={lo} max={hi} step={st} value={(params as any)[k]} onChange={(e) => setParams({ ...params, [k]: Number(e.target.value) })} /></label>
                ))}
              </div>
              <div className="eyebrow mt16">Sector overrides (EBITDA)</div>
              <div className="grid mt8" style={{ gap: 10 }}>
                {Object.entries(sectors).map(([code, label]) => (
                  <label key={code} className="field c3">{label as string} · {params.ebitda_shock[code] !== undefined ? pct(params.ebitda_shock[code], 0) : "—"}
                    <input type="range" min={-0.6} max={0.2} step={0.01} value={params.ebitda_shock[code] ?? params.ebitda_shock_all} onChange={(e) => setParams({ ...params, ebitda_shock: { ...params.ebitda_shock, [code]: Number(e.target.value) } })} /></label>
                ))}
              </div>
              <div className="row mt16"><button className="btn primary" onClick={() => create.mutate()} disabled={create.isPending || run.isPending}>{create.isPending || run.isPending ? "Running…" : "Save and run"}</button><button className="btn ghost" onClick={() => setCustom(false)}>Cancel</button></div>
              {create.isError && <div className="errorbox mt8">{(create.error as Error).message}</div>}
            </>
          ) : (
            <>
              <PanelHead title={sc?.name || key} tools={can("run_scenarios") && <button className="btn primary sm" onClick={() => run.mutate(key)} disabled={run.isPending}>{run.isPending ? "Running 2 × 10,000 simulations…" : res ? "Re-run" : "Run scenario"}</button>} />
              <p className="small ink2" style={{ marginTop: 0 }}>{sc?.description}</p>
              {run.isError && <ErrorBox error={run.error} />}
              {!res ? (run.isPending ? <Loading lines={8} /> : <Empty title="Not run yet">Run the scenario to see re-scored PDs, covenant breaches and loss distributions.</Empty>) : (
                <div className={run.isPending ? "stale" : ""}>
                  <div className="strip">
                    <Fig label="EAD-weighted PD" value={pdPct(S.ewpd_stressed)} sub={`baseline ${pdPct(S.ewpd_base)}`} alert />
                    <Fig label="12-month EL" value={money(S.el_stressed)} sub={`baseline ${money(S.el_base)}`} />
                    <Fig label="ES 99% (contagion)" value={money(res.portfolio_stressed.with_contagion.es_99)} sub={`baseline ${money(res.portfolio_base.with_contagion.es_99)}`} />
                    <Fig label="Contagion add-on" value={`+${pct(res.portfolio_stressed.contagion_addon.es_99_pct, 0)}`} sub="to stressed ES 99%" />
                    <Fig label="New covenant breaches" value={S.new_covenant_breaches} sub={`${money(S.new_breach_ead)} exposure`} alert={S.new_covenant_breaches > 0} />
                  </div>
                  <div className="grid">
                    <section className="panel c7">
                      <PanelHead as="h3" title="Loss exceedance" />
                      <ExceedanceChart format={(v) => money(v, 0)} series={[
                        { label: "Baseline", color: "var(--s1)", pts: res.portfolio_base.with_contagion.exceedance },
                        { label: "Stressed", color: "var(--s2)", pts: res.portfolio_stressed.with_contagion.exceedance },
                        { label: "Stressed, no contagion", color: "var(--s2)", dashed: true, pts: res.portfolio_stressed.without_contagion.exceedance },
                      ]} />
                      <p className="panel-note">Probability that 12-month credit loss exceeds a given amount (log scale). Dashed: the same stressed PDs with defaults independent of the trade network.</p>
                    </section>
                    <section className="panel c5">
                      <PanelHead as="h3" title="PD band migration" tools={<span className="muted tiny">{S.downgraded_buckets} obligors move to a worse band</span>} />
                      <div className="tablewrap"><Migration m={res.stress.migration} /></div>
                    </section>
                    <section className="panel c6">
                      <PanelHead as="h3" title="Largest increases in expected loss" />
                      <table className="t compact"><thead><tr><th>Obligor</th><th className="r">PD</th><th className="r">Leverage</th><th className="r">ΔEL</th></tr></thead>
                        <tbody>{res.top_movers.map((r: any) => <tr key={r.group_id} className="click" onClick={() => nav(`/obligor/${r.group_id}`)}><td className="name">{r.name}</td><td className="r num">{pdPct(r.base_pd)} → {pdPct(r.stressed_pd)}</td><td className="r num">{mult(r.base_lev, 1)} → {mult(r.stressed_lev, 1)}</td><td className="r num">+{money(r.delta_el)}</td></tr>)}</tbody></table>
                    </section>
                    <section className="panel c6">
                      <PanelHead as="h3" title="By sector" />
                      <table className="t compact"><thead><tr><th>Sector</th><th className="r">Exposure</th><th className="r">EL base</th><th className="r">EL stressed</th><th className="r">New breaches</th></tr></thead>
                        <tbody>{res.stress.by_sector.map((r: any) => <tr key={r.sector}><td>{r.label}</td><td className="r num">{money(r.ead, 0)}</td><td className="r num">{money(r.base_el)}</td><td className="r num">{money(r.stressed_el)}</td><td className="r num">{r.new_breaches}</td></tr>)}</tbody></table>
                    </section>
                    {res.new_breaches.length > 0 && (
                      <section className="panel c12">
                        <PanelHead as="h3" title="Obligors that would breach a covenant" />
                        <table className="t compact"><thead><tr><th>Obligor</th><th className="r">Exposure</th><th className="r">Headroom</th><th className="r">Cover</th></tr></thead>
                          <tbody>{res.new_breaches.map((r: any) => <tr key={r.group_id} className="click" onClick={() => nav(`/obligor/${r.group_id}`)}><td className="name">{r.name}</td><td className="r num">{money(r.ead)}</td><td className="r num">{pct(r.base_headroom, 0)} → {pct(r.stressed_headroom, 0)}</td><td className="r num">{mult(r.base_icr, 1)} → {mult(r.stressed_icr, 1)}</td></tr>)}</tbody></table>
                      </section>
                    )}
                    <section className="panel c12">
                      <p className="panel-note">Assumptions: {res.stress.assumptions.join(" · ")}. PD bands: {BUCKET_LABELS.join(", ")}.</p>
                    </section>
                  </div>
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
