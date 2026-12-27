import { useMutation, useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api";

interface Answer { answer: string; mode: string; intent?: string; citations: { id: string; label: string; display: string; kind: string }[]; verification: { numbers?: number; unsupported?: string[]; verified?: boolean }; warning?: string }
interface Msg { q: string; a?: Answer; error?: string }

const SUGGEST_GROUP = ["Why is this obligor flagged?", "What is our total exposure, including look-through?", "Is there hidden leverage?", "What happens if it defaults?", "Compare with a year ago", "Which records have open points?", "What information is missing?", "What should I ask next?"];
const SUGGEST_BOOK = ["Where is the book concentrated?", "Which large exposures are only visible with look-through?", "What should I review first?", "Which exposure records do not reconcile?", "How do the stress scenarios compare?", "What do we hold in tokenised assets?"];

// Minimal, safe rendering: bold, bullets, citation chips. No HTML injection.
function renderInline(text: string, cites: Map<string, string>): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|\*[^*]+\*|\[[^\]]+\])/g);
  return parts.map((p, i) => {
    if (p.startsWith("**") && p.endsWith("**")) return <b key={i}>{p.slice(2, -2)}</b>;
    if (p.startsWith("*") && p.endsWith("*") && p.length > 2) return <em key={i}>{p.slice(1, -1)}</em>;
    if (p.startsWith("[") && p.endsWith("]")) {
      return <Fragment key={i}>{p.slice(1, -1).split(/\s*,\s*/).map((c) => <span key={c} className="cite" title={cites.get(c) || c}>{c}</span>)}</Fragment>;
    }
    return <Fragment key={i}>{p}</Fragment>;
  });
}

function Rendered({ a }: { a: Answer }) {
  const cites = new Map(a.citations.map((c) => [c.id, `${c.label}: ${c.display}`]));
  const lines = a.answer.split("\n").filter((l) => l.trim().length);
  const blocks: ReactNode[] = [];
  let list: ReactNode[] = [];
  const flush = () => { if (list.length) { blocks.push(<ul key={blocks.length}>{list}</ul>); list = []; } };
  lines.forEach((l, i) => {
    if (/^\s*[-*•]\s+/.test(l)) list.push(<li key={i}>{renderInline(l.replace(/^\s*[-*•]\s+/, ""), cites)}</li>);
    else { flush(); blocks.push(<p key={i} style={{ margin: "4px 0" }}>{renderInline(l, cites)}</p>); }
  });
  flush();
  return <>{blocks}</>;
}

export function Copilot({ groupId, caseId, onClose }: { groupId: number | null; caseId: number | null; onClose: () => void }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [q, setQ] = useState("");
  const body = useRef<HTMLDivElement>(null);
  const ctx = useQuery({ queryKey: ["group", groupId], queryFn: () => api.get(`/api/groups/${groupId}`), enabled: groupId != null, staleTime: 30_000 });
  const ask = useMutation({
    mutationFn: (question: string) => api.post<Answer>("/api/copilot/ask", { question, group_id: groupId, case_id: caseId }),
    onSuccess: (a) => setMsgs((m) => m.map((x, i) => (i === m.length - 1 ? { ...x, a } : x))),
    onError: (e: Error) => setMsgs((m) => m.map((x, i) => (i === m.length - 1 ? { ...x, error: e.message } : x))),
  });
  useEffect(() => { setMsgs([]); }, [groupId]);
  useEffect(() => { body.current?.scrollTo({ top: body.current.scrollHeight, behavior: "smooth" }); }, [msgs]);
  const send = (text: string) => {
    if (!text.trim() || ask.isPending) return;
    setMsgs((m) => [...m, { q: text.trim() }]);
    setQ("");
    ask.mutate(text.trim());
  };
  const name = groupId != null ? (ctx.data?.card?.name ?? "…") : "Whole book";
  return (
    <aside className="rail" aria-label="Analyst copilot">
      <div className="rail-head">
        <div>
          <div className="eyebrow">Copilot · context</div>
          <div style={{ fontWeight: 600, marginTop: 4 }}>{name}{caseId ? ` · case #${caseId}` : ""}</div>
        </div>
        <button className="iconbtn" onClick={onClose} aria-label="Close copilot"><X size={16} /></button>
      </div>
      <div className="rail-body" ref={body} aria-live="polite">
        {!msgs.length && (
          <div className="stack">
            <p className="small ink2" style={{ margin: 0 }}>Answers draw only on Undercurrent's own data: the evidence store, exposures, model outputs and network. Every figure is checked against its source before it is shown.</p>
            <div className="suggest">{(groupId != null ? SUGGEST_GROUP : SUGGEST_BOOK).map((s) => <button key={s} className="tag" onClick={() => send(s)}>{s}</button>)}</div>
          </div>
        )}
        {msgs.map((m, i) => (
          <div key={i} className="stack" style={{ gap: 8 }}>
            <div className="msg q">{m.q}</div>
            {m.a ? (
              <div className="msg a">
                {m.a.warning && <div className="callout" style={{ marginBottom: 6 }}>{m.a.warning}</div>}
                <Rendered a={m.a} />
                <div className="meta">
                  <span>{m.a.mode.startsWith("llm") ? `LLM · ${m.a.mode.split(":").slice(2).join(":")}` : "Deterministic (no LLM)"}</span>
                  <span>{m.a.verification.verified === false ? `⚠ unverified: ${(m.a.verification.unsupported || []).join(", ")}` : `✓ ${m.a.verification.numbers ?? 0} figures checked`}</span>
                </div>
              </div>
            ) : m.error ? <div className="errorbox">{m.error}</div> : <div className="msg a"><div className="skeleton" style={{ height: 12, width: "70%" }} /></div>}
          </div>
        ))}
      </div>
      <div className="rail-foot">
        <form onSubmit={(e) => { e.preventDefault(); send(q); }} className="row" style={{ flexWrap: "nowrap" }}>
          <input className="input w100" value={q} onChange={(e) => setQ(e.target.value)} placeholder={groupId != null ? "Ask about this obligor…" : "Ask about the book…"} aria-label="Question" maxLength={2000} />
          <button className="btn primary" disabled={!q.trim() || ask.isPending}>Ask</button>
        </form>
        <div className="footer-note mt8">Decision support only. The copilot does not make credit decisions.</div>
      </div>
    </aside>
  );
}
