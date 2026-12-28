// Five separate questions about whether the records agree. A gap is an open question: not an error, and not a debt.
import { useState } from "react";
import { Link } from "react-router-dom";
import { money, periodLabel } from "../lib/format";
import { SourceDrawer } from "./evidence";
import { LedgerLine } from "./LedgerLine";
import { Kind } from "./ui";

const STATUS: Record<string, [string, string]> = {
  agrees: ["Agree", "good"], differs: ["Differ", "high"], not_tested: ["Not tested", ""], explained: ["All explained", "good"], unexplained: ["Open question", "watch"],
  counted_once: ["Counted once", "good"], attention: ["Points open", "watch"], clear: ["Nothing open", "good"], possible: ["Possible", "watch"], none_found: ["None found", "good"], none: ["None", ""],
};
export function CheckStatus({ s }: { s: string }) {
  const [label, cls] = STATUS[s] || [s.replace(/_/g, " "), ""];
  return <span className={`sev ${cls}`} style={cls ? undefined : { color: "var(--muted)" }}>{cls && <i aria-hidden="true" />}{label}</span>;
}

function Finding({ x, onSource, onLine }: { x: any; onSource: (id: number) => void; onLine: (id: string) => void }) {
  const src = (id: number | null | undefined, text: string) => (id ? <button className="linkbtn" onClick={() => onSource(id)}>{text}</button> : <>{text}</>);
  if (x.key === "internal") return x.schedule_total == null ? <>No debt schedule is on file.</> : <>Debt schedule <b className="num">{money(x.schedule_total)}</b>, balance sheet <b className="num">{money(x.balance_sheet)}</b>, difference <b className="num">{money(Math.abs(x.difference))}</b>.</>;
  if (x.key === "external") return (
    <ul className="plain" style={{ margin: 0 }}>
      {(x.positions || []).map((p: any) => <li key={p.holding_id}><b className="num">{money(p.amount)}</b> {p.instrument} to {p.borrower}, held by {src(p.source_document_id, p.fund)}</li>)}
      {(x.filings || []).map((f: any) => <li key={f.claim_id}>{f.secured_party} registered security on {f.debtor}: {f.collateral.toLowerCase()} <span className="muted">{src(f.source_document_id, f.filing_no)}, {f.filed_date}</span></li>)}
      {!x.positions?.length && !x.filings?.length && <li>Every outside record matches a line of the schedule.</li>}
    </ul>
  );
  if (x.key === "lookthrough") return x.amount ? <><b className="num">{money(x.amount)}</b> of the {money(x.full_amount)} is ours: {x.lines.map((l: any, i: number) => <span key={l.line_id}>{i ? ", " : ""}<button className="linkbtn" onClick={() => onLine(l.line_id)}>{money(l.ead)} through {l.fund}</button></span>)}</> : <>None of it reaches us through a fund we finance.</>;
  if (x.key === "ledger") return x.lines?.length ? <ul className="plain" style={{ margin: 0 }}>{x.lines.map((l: any) => <li key={l.line_id}><button className="linkbtn" onClick={() => onLine(l.line_id)}>{l.reference}</button> <span className="num">{money(l.ead)}</span>: {l.reasons.join(", ").toLowerCase()}</li>)}</ul> : <>{x.records} records, none with an open point.</>;
  return x.pairs?.length ? <ul className="plain" style={{ margin: 0 }}>{x.pairs.map((p: any) => <li key={p.filing_no}>Filing {p.filing_no} and the {money(p.amount)} {p.instrument}. {p.why}.</li>)}</ul> : <>No two of these records look like the same financing.</>;
}

export function Reconciliation({ r, gid }: { r: any; gid: number }) {
  const [src, setSrc] = useState<number | null>(null);
  const [line, setLine] = useState<string | null>(null);
  return (
    <>
      <p style={{ margin: "0 0 10px", maxWidth: "95ch" }}>{r.summary}</p>
      <div className="tablewrap"><table className="t compact recontable">
        <thead><tr><th style={{ width: "19%" }}>Question</th><th style={{ width: 118 }}>Answer</th><th>What the records show</th><th style={{ width: "32%" }}>How to read it</th></tr></thead>
        <tbody>{r.items.map((x: any) => (
          <tr key={x.key}>
            <td><b>{x.title}</b><span className="sub">{x.question}</span></td>
            <td><CheckStatus s={x.status} />{x.kind === "inference" && <div className="mt8"><Kind k="inference" /></div>}</td>
            <td><Finding x={x} onSource={setSrc} onLine={setLine} /></td>
            <td className="small ink2">{x.meaning}</td>
          </tr>
        ))}</tbody>
      </table></div>
      <p className="panel-note">{r.items[0]?.period ? `As reported for ${periodLabel(r.items[0].period)}. ` : ""}<Link to={`/relationships?node=G${gid}&show=claim,holding`}>See who holds the claims</Link> · <Link to={`/timeline/${gid}`}>When each became known</Link></p>
      {src !== null && <SourceDrawer id={src} onClose={() => setSrc(null)} />}
      {line && <LedgerLine id={line} onClose={() => setLine(null)} />}
    </>
  );
}
