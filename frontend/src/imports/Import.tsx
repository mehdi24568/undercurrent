// Any file, link or copied table: first shown as it was understood, then stored only as the person confirms it.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Check, ClipboardPaste, FileUp, Link2, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, useAppState, type Book } from "../api";
import { day, exact, plural } from "../book/model";
import { PageHead, Seg } from "../book/parts";
import { ErrorBox, Loading } from "../components/ui";
import { cell } from "./Tables";

export interface Kept { file: string; name: string; size: number; url: string; best: number; sheets: { index: number; name: string; rows: number; columns: number; format: string }[] }
type ColType = "number" | "date" | "text";
export interface LookColumn { index: number; name: string; type: ColType; filled: number; empty: number; bad: number; bad_examples: { line: number; text: string }[]; note: string; samples: string[]; distinct: number }
export interface LookData {
  sheet: number; name: string; header: number | null; header_line: number | null; top: { row: number; line: number; cells: string[] }[]; columns: LookColumn[]; rows: number; first: { line: number; cells: string[] }[]; above: string[]; beside: string[];
  roles: Record<string, number>; destination: Dest; scale: number; currency: string; currencies: string[]; as_of: string | null; date_column: number | null; ask: { column: string; what: "date" | "decimal"; text: string }[]; choices: Record<string, { label: string; type: ColType; required: boolean }>;
}
type Dest = "portfolio" | "series" | "table";
interface Reading { header: number | null | "auto"; types: Record<number, ColType>; day_first: boolean | null; comma_decimal: boolean | null }
interface Report {
  kind: "portfolio" | "table"; portfolio?: Book; table?: { id: string; name: string; kind: string }; taken: number; lines: number; companies?: number; value?: number; currency?: string; dates?: string[]; notes: string[];
  left: { what: string; count: number; lines: string }[]; unread: { column: string; count: number; examples: { line: number; text: string }[] }[]; checks?: { label: string; status: string; extracted: number | null; reported: number | null; against: string; note: string }[];
}
const AUTO: Reading = { header: "auto", types: {}, day_first: null, comma_decimal: null };
const TYPE: Record<ColType, string> = { number: "Number", date: "Date", text: "Text" };
const DEST: [Dest, string, string][] = [["portfolio", "A portfolio", "Loans, bonds or shares, one line each. You get every view: exposure, changes, scenarios."], ["series", "Values over time", "One line for each date. You get charts."], ["table", "Any other table", "You can sort, filter, add up and group it."]];
const EXAMPLES = [["Holdings of the S&P 500 fund", "https://www.ssga.com/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spy.xlsx"], ["Exchange rates of the European Central Bank", "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"]];
const size = (n: number) => (n < 1e6 ? `${Math.max(1, Math.round(n / 1000))} KB` : `${(n / 1e6).toFixed(1)} MB`);

export function Import() {
  const [params, setParams] = useSearchParams(), into = params.get("into");
  const [kept, setKept] = useState<Kept | null>(null), [report, setReport] = useState<Report | null>(null);
  const state = useAppState().data, target = into ? state?.portfolios.find((p) => p.id === into && p.kind === "file") : undefined;
  const again = () => { setKept(null); setReport(null); };
  return (
    <div className="page">
      {report ? <Done r={report} again={again} /> : kept ? <Confirm key={kept.file} kept={kept} target={target} onBack={again} onDone={setReport} />
        : <>
          <PageHead title={target ? `Another date for ${target.short}` : "Import your data"}>{target ? <>The lines you import are added to {target.short} as a new balance date, in {target.currency}. <button type="button" className="linkbtn" onClick={() => setParams({})}>Start a new portfolio instead</button></> : "Give a file, a web address or a copied table. You see how it was understood before anything is stored, and it stays on this computer."}</PageHead>
          <Give onKept={setKept} />
        </>}
    </div>
  );
}

