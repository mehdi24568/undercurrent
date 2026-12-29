// Where an investigation could start. Chosen by rule from current alerts; nothing here has been opened or reviewed by anyone.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { money, stamp } from "../lib/format";
import { Empty, ErrorBox, Loading, Sev } from "./ui";

interface Suggestion {
  theme: string; theme_label: string; question: string; group_id: number; name: string; exposure: number; severity: string; title: string; next_step: string; signal_codes: string[];
  facts: { title: string; detail: string; code: string; basis: string; observed_at: string; evidence: number }[];
}
interface Payload { suggestions: Suggestion[]; candidates: number; active: number; as_of: string; note: string }

export const useSuggestions = () => useQuery({ queryKey: ["suggestions"], queryFn: () => api.get<Payload>("/api/investigations/suggestions") });

export function useOpenInvestigation() {
  const qc = useQueryClient();
  const nav = useNavigate();
  return useMutation({
    mutationFn: (b: { gid: number; purpose?: string; codes?: string[] }) => api.post("/api/investigations", { subject_type: "group", subject_id: String(b.gid), purpose: b.purpose || "monitoring", ...(b.codes ? { signal_codes: b.codes } : {}) }),
    onSuccess: (r: any) => { for (const k of ["investigations", "suggestions", "feed", "entity-context"]) qc.invalidateQueries({ queryKey: [k] }); nav(`/investigations/${r.id}`); },
  });
}

export function Suggestions() {
  const { can } = useAuth();
  const q = useSuggestions();
  const open = useOpenInvestigation();
  if (q.isError) return <ErrorBox error={q.error} retry={() => q.refetch()} />;
  if (!q.data) return <Loading lines={6} />;
  if (!q.data.suggestions.length) return <Empty title="Nothing to suggest">No critical or high alert is without an investigation.</Empty>;
  return (
    <>
      <p className="small ink2" style={{ margin: "0 0 4px" }}>{q.data.note}</p>
      {open.isError && <ErrorBox error={open.error} />}
      <ol className="sugg">
        {q.data.suggestions.map((s) => (
          <li key={`${s.theme}-${s.group_id}`}>
            <div>
              <div className="row" style={{ gap: 8 }}><Sev s={s.severity} /><span className="muted small">{s.theme_label}</span></div>
              <h3>{s.question}</h3>
              <div className="small"><Link className="linkbtn name" to={`/obligor/${s.group_id}`}>{s.name}</Link> <span className="num muted">{money(s.exposure)} exposure</span></div>
            </div>
            <ul>{s.facts.map((f) => <li key={f.code}><b>{f.title}</b><span className="sub">{f.detail}</span><span className="sub">{f.basis} · dated {stamp(f.observed_at, false)} · {f.evidence} record{f.evidence === 1 ? "" : "s"}</span></li>)}</ul>
            <div className="sugg-act">
              <p className="small ink2">{s.next_step}</p>
              <div className="row" style={{ gap: 6 }}>
                {can("investigate") && <button className="btn sm primary" disabled={open.isPending} onClick={() => open.mutate({ gid: s.group_id, codes: s.signal_codes })}>{open.isPending && open.variables?.gid === s.group_id ? "Opening…" : "Open investigation"}</button>}
                <Link className="btn sm" to={`/timeline/${s.group_id}`}>Timeline</Link>
              </div>
            </div>
          </li>
        ))}
      </ol>
      <p className="panel-note">{q.data.candidates} companies have alerts serious enough to open one. This list shows the most serious for each question. <Link to="/feed">All alerts</Link></p>
    </>
  );
}
