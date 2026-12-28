import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, download } from "../api";
import { useAuth } from "../auth";
import { Mark, POSITIONING } from "../components/Brand";
import { startTour } from "../components/Tour";
import { ErrorBox, Loading, PanelHead } from "../components/ui";

declare global {
  interface Window { undercurrentDesktop?: { info: () => Promise<any>; openLogs: () => Promise<void>; openDataFolder: () => Promise<void>; restart: () => Promise<void> } }
}

function Lamp({ ok, warn }: { ok: boolean; warn?: boolean }) {
  return <span className={`lamp ${ok ? "ok" : warn ? "warn" : "bad"}`} aria-hidden="true" />;
}

export function SettingsPage() {
  const { user } = useAuth();
  const admin = user?.role === "admin";
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Settings</div>
          <h1 className="page-title">Settings <em>and system status</em></h1>
          <p className="lede">Local AI connection, storage, backups and the demonstration dataset. {admin ? "" : "Some actions need the administrator role (sign in as Platform Admin in the demo)."}</p>
        </div>
      </div>
      <div className="settings">
        <section className="panel"><AISettings admin={admin} /></section>
        <section className="panel"><SystemStatus admin={admin} /></section>
      </div>
    </div>
  );
}

function AISettings({ admin }: { admin: boolean }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["ai-settings"], queryFn: () => api.get("/api/settings/ai?refresh=true") });
  const [url, setUrl] = useState("http://127.0.0.1:11434");
  const [model, setModel] = useState("");
  useEffect(() => { if (q.data) { setUrl(q.data.config.ollama_url || "http://127.0.0.1:11434"); setModel(q.data.config.ollama_model || q.data.ollama.models?.[0]?.name || ""); } }, [q.data]);
  const save = useMutation({ mutationFn: (provider: string) => api.put("/api/settings/ai", { provider, ollama_url: url, ollama_model: model }), onSuccess: () => { qc.invalidateQueries({ queryKey: ["ai-settings"] }); qc.invalidateQueries({ queryKey: ["meta"] }); } });
  const test = useMutation({ mutationFn: () => api.post("/api/ai/test", { ollama_url: url, ollama_model: model }) });
  if (q.isError) return <ErrorBox error={q.error} />;
  const d = q.data;
  const o = d?.ollama;
  return (
    <>
      <PanelHead label="01" title="Local AI (optional)" tools={<button className="btn sm ghost" onClick={() => q.refetch()}>Refresh</button>} />
      {!d ? <Loading /> : (
        <>
          <div className="statusline"><span className="k">Mode</span><Lamp ok={d.status.mode === "llm"} warn={d.status.mode !== "llm"} />{d.status.mode === "llm" ? `Local model ${d.status.model}` : "Deterministic (no AI model)"}</div>
          <div className="statusline"><span className="k">Ollama service</span><Lamp ok={!!o?.running} />{o?.running ? `running · version ${o.version}` : `not detected${o?.error ? ` (${o.error})` : ""}`}</div>
          <div className="statusline"><span className="k">Installed models</span><Lamp ok={(o?.models || []).length > 0} warn />{(o?.models || []).map((m: any) => `${m.name} (${m.parameter_size || "?"})`).join(", ") || "none"}</div>
          {o?.selected_available && <div className="statusline"><span className="k">Capabilities</span><Lamp ok={o.tools} warn />{(o.capabilities || []).join(", ") || "—"}{o.context_length ? ` · context ${o.context_length}` : ""}</div>}
          <p className="panel-note">{d.status.note}</p>
          {admin ? (
            <div className="formrow inset" style={{ marginTop: 12 }}>
              <div className="row2">
                <label className="field">Ollama address<input className="input" value={url} onChange={(e) => setUrl(e.target.value)} /></label>
                <label className="field">Model<select className="select" value={model} onChange={(e) => setModel(e.target.value)}>
                  {(o?.models || []).map((m: any) => <option key={m.name} value={m.name}>{m.name}</option>)}{!o?.models?.length && <option value="">no models installed</option>}</select></label>
              </div>
              <div className="row">
                <button className="btn" disabled={!model || test.isPending} onClick={() => test.mutate()}>{test.isPending ? "Testing…" : "Test connection"}</button>
                <button className="btn primary" disabled={!model || save.isPending} onClick={() => save.mutate("ollama")}>Use this local model</button>
                <button className="btn ghost" onClick={() => save.mutate("none")}>Switch AI off</button>
              </div>
              {test.data && <p className="panel-note">{test.data.chat ? (test.data.chat.ok ? `Structured output test passed in ${test.data.chat.seconds}s.` : `Test failed: ${test.data.chat.error || "unexpected response"}`) : "Service or model not available."}</p>}
              {save.isError && <ErrorBox error={save.error} />}
            </div>
          ) : <p className="panel-note">Only administrators can change the AI configuration.</p>}
          {!o?.running && <><b style={{ fontSize: 12, display: "block", marginTop: 12 }}>To enable local AI</b><ol className="steps">{(o?.setup || []).map((s: string) => <li key={s}>{s}</li>)}</ol></>}
          <ul className="steps" style={{ marginTop: 12 }}>{d.principles.map((p: string) => <li key={p}>{p}</li>)}</ul>
        </>
      )}
    </>
  );
}

