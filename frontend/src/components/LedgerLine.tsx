import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api";
import { money, num, pct, stamp } from "../lib/format";
import { Drawer, ErrorBox, LedgerStatus, Loading } from "./ui";

const FIELD_LABELS: Record<string, string> = {
  facility_ref: "Facility", facility_type: "Type", spread_bps: "Margin (bp)", commitment_ccy: "Commitment (local)", drawn_ccy: "Drawn (local)", booked_rate: "Booked rate",
  ltm_ebitda: "LTM EBITDA", net_leverage: "Net leverage", interest_cover: "Interest cover", fair_value: "Fair value", pik: "PIK", non_accrual: "Non-accrual", report_date: "Report date",
};
const label = (k: string) => FIELD_LABELS[k] || k.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
const value = (v: any): string => (v === null || v === undefined || v === "" ? "—" : typeof v === "boolean" ? (v ? "yes" : "no") : typeof v === "number" ? num(v, Number.isInteger(v) ? 0 : 2) : typeof v === "object" ? JSON.stringify(v) : String(v));

/** One exposure record from the source file to the company it is counted against. */
export function LedgerLine({ id, period, onClose }: { id: string; period?: string; onClose: () => void }) {
  const q = useQuery({ queryKey: ["ledger-line", id, period], queryFn: () => api.get(`/api/ledger/${id}${period ? `?period=${period}` : ""}`) });
  const d = q.data;
  const p = d?.protection;
  return (
    <Drawer label="Exposure record" onClose={onClose} eyebrow={d ? <>{d.line.system_label} · {d.line.reference} · {d.period}</> : "Exposure record"}
      title={d ? <>{money(d.line.ead)} <em>to {d.line.group_name || "an unlinked name"}</em></> : "…"}>
      {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !d ? <Loading lines={8} /> : (
        <>
          <div className="row" style={{ marginBottom: 12 }}>
            <LedgerStatus s={d.line.status} label={d.line.status_label} />
            <span className="muted small">{d.line.pathway_label} · {d.line.instrument}</span>
          </div>
          <ol className="chain">
            {d.steps.map((s: any) => (
              <li key={s.key}>
                <div className="between"><b>{s.title}</b><span className="ver">{s.certainty}</span></div>
                <div className="ink2">{s.key === "group" && s.group_id != null ? <Link to={`/obligor/${s.group_id}?tab=exposure`}>{s.summary}</Link> : s.summary}</div>
                {s.key === "record" && <Record s={s} />}
                {s.key === "name" && <Match s={s} />}
                {s.key === "entity" && <Hierarchy s={s} />}
                {s.key === "group" && (s.connected ? <p className="panel-note">Connected with {s.connected.members - 1} other group{s.connected.members > 2 ? "s" : ""}: {s.connected.name}.</p> : s.note ? <p className="panel-note">{s.note}</p> : null)}
                {s.key === "amount" && <Amount s={s} line={d.line} />}
              </li>
            ))}
          </ol>
          <h3 className="subhead">Protection</h3>
          <table className="recon"><tbody>
            <tr><td>Exposure at default</td><td className="r">{money(d.line.ead)}</td></tr>
            <tr><td>Covered by collateral with a current valuation{p.collateral && <span className="sub">{p.collateral.pool_ref} · {p.collateral.type.replace(/_/g, " ")} · value {money(p.collateral.value)}, haircut {pct(p.collateral.haircut, 0)}, valued {p.collateral.valuation_date || "never"}<br />{p.collateral.basis}</span>}</td><td className="r">{p.secured ? `−${money(p.secured)}` : money(0)}</td></tr>
            <tr><td>Covered by an eligible guarantee{(p.guarantees || []).map((g: any, i: number) => <span className="sub" key={i}>{g.ref} · {g.name} · covers {pct(g.coverage_pct, 0)}, at most {money(g.cap)}{g.reason ? ` · not used: ${g.reason}` : ` · ${money(g.credit)} used`}</span>)}</td><td className="r">{p.guaranteed ? `−${money(p.guaranteed)}` : money(0)}</td></tr>
            <tr className="total"><td>Net exposure</td><td className="r">{money(p.net)}</td></tr>
          </tbody></table>
          {p.unvalued > 0 && <p className="panel-note">{money(p.unvalued)} has no usable information about collateral cover. It is shown as unknown and nothing is deducted for it.</p>}
          <h3 className="subhead">Missing or doubtful information</h3>
          {d.missing.length ? <ul className="plain">{d.missing.map((m: string) => <li key={m}>{m}</li>)}</ul> : <p className="panel-note">Nothing is missing for this record.</p>}
        </>
      )}
    </Drawer>
  );
}

