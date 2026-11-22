import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { money, pct } from "../lib/format";
import { ErrorBox, Kind, Loading } from "./ui";

export function ExposureTrace({ gid, onClose }: { gid: number; onClose: () => void }) {
  const q = useQuery({ queryKey: ["trace", gid], queryFn: () => api.get(`/api/groups/${gid}/exposure-trace`) });
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  const t = q.data;
  return (
    <>
      <div className="drawer-bg" onClick={onClose} aria-hidden="true" />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label="Exposure trace">
        <div className="drawer-head">
          <div>
            <div className="eyebrow"><span className="dot" />Exposure trace · {t?.period}</div>
            <h2>{t?.name || "…"}</h2>
          </div>
          <button className="iconbtn" onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        <div className="drawer-body">
          {q.isError ? <ErrorBox error={q.error} /> : !t ? <Loading /> : (
            <>
              <div className="formula">{t.formula}</div>
              <h3 style={{ font: "600 13px var(--font-sans)", margin: "14px 0 6px" }}>Direct facilities <Kind k="observed" /> <Kind k="calculated" /></h3>
              <div className="tablewrap"><table className="t compact">
                <thead><tr><th>Facility</th><th>Status</th><th className="r">Commitment</th><th className="r">Drawn</th><th className="r">Undrawn</th><th>Rule</th><th className="r">EAD</th><th className="r">LGD</th></tr></thead>
                <tbody>{t.direct.map((d: any) => (
                  <tr key={d.facility_id}><td><span className="name">{d.facility_ref}</span><span className="sub">{d.type} · {d.seniority}</span></td><td>{d.status}</td>
                    <td className="r num">{money(d.commitment)}</td><td className="r num">{money(d.drawn)}</td><td className="r num">{money(d.undrawn)}</td>
                    <td className="muted">{d.rule}</td><td className="r num">{money(d.ead)}</td><td className="r num">{pct(d.lgd, 0)}</td></tr>
                ))}{!t.direct.length && <tr><td colSpan={8} className="muted">No direct facilities.</td></tr>}</tbody>
                <tfoot><tr><td colSpan={6}>Direct EAD</td><td className="r num">{money(t.direct_ead)}</td><td /></tr></tfoot>
              </table></div>
              <h3 style={{ font: "600 13px var(--font-sans)", margin: "18px 0 6px" }}>Look-through via financed funds <Kind k="calculated" /></h3>
              <div className="tablewrap"><table className="t compact">
                <thead><tr><th>Fund position</th><th className="r">Par</th><th className="r">Fund pool</th><th className="r">Share</th><th className="r">Our back-leverage EAD</th><th className="r">Allocated</th></tr></thead>
                <tbody>{t.lookthrough.map((l: any) => (
                  <tr key={l.holding_id}><td><span className="name">{l.fund}</span><span className="sub">{l.instrument}{l.non_accrual ? " · non-accrual" : ""} · mark {l.mark.toFixed(1)}{l.report_date ? ` · report ${l.report_date}` : ""}</span></td>
                    <td className="r num">{money(l.par)}</td><td className="r num">{money(l.pool_par)}</td><td className="r num">{pct(l.share, 2)}</td>
                    <td className="r num">{money(l.bl_ead)}</td><td className="r num">{money(l.ead)}</td></tr>
                ))}{!t.lookthrough.length && <tr><td colSpan={6} className="muted">No positions in financed funds.</td></tr>}</tbody>
                <tfoot><tr><td colSpan={5}>Look-through EAD</td><td className="r num">{money(t.lt_ead)}</td></tr></tfoot>
              </table></div>
              <table className="recon" style={{ marginTop: 16 }}><tbody>
                <tr><td>Direct EAD</td><td className="r">{money(t.direct_ead)}</td></tr>
                <tr><td>Look-through EAD</td><td className="r">{money(t.lt_ead)}</td></tr>
                <tr className="total"><td>Total exposure</td><td className="r">{money(t.total_ead)}</td></tr>
                <tr><td>Exposure-weighted LGD (assumption)</td><td className="r">{pct(t.lgd, 1)}</td></tr>
              </tbody></table>
              {t.connected_group && t.connected_group.members.length > 1 && (
                <>
                  <h3 style={{ font: "600 13px var(--font-sans)", margin: "18px 0 6px" }}>Connected group (view only, never added to the book total)</h3>
                  <table className="recon"><tbody>
                    {t.connected_group.members.map((m: any) => <tr key={m.group_id}><td><Link to={`/obligor/${m.group_id}`}>{m.name}</Link></td><td className="r">{money(m.total_ead)}</td></tr>)}
                    <tr className="total"><td>Connected exposure · {pct(t.connected_group.pct_tier1)} of Tier 1 ({money(t.tier1_capital)})</td><td className="r">{money(t.connected_group.total_ead)}</td></tr>
                  </tbody></table>
                </>
              )}
              <p className="panel-note">CCF {pct(t.definitions.ccf, 0)} on undrawn revolvers; LGDs by seniority and on look-through are declared assumptions, listed under Evidence & models. Allocation uses all positions in each fund's pool, including non-accrual ones.</p>
            </>
          )}
        </div>
      </aside>
    </>
  );
}

