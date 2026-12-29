// What the application may ask others for, what is stored here, and how to remove it.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, useAppState, type Book } from "../api";
import { kindText } from "../app/Frame";
import { Outside } from "../book/evidence";
import { day, plural, when } from "../book/model";
import { PageHead, Seg } from "../book/parts";
import { Confirm, ErrorBox, Loading } from "../components/ui";
import { useTheme } from "../lib/theme";

export interface SettingsData { sec_contact: string; sec_contact_fixed: boolean; markets_auto: boolean; online: boolean; data_dir: string; version: string; max_upload_mb: number; chain_host: string }

// Present in the desktop application only.
const shell = (window as { undercurrentDesktop?: { openDataFolder: () => void } }).undercurrentDesktop;

export function SettingsPage() {
  const qc = useQueryClient(), q = useQuery({ queryKey: ["settings"], queryFn: () => api.get<SettingsData>("/api/settings") });
  const save = useMutation({ mutationFn: (b: Partial<Pick<SettingsData, "sec_contact" | "markets_auto">>) => api.put<SettingsData>("/api/settings", b), onSuccess: (d) => { qc.setQueryData(["settings"], d); for (const k of ["book", "markets"]) qc.invalidateQueries({ queryKey: [k] }); } });
  const { theme, choose } = useTheme(), d = q.data;
  if (!d) return <div className="page"><PageHead title="Settings" />{q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : <Loading lines={6} height={18} />}</div>;
  return (
    <div className="page narrow">
      <PageHead title="Settings">Everything is stored on this computer. The application sends nothing about your data to anyone.</PageHead>
      <Contact d={d} save={(c) => save.mutate({ sec_contact: c })} busy={save.isPending} done={save.isSuccess && save.variables?.sec_contact !== undefined} error={save.isError && save.variables?.sec_contact !== undefined ? save.error : null} />
      <section className="setting">
        <div><h2>Markets</h2><p>Reads new daily values when the application starts, and again when you open Markets some hours later.</p></div>
        <label className="switch"><input type="checkbox" checked={d.markets_auto} disabled={!d.online || save.isPending} onChange={(e) => save.mutate({ markets_auto: e.target.checked })} />Read by itself</label>
      </section>
      <section className="setting"><div><h2>Appearance</h2><p>Dark, light, or the same as the computer.</p></div><Seg label="Theme" value={theme} options={[["dark", "Dark"], ["light", "Light"], ["system", "Computer"]]} onChange={choose} /></section>
      <Portfolios />
      <section className="setting tall"><div><h2>On this computer</h2></div>
        <dl className="facts wide"><div><dt>Data folder</dt><dd><span className="mono small wrap">{d.data_dir}</span>{shell && <> <button type="button" className="linkbtn" onClick={() => shell.openDataFolder()}>Open</button></>}</dd></div><div><dt>Largest file</dt><dd>{d.max_upload_mb} MB</dd></div><div><dt>Network</dt><dd>{d.online ? "Asks only the sources named below, and web addresses you enter" : "Switched off (UC_ONLINE=false)"}</dd></div><div><dt>Version</dt><dd>{d.version}</dd></div></dl></section>
      <section className="setting tall"><div><h2>Sources</h2></div>
        <ul className="srcs">
          <li><b>U.S. Securities and Exchange Commission</b><small>Reports of business development companies. Public information. <Outside href="https://www.sec.gov/data-research/sec-markets-data/bdc-data-sets">Data sets</Outside></small></li>
          <li><b>State Street, New York Fed, U.S. Treasury, European Central Bank</b><small>Daily fund values, interest rates and exchange rates, from files each of them publishes. <Link className="linkbtn" to="/markets">Markets</Link> links every source.</small></li>
          <li><b>Kraken</b><small>Last trades of tokenised shares, crypto assets and currencies, from its public interface.</small></li>
          <li><b>GLEIF</b><small>Entries of the LEI register, free of charge under CC0.</small></li>
          <li><b>Ethereum</b><small>Public contracts of tokenised Treasury funds, read through {d.chain_host}. No wallet, no key, no transaction.</small></li>
        </ul></section>
      <Activity />
    </div>
  );
}