function Record({ s }: { s: any }) {
  return (
    <>
      <dl className="kv mt8">{Object.entries(s.fields).map(([k, v]) => <div key={k} style={{ display: "contents" }}><dt>{label(k)}</dt><dd className="num">{value(v)}</dd></div>)}</dl>
      {s.document && <p className="panel-note">Source file <span className="mono">{s.document.path}</span>, {num(s.document.rows, 0)} rows, loaded {stamp(s.document.ingested_at)}. SHA-256 <span className="mono" title={s.document.sha256}>{s.document.sha256.slice(0, 16)}…</span>{s.document.synthetic ? " Synthetic data." : ""}</p>}
    </>
  );
}

function Match({ s }: { s: any }) {
  const m = s.match;
  return (
    <>
      <p className="panel-note">Match {m.probability != null ? <>probability <b className="num">{pct(m.probability, 1)}</b></> : "score not recorded"}{m.method ? `, method ${m.method}` : ""}{m.reviewed_by ? `, reviewed by ${m.reviewed_by}` : ""}.</p>
      {m.candidates?.length > 1 && <table className="t compact"><thead><tr><th>Candidates considered</th><th>Country</th><th className="r">Probability</th></tr></thead>
        <tbody>{m.candidates.map((c: any) => <tr key={c.ref}><td>{c.name}<span className="sub mono">{c.ref}</span></td><td>{c.country}</td><td className="r num">{pct(c.p, 1)}</td></tr>)}</tbody></table>}
      {["pending", "rejected"].includes(m.status) && <Link className="btn sm mt8" to={`/data?tab=resolution&alias=${s.alias_id}`}>Review this match</Link>}
    </>
  );
}

function Hierarchy({ s }: { s: any }) {
  return (
    <>
      <ul className="owners">{s.ownership.map((o: any, i: number) => (
        <li key={o.entity_id} style={{ paddingLeft: i * 14 }}>{i > 0 && <span className="muted">owned by </span>}{o.name} {o.legal_form} <span className="muted mono tiny">{o.ref} · {o.country} · {o.kind}{o.ownership_pct != null ? ` · ${o.ownership_pct}% held by its parent` : ""}</span></li>
      ))}</ul>
      {s.identifiers.length > 0 && <p className="panel-note">{s.identifiers.map((i: any) => `${i.scheme} ${i.value}${i.valid_to ? ` (until ${i.valid_to})` : ""}`).join(" · ")}</p>}
    </>
  );
}

function Amount({ s, line }: { s: any; line: any }) {
  return (
    <>
      <table className="recon mt8"><tbody>
        <tr><td>Source amount{line.currency !== "USD" && <span className="sub">{num(line.nominal_ccy, 1)}m {line.currency} at {line.fx_rate?.toFixed(4)}</span>}</td><td className="r">{money(s.source_usd)}</td></tr>
        {s.adjustments.map((a: any, i: number) => <tr key={i}><td>{a.label}{a.note && <span className="sub">{a.note}</span>}</td><td className="r">{a.amount < 0 ? "−" : "+"}{money(Math.abs(a.amount))}</td></tr>)}
        <tr className="total"><td>Exposure at default{!line.counted && <span className="sub">{line.exclusion || "Not counted in any total"}</span>}</td><td className="r">{money(s.ead)}</td></tr>
      </tbody></table>
      <span className={`check ${Math.abs(s.check) < 1e-6 ? "ok" : "bad"}`}>{Math.abs(s.check) < 1e-6 ? "✓ adds up" : `✗ off by ${s.check}`}</span>
    </>
  );
}
