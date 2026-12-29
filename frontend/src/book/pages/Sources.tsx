// Where every number comes from, what was checked against what, and what did not agree.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, History, Minus, RefreshCw, TriangleAlert, Upload } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, useJob, type Job } from "../../api";
import { ErrorBox, Loading, Progress } from "../../components/ui";
import { useBook, useBookData } from "../context";
import { Outside } from "../evidence";
import { day, exact, plural, when, type Filing, type Reconciled } from "../model";
import { PageHead } from "../parts";
import { prose } from "./Timeline";

interface CheckRow { code: string; label: string; status: "agrees" | "difference" | "noted" | "outstanding"; extracted: number | null; reported: number | null; unit: string; against: string; note: string }
interface SourcesData {
  catalogue: string; readme: string; datasets: { name: string; covers: string; url: string; last_modified: string; size: number; retrieved_at: string; origin: string; files: { file: string; checksum: string; total: number; kept: number; note: string }[] }[];
  other: { name: string; provider: string; url: string; retrieved_at: string; origin: string; note: string; checksum: string }[]; filings: (Filing & { positions: number; checks: CheckRow[]; reconciled: Reconciled })[];
  schema: { columns: number; used: number; unknown: { name: string; first: string; last: string; values: number }[]; added: string[] }; refreshes: { started: string; finished: string | null; status: string; message: string }[];
}
const STATUS: Record<CheckRow["status"], string> = { agrees: "Agrees", difference: "Differs", noted: "Noted", outstanding: "Not done yet" };
const ICON = { agrees: Check, difference: TriangleAlert, noted: Minus, outstanding: Minus };

