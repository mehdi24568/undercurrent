import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { ErrorBox, PanelHead } from "../components/ui";
import { money, num } from "../lib/format";
import { Stress } from "./Stress";

const PARAMS: Record<string, { label: string; values: number[]; fmt: (v: number) => string; note: string }> = {
  rho: { label: "Asset correlation ρ", values: [0.10, 0.18, 0.26, 0.34], fmt: (v) => v.toFixed(2), note: "How strongly defaults cluster in the same scenario. Baseline 0.18 is an assumption." },
  kappa: { label: "Contagion strength κ", values: [0, 0.3, 0.6, 0.9], fmt: (v) => v.toFixed(1), note: "How much a customer's default raises its suppliers' default probability. κ = 0 switches contagion off." },
  lgd_addon: { label: "LGD add-on", values: [0, 0.05, 0.1, 0.2], fmt: (v) => `+${(v * 100).toFixed(0)}pp`, note: "Uniform increase in loss given default across facilities and look-through." },
  pd_mult: { label: "PD multiplier", values: [0.5, 1, 1.5, 2], fmt: (v) => `×${v}`, note: "Scales every 12-month PD: a crude stand-in for model error or a harsher cycle." },
};

export function Scenarios() {
  return (
    <>
      <Stress />
      <div className="page" style={{ paddingTop: 0 }}><Sensitivity /></div>
    </>
  );
}

function Sensitivity() {
  const { can } = useAuth();
  const [param, setParam] = useState("rho");
  const m = useMutation({ mutationFn: (p: string) => api.post("/api/scenarios/sensitivity", { param: p, values: PARAMS[p].values }) });
  const P = PARAMS[param];
  const rows = (m.data?.param === param ? m.data.results : []) as any[];
  const maxEs = Math.max(1, ...rows.map((r) => r.es_99));
  return (
    <section className="panel">
      <PanelHead label="S" title="How much do the results depend on assumptions?" tools={<>
        <div className="seg">{Object.entries(PARAMS).map(([k, v]) => <button key={k} className={param === k ? "on" : ""} onClick={() => setParam(k)}>{v.label}</button>)}</div>
        {can("run_scenarios") && <button className="btn sm primary" onClick={() => m.mutate(param)} disabled={m.isPending}>{m.isPending ? "Simulating…" : "Run sensitivity"}</button>}
      </>} />
      <p className="panel-note" style={{ marginTop: 0 }}>{P.note} Each point is 5,000 simulated years with the same random draws, so differences come from the parameter, not noise.</p>
      {m.isError && <ErrorBox error={m.error} />}
      {rows.length > 0 && (
        <div className="tablewrap"><table className="t compact" style={{ marginTop: 8 }}>
          <thead><tr><th>{P.label}</th><th className="r">Expected loss</th><th className="r">EL without contagion</th><th className="r">VaR 99%</th><th className="r">ES 99%</th><th style={{ width: 220 }}>ES 99% (bar)</th><th className="r">Defaults / year</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.value}><td className="num">{P.fmt(r.value)}</td><td className="r num">{money(r.el)}</td><td className="r num">{money(r.el_without_contagion)}</td><td className="r num">{money(r.var_99)}</td>
              <td className="r num">{money(r.es_99)}</td><td><div className="cellbar"><div className="track"><div className="seg1" style={{ width: `${(r.es_99 / maxEs) * 100}%` }} /></div></div></td><td className="r num">{num(r.mean_defaults, 1)}</td></tr>
          ))}</tbody>
        </table></div>
      )}
      {rows.length > 0 && <p className="panel-note">{m.data.note} Range of ES 99%: {money(Math.min(...rows.map((r) => r.es_99)))} to {money(maxEs)}. Read headline tail figures with this spread in mind.</p>}
    </section>
  );
}
