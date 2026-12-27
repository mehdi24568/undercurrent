import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { money, num, pct } from "../lib/format";
import { LedgerLine } from "./LedgerLine";
import { Drawer, ErrorBox, LedgerStatus, Loading } from "./ui";

const THROUGH_FUNDS = ["fund_finance", "fund_interest"];

function detail(l: any): string {
  const i = l.inputs || {};
  if (l.pathway === "fund_finance") return `${i.fund}: ${money(i.par)} of a ${money(i.pool_par)} pool (${pct(i.share, 2)})${l.non_accrual ? " · non-accrual" : ""}`;
  if (l.pathway === "direct_loan") return `${num(l.drawn, 1)} drawn, ${num(l.undrawn, 1)} undrawn · ${l.seniority || "seniority not stated"}`;
  return l.instrument;
}

/** All ledger records behind one company's exposure. The rows add up to the total shown everywhere else. */
export function TraceTables({ t, onOpen }: { t: any; onOpen: (id: string) => void }) {
  const part = (title: string, rows: any[], total: number, empty: string) => (
    <>
      <h3 className="subhead">{title}</h3>
      {!rows.length ? <p className="panel-note">{empty}</p> : (
        <div className="tablewrap"><table className="t compact">
          <thead><tr><th>Record</th><th>Pathway</th><th className="r">Source USD</th><th className="r">Adjustments</th><th className="r">EAD</th><th className="r">Net</th><th>Status</th></tr></thead>
          <tbody>{rows.map((l) => (
            <tr key={l.line_id} className="click" onClick={() => onOpen(l.line_id)}>
              <td><button className="linkbtn name" onClick={(e) => { e.stopPropagation(); onOpen(l.line_id); }}>{l.reference}</button><span className="sub">{detail(l)}</span></td><td className="small">{l.pathway_label}</td>
              <td className="r num">{money(l.source_usd)}</td><td className="r num" title={l.adjustments.map((a: any) => a.label).join(", ")}>{money(l.adjustments.reduce((a: number, x: any) => a + x.amount, 0))}</td>
              <td className="r num"><b>{money(l.ead)}</b></td><td className="r num">{money(l.net)}</td><td><LedgerStatus s={l.status} label={l.status_label} />{l.exclusion && <span className="sub">{l.exclusion}</span>}</td>
            </tr>
          ))}</tbody>
          <tfoot><tr><td colSpan={4}>Total</td><td className="r num">{money(total)}</td><td className="r num">{money(rows.filter((l) => l.counted).reduce((a, l) => a + l.net, 0))}</td><td /></tr></tfoot>
        </table></div>
      )}
    </>
  );
  const via = t.lines.filter((l: any) => THROUGH_FUNDS.includes(l.pathway));
  const own = t.lines.filter((l: any) => !THROUGH_FUNDS.includes(l.pathway));
  return (
    <>
      {part("Owed to us directly", own, t.direct_ead, "No direct claims.")}
      {part("Reached through funds we finance or hold", via, t.lt_ead, "No positions in those funds.")}
    </>
  );
}

export function MeasureTable({ m }: { m: any }) {
  const row = (label: string, v: number, sub?: string) => <tr><td>{label}{sub && <span className="sub">{sub}</span>}</td><td className="r">{money(v)}</td></tr>;
  return (
    <table className="recon"><tbody>
      {row("Gross exposure", m.gross, "before conversion factors, netting and protection")}
      {row("Exposure at default", m.ead)}
      {row("of which contingent", m.contingent, "undrawn commitments, letters of credit, guarantees issued and derivative add-on, at nominal amount")}
      {row("of which through funds", m.lookthrough)}
      {row("Covered by collateral", m.secured, "with a valuation less than 12 months old")}
      {row("Covered by eligible guarantees", m.guaranteed)}
      {row("Collateral cover unknown", m.unvalued, "nothing is deducted for it")}
      <tr className="total"><td>Net exposure</td><td className="r">{money(m.net)}</td></tr>
      {row("Economic exposure", m.economic, m.guarantees_given > 0 ? `includes ${money(m.guarantees_given)} of guarantees this company gives for other borrowers` : "after moving guaranteed amounts to the guarantor")}
    </tbody></table>
  );
}

export function ExposureTrace({ gid, onClose }: { gid: number; onClose: () => void }) {
  const q = useQuery({ queryKey: ["trace", gid], queryFn: () => api.get(`/api/groups/${gid}/exposure-trace`) });
  const [line, setLine] = useState<string | null>(null);
  const t = q.data;
  if (line) return <LedgerLine id={line} onClose={() => setLine(null)} />;
  return (
    <Drawer label="Exposure trace" eyebrow={<>Exposure trace · {t?.period}</>} title={t?.name || "…"} onClose={onClose}>
      {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !t ? <Loading /> : (
        <>
          <div className="formula">{t.formula}</div>
          <TraceTables t={t} onOpen={setLine} />
          <h3 className="subhead">Measures</h3>
          <MeasureTable m={t.measures} />
          <p className="panel-note">Average loss given default {pct(t.lgd, 1)}, weighted by exposure. Loss rates and the {pct(t.definitions.ccf, 0)} conversion factor for undrawn credit lines are assumptions, listed under <Link to="/models">Models &amp; evidence</Link>.</p>
          {t.connected_group && t.connected_group.members.length > 1 && (
            <>
              <h3 className="subhead">Connected group</h3>
              <table className="recon"><tbody>
                {t.connected_group.members.map((m: any) => <tr key={m.group_id}><td><Link to={`/obligor/${m.group_id}`}>{m.name}</Link></td><td className="r">{money(m.total_ead)}</td></tr>)}
                <tr className="total"><td>Together, {pct(t.connected_group.pct_tier1)} of Tier 1 capital ({money(t.tier1_capital)})</td><td className="r">{money(t.connected_group.total_ead)}</td></tr>
              </tbody></table>
              <p className="panel-note">A view for concentration limits. It is never added to the book total.</p>
            </>
          )}
          <p className="mt16"><Link className="btn sm" to={`/exposure?group_id=${gid}`}>Open in the exposure ledger</Link></p>
        </>
      )}
    </Drawer>
  );
}