export function Reconciliation({ onClose }: { onClose: () => void }) {
  const q = useQuery({ queryKey: ["recon"], queryFn: () => api.get("/api/exposure/reconciliation") });
  const r = q.data;
  return (
    <>
      <div className="drawer-bg" onClick={onClose} aria-hidden="true" />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label="Exposure reconciliation">
        <div className="drawer-head">
          <div><div className="eyebrow"><span className="dot" />Exposure reconciliation · {r?.period}</div><h2>From back-leverage to the book total</h2></div>
          <button className="iconbtn" onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        <div className="drawer-body">
          {!r ? <Loading /> : (
            <>
              <div className="formula">{r.formula}</div>
              <div className="tablewrap"><table className="t compact">
                <thead><tr><th>Fund</th><th className="r">Back-leverage EAD</th><th className="r">Pool par</th><th className="r">Positions</th><th className="r">Non-accrual</th><th className="r">Allocated</th><th className="r">Unallocated</th><th>Check</th></tr></thead>
                <tbody>{r.funds.map((f: any) => (
                  <tr key={f.fund_entity_id}><td className="name">{f.fund}</td><td className="r num">{money(f.bl_ead)}</td><td className="r num">{money(f.pool_par)}</td>
                    <td className="r num">{f.positions}</td><td className="r num">{f.non_accrual_positions}</td><td className="r num">{money(f.allocated_ead)}</td>
                    <td className="r num">{money(f.unallocated_ead)}{f.unresolved_positions ? <span className="sub">{f.unresolved_positions} unresolved names</span> : null}</td>
                    <td><span className={`check ${Math.abs(f.check) < 1e-6 ? "ok" : "bad"}`}>{Math.abs(f.check) < 1e-6 ? "✓ ties" : "✗ break"}</span></td></tr>
                ))}</tbody>
              </table></div>
              <table className="recon" style={{ marginTop: 14 }}><tbody>
                <tr><td>Direct EAD (loan system)</td><td className="r">{money(r.direct_ead)}</td></tr>
                <tr><td>Look-through allocated to identified obligors</td><td className="r">{money(r.lookthrough_on_obligors)}</td></tr>
                <tr><td>Unallocated look-through (names awaiting identity confirmation)</td><td className="r">{money(r.unallocated_ead)}</td></tr>
                <tr className="total"><td>Book total</td><td className="r">{money(r.book_total_ead)}</td></tr>
                <tr><td>Back-leverage EAD = allocated + unallocated</td><td className="r"><span className={`check ${Math.abs(r.back_leverage_ead - r.allocated_ead - r.unallocated_ead) < 1e-6 ? "ok" : "bad"}`}>{money(r.back_leverage_ead)} ✓</span></td></tr>
              </tbody></table>
              <p className="panel-note">Expected loss covers performing obligors. Exposure already in default ({money(r.summary?.defaulted_ead)}, {r.summary?.defaulted_obligors} obligors) is reported separately. PD rule for unscored obligors: {r.summary?.pd_assumption?.rule} ({r.summary?.pd_assumption?.obligors} obligors).</p>
              <p className="panel-note">Confirming a pending entity match in Data quality moves its share from unallocated to the obligor.</p>
            </>
          )}
        </div>
      </aside>
    </>
  );
}