function SystemStatus({ admin }: { admin: boolean }) {
  const qc = useQueryClient();
  const diag = useQuery({ queryKey: ["diag"], queryFn: () => api.get("/api/admin/diagnostics") });
  const backups = useQuery({ queryKey: ["backups"], queryFn: () => api.get("/api/admin/backups"), enabled: admin });
  const backup = useMutation({ mutationFn: () => api.post("/api/admin/backup"), onSuccess: () => qc.invalidateQueries({ queryKey: ["backups"] }) });
  const restore = useMutation({ mutationFn: (name: string) => api.post("/api/admin/restore", { name }) });
  const reset = useMutation({ mutationFn: (mode: string) => api.post("/api/admin/demo-reset", { mode }), onSuccess: () => qc.invalidateQueries() });
  const job = useQuery({ queryKey: ["analytics-job"], queryFn: () => api.get("/api/admin/reanalyze"), refetchInterval: (q) => ((q.state.data as any)?.status === "running" ? 2000 : false) });
  const rerun = useMutation({ mutationFn: () => api.post("/api/admin/reanalyze"), onSuccess: () => qc.invalidateQueries({ queryKey: ["analytics-job"] }) });
  const jobStatus = job.data?.status;
  const running = jobStatus === "running" || rerun.isPending;
  useEffect(() => { if (jobStatus === "done") qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "analytics-job" }); }, [jobStatus, qc]);
  const [desk, setDesk] = useState<any>(null);
  useEffect(() => { window.undercurrentDesktop?.info().then(setDesk).catch(() => setDesk(null)); }, []);
  const d = diag.data;
  return (
    <>
      <PanelHead label="02" title="System" />
      {!d ? <Loading /> : (
        <>
          <div className="statusline"><span className="k">Application</span><Lamp ok />v{d.version}{desk ? ` · desktop ${desk.appVersion}` : d.desktop ? " · desktop" : " · browser"}</div>
          <div className="statusline"><span className="k">Backend</span><Lamp ok />Python {d.python} · {d.frozen ? "packaged" : "source"}</div>
          <div className="statusline"><span className="k">Database</span><Lamp ok />{d.database} · schema v{d.schema_version}{d.database_bytes ? ` · ${(d.database_bytes / 1e6).toFixed(1)} MB` : ""}</div>
          <div className="statusline"><span className="k">Analytics</span><Lamp ok={!d.analytics_stale} warn />{d.model_version} · run {String(d.analytics_at || "").slice(0, 16).replace("T", " ")}{d.analytics_stale ? " · refresh pending" : ""}</div>
          {d.analytics_stale && <p className="panel-note">The data or the calculation engine changed after the last run. Exposure is current. PDs and alerts still describe the earlier state{admin ? "." : ", until an administrator runs the analytics again."}</p>}
          {admin && <div className="row" style={{ margin: "8px 0" }}><button className="btn sm" disabled={running} onClick={() => rerun.mutate()}>{running ? "Running analytics…" : "Re-run analytics"}</button>
            <span className="muted" role="status" style={{ fontSize: 12 }}>{running ? "Models, alerts and losses are calculated again. This takes a minute or two." : jobStatus === "done" ? "Finished. All pages show the new results." : jobStatus === "failed" ? `Failed: ${job.data?.error}` : ""}</span></div>}
          {rerun.isError && <ErrorBox error={rerun.error} />}
          <div className="statusline"><span className="k">Data</span><Lamp ok />reporting period {d.as_of} · received to {d.knowledge_date} · generator {d.generator_version}</div>
          {d.last_migration && <div className="statusline"><span className="k">Last migration</span><Lamp ok />{d.last_migration.slice(0, 120)}</div>}
          <div className="statusline"><span className="k">Data folder</span><Lamp ok /><span style={{ overflowWrap: "anywhere" }}>{desk?.dataDir || d.data_dir || "shown to administrators"}</span></div>
          <div className="statusline"><span className="k">Connections</span><Lamp ok /><Link className="ext" to="/data?tab=registry">Sources and connectors</Link></div>
          {desk && <div className="row" style={{ margin: "10px 0" }}><button className="btn sm" onClick={() => window.undercurrentDesktop?.openLogs()}>Open logs</button><button className="btn sm" onClick={() => window.undercurrentDesktop?.openDataFolder()}>Open data folder</button></div>}
        </>
      )}
      <PanelHead label="03" title="Backups" tools={admin && <button className="btn sm" disabled={backup.isPending} onClick={() => backup.mutate()}>{backup.isPending ? "Backing up…" : "Back up now"}</button>} />
      {!admin ? <p className="panel-note">Administrators can create and restore backups.</p> : !backups.data ? <Loading lines={2} /> : (
        <>
          <ul className="mini">{backups.data.backups.slice(0, 6).map((b: any) => (
            <li key={b.name}><span>{b.name}<span className="sub">{(b.bytes / 1e6).toFixed(1)} MB · {b.modified.slice(0, 16).replace("T", " ")}</span></span>
              <span className="row" style={{ gap: 4 }}><button className="btn sm ghost" onClick={() => download(`/api/admin/backups/${b.name}`, b.name)}>Download</button>
                <button className="btn sm ghost" onClick={() => { if (window.confirm(`Restore ${b.name}? It is applied when the application restarts, replacing the current data.`)) restore.mutate(b.name); }}>Restore…</button></span></li>
          ))}{backups.data.backups.length === 0 && <li className="muted">No backups yet.</li>}</ul>
          {restore.data && <p className="panel-note">{restore.data.note} {desk && <button className="btn sm" onClick={() => window.undercurrentDesktop?.restart()}>Restart now</button>}</p>}
          <p className="panel-note">Stored in {backups.data.directory}. A backup contains the database and model artifacts; keep copies elsewhere.</p>
        </>
      )}
      <PanelHead label="04" title="Demonstration" />
      <div className="row"><button className="btn" onClick={() => startTour()}>Start the guided demo</button></div>
      {admin && (
        <div className="row" style={{ marginTop: 8 }}>
          <button className="btn" disabled={reset.isPending} onClick={() => { if (window.confirm("Clear all investigations, cases, reviews, imports and entity decisions, returning the demo to its initial state?")) reset.mutate("workflow"); }}>Reset demo workflow</button>
          <button className="btn ghost" disabled={reset.isPending} onClick={() => { if (window.confirm("Rebuild the synthetic dataset and models from scratch (1–2 minutes)? All work is cleared.")) reset.mutate("full"); }}>Rebuild dataset</button>
        </div>
      )}
      {reset.data && <p className="panel-note">{reset.data.mode === "workflow" ? "Demo workflow reset." : reset.data.note}</p>}
      <div className="row" style={{ marginTop: 22, alignItems: "center" }}><Mark size={36} /><div><b className="serif" style={{ fontSize: 18 }}>Undercurrent</b><div className="muted" style={{ fontSize: 12 }}>{POSITIONING}</div></div></div>
    </>
  );
}
