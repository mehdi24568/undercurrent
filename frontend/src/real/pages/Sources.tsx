// Where every number comes from, what was checked against what, and what did not agree.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, Minus, RefreshCw, Search, TriangleAlert } from "lucide-react";
import { useMemo, useState } from "react";
import { api } from "../../api";
import { ErrorBox, Loading } from "../../components/ui";
import { useReal, useRealData } from "../context";
import { Outside } from "../evidence";
import { day, exact, pct, plural, when, type Filing, type Reconciled } from "../model";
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
  const { info } = useReal();
  const q = useRealData<SourcesData>("sources");
  const [open, setOpen] = useState<string | null>(null);
  if (q.isError) return <div className="page"><PageHead title="Filings and checks" /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  const d = q.data;
  if (!d) return <div className="page"><PageHead title="Filings and checks" /><Loading lines={8} height={18} /></div>;
  const full = d.filings.filter((f) => f.reconciled.ok).length;
  const waiting = d.filings.filter((f) => f.reconciled.original === "outstanding").length;
  return (
    <div className="page">
      <PageHead title="Filings and checks">
        {plural(d.filings.length, "filing")} of {info.filer.short}. In {full} of them the positions add up to all four totals the filing states: fair value and cost, for its own schedule and for the joint venture's.
      </PageHead>
      {waiting > 0 && <p className="aside">The positions come from the SEC's data sets, not from the filed documents themselves. {waiting === d.filings.length ? "None of these filings has" : `${waiting} of these filings have not`} been compared line by line with its original document yet.{!info.can_refresh && " That check needs a contact line for the SEC, set as SEC_USER_AGENT."}</p>}
      <table className="t filings">
        <thead><tr><th>Balance date</th><th>Form</th><th className="wide-only">Public since</th><th className="r wide-only">Positions</th><th>Totals</th><th><span className="sr-only">Details</span></th></tr></thead>
        <tbody>
          {d.filings.map((f) => {
            const on = open === f.accession, more = f.checks.filter((c) => c.status === "difference").length;
            return [
              <tr key={f.accession} className={`click${on ? " sel" : ""}`} onClick={() => setOpen(on ? null : f.accession)}>
                <td><button type="button" className="rowname" aria-expanded={on} onClick={(e) => { e.stopPropagation(); setOpen(on ? null : f.accession); }}>{day(f.period)}</button></td>
                <td>{f.form}{f.amends && <span className="sub">replaces the first version</span>}</td><td className="wide-only num ink2">{when(f.available)}</td><td className="r num ink2 wide-only">{f.positions}</td>
                <td><span className={`checked ${f.reconciled.ok ? "ok" : "off"}`}>{f.reconciled.agree} of {f.reconciled.of} agree</span>{more > 0 && <span className="sub">{plural(more, "difference")} to read</span>}</td>
                <td className="r"><ChevronDown size={14} className={on ? "up" : ""} aria-hidden="true" /></td>
              </tr>,
              on && <tr key={`${f.accession}+`} className="detail"><td colSpan={6}><Checks f={f} /></td></tr>,
            ];
          })}
        </tbody>
      </table>
    </div>
  );
}

function Checks({ f }: { f: SourcesData["filings"][0] }) {
  const { info } = useReal();
  const qc = useQueryClient();
  const run = useMutation({ mutationFn: () => api.post(`/api/real/filings/${f.accession}/check`), onSuccess: () => qc.invalidateQueries({ queryKey: ["real"] }) });
  return (
    <div className="checks">
      <p><Outside href={f.url}>Open the original on sec.gov</Outside> <span className="mono small muted">{f.accession}</span></p>
      <ul>
        {f.checks.map((c) => {
          const I = ICON[c.status];
          return (
            <li key={c.code} className={c.status}>
              <I size={14} aria-hidden="true" />
              <div><b>{prose(c.label)}</b><span className="muted"> {STATUS[c.status].toLowerCase()}</span>
                {c.extracted !== null && c.reported !== null && <small className="num">{c.unit === "USD" ? `${exact(c.extracted, "USD")} calculated, ${exact(c.reported, "USD")} stated${c.extracted !== c.reported ? `, ${exact(c.extracted - c.reported, "USD")} apart` : ""}` : `${c.extracted} of ${c.reported}`}</small>}
                {c.note && <small>{c.note}</small>}{c.against && c.status !== "outstanding" && <small className="muted">Compared with: {c.against}</small>}
                {c.status === "outstanding" && info.can_refresh && <button type="button" className="btn sm" disabled={run.isPending} onClick={() => run.mutate()}>{run.isPending ? "Reading the document…" : "Compare now"}</button>}
              </div>
            </li>
          );
        })}
      </ul>
      {run.isError && <ErrorBox error={run.error} />}
    </div>
  );
}

const mb = (n: number) => `${(n / 1e6).toFixed(n < 1e6 ? 2 : 1)} MB`;