/** The three ways in. */
function Give({ onKept }: { onKept: (k: Kept) => void }) {
  const [over, setOver] = useState(false), [url, setUrl] = useState(""), [text, setText] = useState("");
  const pick = useRef<HTMLInputElement>(null), depth = useRef(0);
  const max = useQuery({ queryKey: ["settings"], queryFn: () => api.get<{ max_upload_mb: number }>("/api/settings"), staleTime: 60_000 }).data?.max_upload_mb;
  const send = useMutation({ mutationFn: (x: File | string) => { if (typeof x === "string") return api.post<Kept>("/api/files/link", { url: x }); const f = new FormData(); f.append("file", x, x.name); return api.post<Kept>("/api/files", f); }, onSuccess: onKept });
  const what = send.variables, busy = send.isPending;
  const { mutate } = send;
  const drop = useCallback((files: FileList | null | undefined) => { if (files?.[0]) mutate(files[0]); }, [mutate]);
  return (
    <div className="give">
      <div className={`dropzone${over ? " over" : ""}`} onDragEnter={(e) => { e.preventDefault(); depth.current++; setOver(true); }} onDragOver={(e) => e.preventDefault()} onDragLeave={() => { if (--depth.current <= 0) { depth.current = 0; setOver(false); } }}
        onDrop={(e) => { e.preventDefault(); depth.current = 0; setOver(false); drop(e.dataTransfer.files); }}>
        <FileUp size={26} strokeWidth={1.5} aria-hidden="true" />
        {busy ? <><b>{typeof what === "string" ? "Fetching the file…" : `Reading ${what?.name}…`}</b><p>Large files take a few seconds.</p></>
          : <><b>Drop a file here</b><p>Excel, OpenDocument, CSV or any text table, JSON, XML, HTML pages with tables, SQLite, or a ZIP of these{max ? `. Up to ${max} MB` : ""}.</p><button type="button" className="btn primary" onClick={() => pick.current?.click()}>Choose a file</button></>}
        <input ref={pick} type="file" hidden aria-label="File to import" onChange={(e) => { drop(e.target.files); e.target.value = ""; }} />
      </div>
      {send.isError && <ErrorBox error={send.error} title={typeof what === "string" ? "The address gave nothing to import." : `${(what as File)?.name || "The file"} could not be read.`} />}
      <div className="two">
        <form onSubmit={(e) => { e.preventDefault(); if (url.trim()) mutate(url.trim()); }}>
          <h2 className="h2"><Link2 size={15} aria-hidden="true" /> From a web address</h2>
          <div className="row nowrap"><input className="input grow" type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" aria-label="Web address of a file" /><button className="btn" disabled={busy || !url.trim()}>Fetch</button></div>
          <p className="panel-note">A table that came from an address can be read again later with one click. For example: {EXAMPLES.map(([label, u], i) => <span key={u}>{i > 0 && ", "}<button type="button" className="linkbtn" onClick={() => setUrl(u)}>{label}</button></span>)}.</p>
        </form>
        <form onSubmit={(e) => { e.preventDefault(); if (text.trim()) mutate(new File([text], "pasted.txt", { type: "text/plain" })); }}>
          <h2 className="h2"><ClipboardPaste size={15} aria-hidden="true" /> From a copied table</h2>
          <textarea className="input" rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="Copy cells in Excel or on a web page and paste them here" aria-label="Copied table" />
          <button className="btn mt8" disabled={busy || !text.trim()}>Use this table</button>
        </form>
      </div>
    </div>
  );
}