export function Filings() {
  const { info, file, me, jv } = useBook();
  const q = useBookData<SourcesData>("sources");
  const [open, setOpen] = useState<string | null>(null);
  const title = file ? "Files and checks" : "Filings and checks";
  if (q.isError) return <div className="page"><PageHead title={title} /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  const d = q.data;
  if (!d) return <div className="page"><PageHead title={title} /><Loading lines={8} height={18} /></div>;
  const stated = d.filings.filter((f) => f.reconciled.stated), full = stated.filter((f) => f.reconciled.ok).length, waiting = file ? 0 : d.filings.filter((f) => f.reconciled.original === "outstanding").length;
  return (
    <div className="page">
      <PageHead title={title} aside={file && <Link className="btn" to={`/import?into=${info.id}`}><Upload size={14} aria-hidden="true" />Import another date</Link>}>
        {file ? <>{plural(d.filings.length, "balance date")} imported. {stated.length ? `Your file states a total for ${stated.length} of them; the lines add up to it for ${full}.` : "The file states no total, so there was nothing to compare the sum with."}</>
          : <>{plural(d.filings.length, "filing")} of {me}. {stated.length ? `In ${full} of ${d.filings.length} the positions add up to ${jv ? "all four totals the filing states: fair value and cost, for its own schedule and for the joint venture's" : "the totals the filing states"}.` : "None states a total to compare with."}</>}
      </PageHead>
      {waiting > 0 && <p className="aside">The positions come from the SEC's data sets, not from the filed documents themselves. {waiting === d.filings.length ? "None of these filings has" : `${waiting} of these filings have not`} been compared line by line with its original document yet.{!info.can_refresh && <> That check needs a contact for the SEC, set in <Link className="linkbtn" to="/settings">Settings</Link>.</>}</p>}
      <table className="t filings">
        <thead><tr><th>Balance date</th><th>{file ? "Imported" : "Form"}</th>{!file && <th className="wide-only">Public since</th>}<th className="r wide-only">Positions</th><th>Totals</th><th><span className="sr-only">Details</span></th></tr></thead>
        <tbody>
          {d.filings.map((f) => {
            const on = open === f.accession, more = f.checks.filter((c) => c.status === "difference").length;
            return [
              <tr key={f.accession} className={`click${on ? " sel" : ""}`} onClick={() => setOpen(on ? null : f.accession)}>
                <td><button type="button" className="rowname" aria-expanded={on} onClick={(e) => { e.stopPropagation(); setOpen(on ? null : f.accession); }}>{day(f.period)}</button></td>
                <td>{file ? day(f.accepted) : f.form}{f.amends && <span className="sub">replaces the first version</span>}</td>{!file && <td className="wide-only num ink2">{when(f.available)}</td>}<td className="r num ink2 wide-only">{f.positions.toLocaleString("en-US")}</td>
                <td>{!f.reconciled.stated || !f.reconciled.of ? <span className="muted">No total stated</span> : <><span className={`checked ${f.reconciled.ok ? "ok" : "off"}`}>{f.reconciled.agree} of {f.reconciled.of} agree</span>{f.reconciled.how && <span className="sub">{f.reconciled.how}</span>}{more > 0 && <span className="sub">{plural(more, "difference")} to read</span>}</>}</td>
                <td className="r"><ChevronDown size={14} className={on ? "up" : ""} aria-hidden="true" /></td>
              </tr>,
              on && <tr key={`${f.accession}+`} className="detail"><td colSpan={6}><Checks f={f} /></td></tr>,
            ];
          })}
        </tbody>
      </table>
      {file && <FileFacts d={d} />}
    </div>
  );
}

/** For an imported file: which file, and which of its columns became what. */
function FileFacts({ d }: { d: SourcesData }) {
  const { info } = useBook();
  return (
    <div className="two mt24">
      <section><h2 className="h2">Files</h2><ul className="srcs">{d.datasets.map((x) => <li key={x.name + x.retrieved_at}><b>{x.name}</b><small>{x.covers}. Imported {when(x.retrieved_at)}. {x.files.map((f) => `${f.kept.toLocaleString("en-US")} of ${f.total.toLocaleString("en-US")} lines taken`).join("; ")}.</small>{x.url && <small><Outside href={x.url}>{x.url.replace(/^https?:\/\//, "").slice(0, 60)}</Outside></small>}<small className="mono muted">{x.files[0]?.checksum.slice(0, 32)}…</small></li>)}</ul></section>
      {info.mapping && <section><h2 className="h2">How your columns were read</h2><table className="t plain"><tbody>{Object.entries(info.mapping).map(([k, v]) => <tr key={k}><td>{ROLE[k] || k}</td><td className="ink2">{v}</td></tr>)}</tbody></table></section>}
    </div>
  );
}
const ROLE: Record<string, string> = { company: "Company", value: "Value", cost: "Cost", principal: "Principal", shares: "Shares", instrument: "Type of instrument", industry: "Industry", region: "Country or region", maturity: "Maturity", acquired: "Acquired on", rate: "Interest rate", spread: "Spread", floor: "Rate floor", pik_rate: "Interest paid in kind", base_rate: "Reference rate", currency: "Currency", as_of: "Balance date", identifier: "Line identifier" };

function Checks({ f }: { f: SourcesData["filings"][0] }) {
  const { pid, info, file } = useBook();
  const qc = useQueryClient();
  const run = useMutation({ mutationFn: () => api.post(`/api/portfolios/${pid}/filings/${f.accession}/check`), onSuccess: () => qc.invalidateQueries({ queryKey: ["book", pid] }) });
  return (
    <div className="checks">
      {!file && <p>{f.url && <Outside href={f.url}>Open the original on sec.gov</Outside>} <span className="mono small muted">{f.accession}</span></p>}
      <ul>
        {f.checks.map((c) => {
          const I = ICON[c.status];
          return (
            <li key={c.code} className={c.status}>
              <I size={14} aria-hidden="true" />
              <div><b>{prose(c.label)}</b><span className="muted"> {STATUS[c.status].toLowerCase()}</span>
                {c.extracted !== null && c.reported !== null && <small className="num">{c.unit === "money" ? `${exact(c.extracted, "money")} calculated, ${exact(c.reported, "money")} stated${c.extracted !== c.reported ? `, ${exact(c.extracted - c.reported, "money")} apart` : ""}` : `${c.extracted} of ${c.reported}`}</small>}
                {c.note && <small>{c.note}</small>}{c.against && c.status !== "outstanding" && <small className="muted">Compared with: {c.against}</small>}
                {c.status === "outstanding" && info.can_refresh && <button type="button" className="btn sm" disabled={run.isPending} onClick={() => run.mutate()}>{run.isPending ? "Reading the document…" : "Compare now"}</button>}
              </div>
            </li>
          );
        })}
      </ul>
      {run.isError && <ErrorBox error={run.error} title="The comparison did not run." />}
    </div>
  );
}

const mb = (n: number) => `${(n / 1e6).toFixed(n < 1e6 ? 2 : 1)} MB`;
const changed = (s: string) => { const t = Date.parse(s); return Number.isNaN(t) ? "—" : day(new Date(t).toISOString().slice(0, 10)); };

export function Datasets() {
  const { pid, info, me } = useBook();
  const qc = useQueryClient();
  const q = useBookData<SourcesData>("sources");
  const after = () => { for (const k of [["book", pid], ["state"]]) qc.invalidateQueries({ queryKey: k }); };
  const newer = useJob(() => api.post<Job>(`/api/portfolios/${pid}/refresh`, { history: 0 }), after), older = useJob(() => api.post<Job>(`/api/portfolios/${pid}/refresh`, { history: 6 }), after);
  if (q.isError) return <div className="page"><PageHead title="Data sets" /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  const d = q.data;
  if (!d) return <div className="page"><PageHead title="Data sets" /><Loading lines={8} height={18} /></div>;
  const kept = d.datasets.reduce((s, x) => s + x.files.reduce((t, f) => t + f.kept, 0), 0), busy = newer.busy || older.busy, last = [newer.job, older.job].find((j) => j?.status === "done"), failed = newer.error || older.error;
  return (
    <div className="page">
      <PageHead title="Data sets" aside={<>{!!info.earlier && <button type="button" className="btn" disabled={!info.can_refresh || busy} onClick={older.start}><History size={14} aria-hidden="true" />Read earlier reports</button>}<button type="button" className="btn" disabled={!info.can_refresh || busy} onClick={newer.start}><RefreshCw size={14} aria-hidden="true" />{newer.busy ? "Asking the SEC…" : "Look for new data"}</button></>}>
        {plural(d.datasets.length, "data set")} published by the SEC, the newest with {info.datasets.covers}. {plural(kept, "source line")} belong to {me} and are stored unchanged. Retrieved {when(info.retrieved_at)}.{!!info.earlier && ` ${plural(info.earlier, "earlier data set")} with reports of ${me} can still be read, six at a time.`}
      </PageHead>
      {!info.can_refresh && info.refresh_note && <p className="aside">{info.refresh_note} <Link className="linkbtn" to="/settings">Open Settings</Link></p>}
      <Progress job={newer.busy ? newer.job : older.busy ? older.job : undefined} />
      {last?.result.message && !busy && <p className="aside" role="status">{last.result.message}</p>}
      {failed && <div className="mb16"><ErrorBox error={failed} title="Nothing was changed." /></div>}
      <div className="scroll-x">
        <table className="t">
          <thead><tr><th>Data set</th><th>Covers</th><th className="r wide-only">Size</th><th className="wide-only">File last changed</th><th className="r">Lines kept</th></tr></thead>
          <tbody>{d.datasets.map((x) => (
            <tr key={x.name}><td><Outside href={x.url}>{x.name}</Outside></td><td className="ink2">{x.covers}{x.files.filter((f) => f.note).map((f) => <span key={f.file} className="sub">{f.file}: {f.note}</span>)}</td><td className="r num ink2 wide-only">{x.size ? mb(x.size) : "—"}</td><td className="ink2 wide-only">{changed(x.last_modified)}</td>
              <td className="r num" title={x.files.map((f) => `${f.file}: ${f.kept} of ${f.total}, checksum ${f.checksum}`).join("\n")}>{x.files.reduce((s, f) => s + f.kept, 0).toLocaleString("en-US")}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <div className="two mt24">
        <section><h2 className="h2">Other sources</h2>
          <ul className="srcs">{d.other.map((o) => <li key={o.name + o.url}><b>{o.name}</b><small>{o.provider}. Retrieved {day(o.retrieved_at)}. {o.note}</small>{/^https/.test(o.url) && <small><Outside href={o.url}>{o.url.replace(/^https:\/\//, "").slice(0, 54)}</Outside></small>}</li>)}
            <li><b>How the data sets are built</b><small><Outside href={d.catalogue}>SEC catalogue</Outside> <Outside href={d.readme}>SEC documentation (PDF)</Outside></small></li></ul></section>
        <section><h2 className="h2">Columns in the source</h2>
          <p className="small ink2">{d.schema.columns} columns appear in these lines and {d.schema.used} are read. The rest are kept with their lines, so a later version can use them.</p>
          {d.schema.unknown.length > 0 && <details className="more"><summary>Most used columns not read yet</summary><table className="t plain"><tbody>{d.schema.unknown.slice(0, 14).map((u) => <tr key={u.name}><td>{u.name}</td><td className="r num ink2">{u.values.toLocaleString("en-US")}</td></tr>)}</tbody></table></details>}
          {d.schema.added.length > 0 && <p className="small muted">New in the latest data set: {d.schema.added.join("; ")}.</p>}</section>
      </div>
      {d.refreshes.length > 0 && <section className="mt24"><h2 className="h2">Refreshes on this computer</h2><ul className="srcs">{d.refreshes.map((r) => <li key={r.started}><b>{when(r.started)}</b><small>{r.status}. {r.message}</small></li>)}</ul></section>}
      <p className="panel-note">{info.names_from === "text" ? `${me} does not tag its lines with a company, so company names were read from the printed text.` : info.names_from === "tags" ? "Company names come from the tags the lender puts on each line." : ""}{!info.studied && " This lender is read with the general rules; the text of every line is kept, so each figure can be checked."}</p>
    </div>
  );
}