export function Datasets() {
  const { info } = useReal();
  const qc = useQueryClient();
  const q = useRealData<SourcesData>("sources");
  const run = useMutation({ mutationFn: () => api.post<{ message: string }>("/api/real/refresh"), onSettled: () => qc.invalidateQueries({ queryKey: ["real"] }) });
  if (q.isError) return <div className="page"><PageHead title="Data sets" /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  const d = q.data;
  if (!d) return <div className="page"><PageHead title="Data sets" /><Loading lines={8} height={18} /></div>;
  const kept = d.datasets.reduce((s, x) => s + x.files.reduce((t, f) => t + f.kept, 0), 0);
  return (
    <div className="page">
      <PageHead title="Data sets" aside={<button type="button" className="btn" disabled={!info.can_refresh || run.isPending} onClick={() => run.mutate()}><RefreshCw size={14} aria-hidden="true" />{run.isPending ? "Asking the SEC…" : "Look for new data"}</button>}>
        {plural(d.datasets.length, "data set")} published by the SEC, the newest with {info.datasets.covers}. {plural(kept, "source line")} belong to {info.filer.short} and are stored unchanged. Retrieved {when(info.retrieved_at)}.
      </PageHead>
      {info.refresh_note && <p className="aside">{info.refresh_note}</p>}
      {run.isSuccess && <p className="aside" role="status">{run.data.message}</p>}
      {run.isError && <div className="mb16"><ErrorBox error={run.error} /></div>}
      <div className="scroll-x">
        <table className="t">
          <thead><tr><th>Data set</th><th>Covers</th><th className="r wide-only">Size</th><th className="wide-only">File last changed</th><th className="r">Lines kept</th></tr></thead>
          <tbody>{d.datasets.map((x) => (
            <tr key={x.name}><td><Outside href={x.url}>{x.name}</Outside></td><td className="ink2">{x.covers}{x.files.filter((f) => f.note).map((f) => <span key={f.file} className="sub">{f.file}: {f.note}</span>)}</td><td className="r num ink2 wide-only">{mb(x.size)}</td><td className="ink2 wide-only">{day(new Date(x.last_modified).toISOString().slice(0, 10))}</td>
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
          <details className="more"><summary>Most used columns not read yet</summary><table className="t plain"><tbody>{d.schema.unknown.slice(0, 14).map((u) => <tr key={u.name}><td>{u.name}</td><td className="r num ink2">{u.values.toLocaleString("en-US")}</td></tr>)}</tbody></table></details>
          {d.schema.added.length > 0 && <p className="small muted">New in the latest data set: {d.schema.added.join("; ")}.</p>}</section>
      </div>
      {d.refreshes.length > 0 && <section className="mt24"><h2 className="h2">Refreshes on this computer</h2><ul className="srcs">{d.refreshes.map((r) => <li key={r.started}><b>{when(r.started)}</b><small>{r.status}. {r.message}</small></li>)}</ul></section>}
    </div>
  );
}

interface LibraryRow { cik: string; name: string; periods: number; positions: number; tagged: number; latest: string; first: string; imported: boolean }
export function Library() {
  const q = useRealData<LibraryRow[]>("library");
  const [text, setText] = useState("");
  const [n, setN] = useState(30);
  const rows = useMemo(() => (q.data || []).filter((r) => r.name.toLowerCase().includes(text.trim().toLowerCase())), [q.data, text]);
  if (q.isError) return <div className="page"><PageHead title="Other companies" /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  return (
    <div className="page">
      <PageHead title="Other companies in the data">{q.data ? q.data.length : "…"} lenders file to the same SEC data sets. Only WhiteHorse is imported and checked here. For the others this page shows what exists, without amounts, because nothing has been reconciled.</PageHead>
      <div className="bar-row"><label className="findbox"><Search size={14} aria-hidden="true" /><input value={text} onChange={(e) => { setText(e.target.value); setN(30); }} placeholder="Lender" aria-label="Filter lenders" /></label><p className="sum">{plural(rows.length, "lender")}</p></div>
      {!q.data ? <Loading lines={8} height={18} /> : (
        <table className="t">
          <thead><tr><th>Lender</th><th className="r wide-only">Periods</th><th className="r">Lines, latest period</th><th className="r wide-only">With an issuer tag</th><th className="wide-only">First to latest</th><th>Here</th></tr></thead>
          <tbody>{rows.slice(0, n).map((r) => <tr key={r.cik}><td><b className="rowname">{r.name}</b><span className="sub mono">{r.cik}</span></td><td className="r num wide-only">{r.periods}</td><td className="r num">{r.positions.toLocaleString("en-US")}</td><td className="r num wide-only">{pct(r.tagged, 0)}</td><td className="ink2 wide-only">{day(r.first)} to {day(r.latest)}</td><td>{r.imported ? <span className="checked ok">Imported</span> : <span className="muted">Not imported</span>}</td></tr>)}</tbody>
        </table>
      )}
      {rows.length > n && <button className="more-btn" onClick={() => setN(rows.length)}>Show all {rows.length}</button>}
      <p className="panel-note">A lender that tags every line with its issuer can be grouped by borrower without guessing from names.</p>
    </div>
  );
}