interface Form { destination: Dest; roles: Record<string, number | null>; name: string; scale: number; currency: string; as_of: string; net_assets: string; stated_total: string }
const plainName = (s: string) => s.replace(/\.[A-Za-z0-9]{1,8}$/, "").replace(/[_-]+/g, " ").trim();
/** "1 250 000,50", "1,250,000.5" or "" as a number; null when nothing or no number was typed. */
export function typed(s: string): number | null {
  const t = s.replace(/[^\d.,-]/g, "");
  if (!/\d/.test(t)) return null;
  const c = t.lastIndexOf(","), p = t.lastIndexOf("."), dec = c >= 0 && p >= 0 ? (c > p ? "," : ".") : c >= 0 ? (/,\d{3}$/.test(t) || t.split(",").length > 2 ? "" : ",") : t.split(".").length > 2 ? "" : ".";
  const n = Number(dec ? t.split(dec === "," ? "." : ",").join("").replace(dec, ".") : t.replace(/[.,]/g, ""));
  return Number.isFinite(n) ? n : null;
}

function Confirm({ kept, target, onBack, onDone }: { kept: Kept; target?: Book; onBack: () => void; onDone: (r: Report) => void }) {
  const [sheet, setSheet] = useState(kept.best), [reading, setReading] = useState<Reading>(AUTO), [form, setForm] = useState<Form | null>(null), [more, setMore] = useState(false);
  const qc = useQueryClient(), seen = useRef("");
  const q = useQuery({ queryKey: ["look", kept.file, sheet, reading], queryFn: () => api.post<LookData>("/api/files/look", { file: kept.file, sheet, reading }), placeholderData: (old, oq) => (oq?.queryKey[2] === sheet ? old : undefined), staleTime: Infinity });
  const d = q.data;
  useEffect(() => { // a new table or header line gives new columns, so the earlier choices no longer mean anything
    if (!d || q.isPlaceholderData) return;
    const shape = `${sheet}|${d.header}`;
    if (seen.current === shape) return;
    const first = !seen.current;
    seen.current = shape;
    setForm((o) => ({ destination: target ? "portfolio" : first || !o ? d.destination : o.destination, roles: d.roles, scale: d.scale, currency: target?.currency || d.currency, as_of: d.as_of || o?.as_of || "", name: o?.name || (kept.sheets.length > 1 && kept.sheets.length < 40 ? `${plainName(kept.name)} ${d.name}`.slice(0, 80) : plainName(kept.name)), net_assets: o?.net_assets || "", stated_total: o?.stated_total || "" }));
  }, [d, q.isPlaceholderData, sheet, target, kept]);
  const run = useMutation({
    mutationFn: (f: Form) => api.post<Report>("/api/files/commit", { file: kept.file, sheet, url: kept.url, reading: { ...reading, header: d ? d.header : reading.header }, destination: f.destination, name: f.name, roles: f.roles, scale: f.scale, currency: f.currency.toUpperCase(), as_of: f.roles.as_of === undefined || f.roles.as_of === null ? f.as_of || null : null, net_assets: typed(f.net_assets), stated_total: typed(f.stated_total), into: target?.id ?? null }),
    onSuccess: (r) => { for (const k of ["state", "book", "tables"]) qc.invalidateQueries({ queryKey: [k] }); onDone(r); },
  });
  const read = (p: Partial<Reading>) => setReading((o) => ({ ...o, ...p })), set = (p: Partial<Form>) => setForm((o) => (o ? { ...o, ...p } : o));
  const head = <PageHead title={kept.name} aside={<button type="button" className="btn ghost" onClick={onBack}>Choose something else</button>}>{size(kept.size)}, {kept.sheets.length > 1 ? `${plural(kept.sheets.length, "table")} found` : kept.sheets[0]?.format}. {target ? `It will be added to ${target.short}.` : "Check how it was understood, then import."}</PageHead>;
  const sheets = kept.sheets.length > 1 && (
    <label className="field sheetpick">Table<select className="select" value={sheet} onChange={(e) => { setSheet(Number(e.target.value)); setReading(AUTO); }}>{kept.sheets.map((s) => <option key={s.index} value={s.index}>{s.name} ({plural(s.rows, "line")}, {plural(s.columns, "column")})</option>)}</select></label>
  );
  if (q.isError) return <>{head}{sheets}<ErrorBox error={q.error} title="This table could not be understood." />{reading.header !== "auto" && <button type="button" className="btn mt8" onClick={() => read({ header: "auto" })}>Find the header line again</button>}</>;
  if (!d || !form) return <>{head}{sheets}<Loading lines={8} height={20} /></>;
  const port = form.destination === "portfolio", dateCol = form.roles.as_of ?? null, roleOf = (i: number) => Object.entries(form.roles).find(([, v]) => v === i)?.[0];
  const missing = !port ? null : form.roles.company == null ? "Choose the column with the company." : form.roles.value == null ? "Choose the column with the value." : dateCol === null && !form.as_of ? "Give the date of this balance." : !/^[A-Za-z]{3}$/.test(form.currency) ? "Give the currency of the amounts." : null;
  const roles = Object.entries(d.choices), main = ["company", "value", "cost", "maturity", "instrument", "industry"], listed = roles.filter(([k, c]) => c.required || main.includes(k) || more || form.roles[k] != null);
  return (
    <>
      {head}{sheets}
      {!target && (
        <fieldset className="dest"><legend>What is it?</legend>{DEST.map(([k, label, note]) => <label key={k} className={form.destination === k ? "on" : ""}><input type="radio" name="destination" checked={form.destination === k} onChange={() => set({ destination: k })} /><b>{label}</b><small>{note}</small></label>)}</fieldset>
      )}
      {d.ask.length > 0 && (
        <section className="asks" aria-label="Needs your answer">{[...new Map(d.ask.map((a) => [a.what, a])).values()].map((a) => (
          <div key={a.what}><p>{a.text}</p>{a.what === "date"
            ? <Seg label="Order of day and month" value={reading.day_first === null ? "?" : reading.day_first ? "d" : "m"} options={[["d", "Day first"], ["m", "Month first"]]} onChange={(v) => read({ day_first: v === "d" })} />
            : <Seg label="Decimal mark" value={reading.comma_decimal === null ? "?" : reading.comma_decimal ? "c" : "p"} options={[["p", "1,234.50"], ["c", "1.234,50"]]} onChange={(v) => read({ comma_decimal: v === "c" })} />}</div>
        ))}</section>
      )}
      <div className={port ? "mapgrid" : ""}>
        {port && (
          <section aria-label="Which column is what">
            <h2 className="h2">Which column is what?</h2>
            <div className="rolelist">{listed.map(([k, c]) => (
              <label key={k}><span>{c.label}{c.required && <em> needed</em>}</span>
                <select className="select" value={form.roles[k] ?? ""} onChange={(e) => set({ roles: { ...form.roles, [k]: e.target.value === "" ? null : Number(e.target.value) } })}>
                  <option value="">{c.required ? "Choose" : "Not in this table"}</option>{d.columns.filter((x) => c.type === "text" || x.type === c.type).map((x) => <option key={x.index} value={x.index}>{x.name}</option>)}
                </select></label>
            ))}</div>
            {listed.length < roles.length && <button type="button" className="more-btn" onClick={() => setMore(true)}>More: {roles.filter((r) => !listed.includes(r)).slice(0, 4).map(([, c]) => c.label.toLowerCase()).join(", ")}…</button>}
          </section>
        )}
        <section aria-label="About the import">
          {port && <h2 className="h2">About the amounts</h2>}
          <div className="aboutform">
            {!target && <label className="field">Name<input className="input" value={form.name} maxLength={80} onChange={(e) => set({ name: e.target.value })} /></label>}
            {port && <>
              <label className="field">Balance date{dateCol === null ? <input className="input" type="date" value={form.as_of} max={new Date().toISOString().slice(0, 10)} onChange={(e) => set({ as_of: e.target.value })} /> : <span className="fromcol">From the column "{d.columns.find((c) => c.index === dateCol)?.name}"</span>}</label>
              <label className="field">Amounts are in<select className="select" value={form.scale} onChange={(e) => set({ scale: Number(e.target.value) })}><option value={1}>Single units</option><option value={1000}>Thousands</option><option value={1e6}>Millions</option></select></label>
              <label className="field">Currency<input className="input" value={form.currency} maxLength={3} placeholder="Such as USD" disabled={!!target} onChange={(e) => set({ currency: e.target.value.toUpperCase() })} />{form.roles.currency != null && <small>Lines in other currencies are converted at the ECB rate of the balance date.</small>}</label>
              <label className="field">Net assets, if you know them<input className="input" inputMode="decimal" value={form.net_assets} onChange={(e) => set({ net_assets: e.target.value })} placeholder="Optional" /></label>
              <label className="field">Total to check against<input className="input" inputMode="decimal" value={form.stated_total} onChange={(e) => set({ stated_total: e.target.value })} placeholder="Optional" /></label>
            </>}
          </div>
        </section>
      </div>
      <section aria-label="How the table was read">
        <div className="bar-row prevhead"><h2 className="h2">How it was read</h2>
          <label className="inline-field">Header<select className="select" value={d.header === null ? "none" : d.header} onChange={(e) => read({ header: e.target.value === "none" ? null : Number(e.target.value), types: {} })}>{d.top.map((t) => <option key={t.row} value={t.row}>Line {t.line}: {t.cells.filter(Boolean).slice(0, 3).join(", ").slice(0, 44) || "empty"}</option>)}<option value="none">No header line</option></select></label>
          <p className="sum">{plural(d.rows, "line")}, {plural(d.columns.length, "column")}</p></div>
        <div className={`scroll-x preview-table${q.isPlaceholderData ? " stale" : ""}`}>
          <table className="t compact">
            <thead>
              <tr><th className="lineno">Line</th>{d.columns.map((c) => <th key={c.index} className={c.type === "number" ? "r" : ""}>{c.name}{port && roleOf(c.index) && <span className="rolechip">{d.choices[roleOf(c.index)!].label}</span>}</th>)}</tr>
              <tr className="types"><th />{d.columns.map((c) => <th key={c.index} className={c.type === "number" ? "r" : ""}><select aria-label={`Type of ${c.name}`} value={c.type} onChange={(e) => read({ types: { ...reading.types, [c.index]: e.target.value as ColType } })}>{(["number", "date", "text"] as const).map((t) => <option key={t} value={t}>{TYPE[t]}</option>)}</select></th>)}</tr>
            </thead>
            <tbody>{d.first.map((r) => <tr key={r.line}><td className="lineno num">{r.line}</td>{r.cells.map((c, i) => <td key={i} className={d.columns[i]?.type === "number" ? "r num" : ""} title={c.length > 40 ? c : undefined}>{c.length > 40 ? `${c.slice(0, 38)}…` : c}</td>)}</tr>)}</tbody>
          </table>
        </div>
        <Assumed columns={d.columns} />
        {d.columns.filter((c) => c.bad > 0).map((c) => <p key={c.index} className="small ink2">{plural(c.bad, "cell")} in "{c.name}" {c.bad === 1 ? "is" : "are"} not a {TYPE[c.type].toLowerCase()} and stay{c.bad === 1 ? "s" : ""} empty: {c.bad_examples.slice(0, 3).map((b) => `"${b.text}" on line ${b.line}`).join(", ")}.</p>)}
        {(d.above.length > 0 || d.beside.length > 0) && <p className="small muted">Printed around the table and not imported: {[...d.above, ...d.beside].slice(0, 4).map((x) => `"${x.slice(0, 80)}"`).join(", ")}.</p>}
      </section>
      {run.isError && <ErrorBox error={run.error} title="Nothing was imported." />}
      <div className="commitbar"><button type="button" className="btn primary" disabled={!!missing || run.isPending || q.isPlaceholderData} onClick={() => run.mutate(form)}>{run.isPending ? "Importing…" : target ? `Add to ${target.short}` : port ? "Import as a portfolio" : "Import the table"}</button>{missing && <span className="muted">{missing}</span>}</div>
    </>
  );
}