function Contact({ d, save, busy, done, error }: { d: SettingsData; save: (c: string) => void; busy: boolean; done: boolean; error: unknown }) {
  const [text, setText] = useState(d.sec_contact);
  useEffect(() => setText(d.sec_contact), [d.sec_contact]);
  return (
    <section className="setting tall">
      <div><h2>Contact for the SEC</h2><p>The SEC asks every program that reads its files to name a person or organisation with an e-mail address. It is sent to sec.gov with each request, and to nobody else. Without it, the stored reports work but newer ones cannot be read.</p></div>
      <form onSubmit={(e) => { e.preventDefault(); save(text.trim()); }}>
        <div className="row nowrap"><input className="input grow" value={text} disabled={d.sec_contact_fixed} onChange={(e) => setText(e.target.value)} placeholder="Your organisation contact@example.org" aria-label="Contact for the SEC" /><button className="btn" disabled={busy || d.sec_contact_fixed || text.trim() === d.sec_contact}>Save</button></div>
        {d.sec_contact_fixed && <p className="panel-note">Set by SEC_USER_AGENT in this installation.</p>}
        {done && !error && text.trim() === d.sec_contact && <p className="panel-note" role="status">{d.sec_contact ? "Saved. New reports can be read now." : "Removed."}</p>}
        {!!error && <ErrorBox error={error} title="Not saved." />}
      </form>
    </section>
  );
}

function Portfolios() {
  const q = useAppState(), qc = useQueryClient(), [ask, setAsk] = useState<Book | null>(null);
  const drop = useMutation({ mutationFn: (id: string) => api.del(`/api/portfolios/${id}`), onSuccess: (_, id) => { setAsk(null); qc.removeQueries({ queryKey: ["book", id] }); for (const k of ["state", "lenders"]) qc.invalidateQueries({ queryKey: [k] }); } });
  const books = q.data?.portfolios || [];
  return (
    <section className="setting tall"><div><h2>Portfolios</h2><p><Link className="linkbtn" to="/lenders">Open a lender</Link> or <Link className="linkbtn" to="/import">import your own</Link>.</p></div>
      <div>
        {!books.length && <p className="muted">None is open.</p>}
        <ul className="booklist">{books.map((b) => <li key={b.id}><Link className="rowname" to={`/p/${b.id}/overview`}>{b.short}</Link><small>{kindText(b)}, {plural(b.periods, "balance date")}, latest {day(b.period)}</small><button type="button" className="iconbtn" aria-label={`Remove ${b.short}`} onClick={() => setAsk(b)}><Trash2 size={14} /></button></li>)}</ul>
        {drop.isError && <ErrorBox error={drop.error} title="Not removed." />}
      </div>
      {ask && <Confirm title={`Remove ${ask.short}?`} action="Remove" busy={drop.isPending} onNo={() => setAsk(null)} onYes={() => drop.mutate(ask.id)}><p>{ask.kind === "sec" ? "Its stored records are deleted from this computer. You can open the lender again at any time; reports you read from the SEC later would have to be read again." : "Its positions, all dates included, are deleted from this computer. This cannot be undone. Your original file is not touched."}</p></Confirm>}
    </section>
  );
}

function Activity() {
  const [n, setN] = useState(6), q = useQuery({ queryKey: ["state", "activity", n], queryFn: () => api.get<{ rows: { at: string; kind: string; text: string }[] }>(`/api/activity?limit=${n}`), placeholderData: (o) => o });
  const rows = q.data?.rows || [];
  return (
    <section className="setting tall"><div><h2>What was done here</h2></div>
      <div>{!rows.length ? <p className="muted">Nothing yet.</p> : <ul className="srcs">{rows.map((r, i) => <li key={i}><small><span className="num muted">{when(r.at)}</span> {r.text}</small></li>)}</ul>}{rows.length >= n && <button type="button" className="more-btn" onClick={() => setN(200)}>Show earlier</button>}</div>
    </section>
  );
}