/** What was assumed about whole columns, in words. What a column leaves open is asked further up and not repeated here. */
function Assumed({ columns }: { columns: LookColumn[] }) {
  const by = new Map<string, LookColumn[]>();
  for (const c of columns) if (c.note && !c.note.includes("does not settle")) by.set(c.note, [...(by.get(c.note) || []), c]);
  if (!by.size) return null;
  const names = (cs: LookColumn[]) => cs.slice(0, 4).map((c) => `"${c.name}"`).join(", ") + (cs.length > 4 ? ` and ${cs.length - 4} more` : "");
  return <p className="small muted">{[...by].map(([note, cs]) => `${names(cs)}: ${note}${cs.length === 1 && cs[0].type === "date" && cs[0].samples[0] ? `, the first is ${cell(cs[0].samples[0], cs[0])}` : ""}.`).join(" ")}</p>;
}

function Done({ r, again }: { r: Report; again: () => void }) {
  const p = r.portfolio, money = (v: number | null) => exact(v, "money", r.currency);
  const line = (key: string, icon: ReactNode, text: ReactNode, cls = "") => <li key={key} className={cls}>{icon}<div>{text}</div></li>;
  return (
    <>
      <PageHead title={p ? `${p.short} is ready` : `${r.table?.name} is ready`}>{p ? <>{plural(r.taken, "position")} in {plural(r.companies || 0, "company", "companies")}{r.dates?.length === 1 ? ` at ${day(r.dates[0])}` : ` at ${r.dates?.length} balance dates`}, from {plural(r.lines, "line")}.</> : `${plural(r.taken, "line")} stored.`}</PageHead>
      <ul className="report">
        {(r.checks || []).map((c) => line(c.label, c.status === "agrees" ? <Check size={14} aria-hidden="true" /> : <TriangleAlert size={14} aria-hidden="true" />, <><b>{c.label}</b> {c.status === "agrees" ? "agrees with the total in the file" : c.status === "not_reported" ? "could not be checked" : "differs from the total in the file"}<small>{c.status === "not_reported" && "The file states no total. "}{c.extracted !== null && c.reported !== null && c.extracted !== c.reported ? `${money(c.extracted)} from the lines, ${money(c.reported)} stated. ` : ""}{c.against && `Compared with ${c.against}.`}</small></>, c.status === "agrees" ? "agrees" : "difference"))}
        {r.left.map((l) => line(l.what, <span className="dash" aria-hidden="true">–</span>, <><b>{plural(l.count, "line")} left out:</b> {l.what}<small>{/^\d/.test(l.lines) ? `Line${l.count > 1 ? "s" : ""} ${l.lines}` : l.lines}</small></>))}
        {r.unread.map((u) => line(u.column, <TriangleAlert size={14} aria-hidden="true" />, <><b>{plural(u.count, "cell")} in "{u.column}" could not be read</b><small>{u.examples.map((e) => `"${e.text}" on line ${e.line}`).join(", ")}</small></>, "difference"))}
        {r.notes.map((n) => line(n, <span className="dash" aria-hidden="true">–</span>, n))}
        {!r.checks?.length && !r.left.length && !r.unread.length && !r.notes.length && line("all", <Check size={14} aria-hidden="true" />, <><b>Every line was taken</b> and every cell was understood.</>, "agrees")}
      </ul>
      <div className="row"><Link className="btn primary" to={p ? `/p/${p.id}/overview` : `/tables/${r.table?.id}`}>Open {p ? "the portfolio" : "the table"}<ArrowRight size={14} aria-hidden="true" /></Link><button type="button" className="btn" onClick={again}>Import something else</button></div>
    </>
  );
}
