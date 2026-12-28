import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { money } from "../lib/format";

export interface Hit { id: string; label: string; sub: string; exposure?: number | null }

/** Type-ahead for companies, or for anything in the graph when `source` is "graph". Arrow keys and Enter work. */
export function CompanySearch({ onPick, source = "companies", placeholder = "Open another company", width = 230 }: { onPick: (hit: Hit) => void; source?: "companies" | "graph"; placeholder?: string; width?: number }) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { const t = setTimeout(() => setQ(text.trim()), 140); return () => clearTimeout(t); }, [text]);
  useEffect(() => setI(0), [q]);
  useEffect(() => {
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setText(""); };
    window.addEventListener("mousedown", away);
    return () => window.removeEventListener("mousedown", away);
  }, []);
  const res = useQuery({
    queryKey: ["pick", source, q], enabled: q.length >= 2, queryFn: async (): Promise<Hit[]> => {
      if (source === "graph") return (await api.get(`/api/graph/search?q=${encodeURIComponent(q)}`)).results.map((r: any) => ({ id: r.id, label: r.label, sub: [r.sub, r.match].filter(Boolean).join(" · ") || r.kind.replace(/_/g, " "), exposure: r.exposure }));
      return (await api.get(`/api/search?q=${encodeURIComponent(q)}`)).results.filter((r: any) => r.group_id).map((r: any) => ({ id: String(r.group_id), label: r.name, sub: r.sector_name, exposure: r.total_ead }));
    },
  });
  const hits = text.trim().length >= 2 ? (res.data || []).slice(0, 8) : [];
  const pick = (h?: Hit) => { if (h) { onPick(h); setText(""); } };
  return (
    <div className="picker" ref={box} style={{ width }}>
      <Search size={13} aria-hidden="true" />
      <input className="input" value={text} placeholder={placeholder} aria-label={placeholder} role="combobox" aria-expanded={hits.length > 0} aria-controls="picker-list" onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(hits.length - 1, x + 1)); } else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); }
          else if (e.key === "Enter") { e.preventDefault(); pick(hits[i]); } else if (e.key === "Escape") setText("");
        }} />
      {text.trim().length >= 2 && (
        <ul id="picker-list" role="listbox">
          {hits.map((h, k) => <li key={h.id} role="option" aria-selected={k === i} className={k === i ? "on" : ""} onMouseEnter={() => setI(k)} onMouseDown={(e) => { e.preventDefault(); pick(h); }}><span>{h.label}<span className="sub">{h.sub}</span></span>{h.exposure ? <span className="num">{money(h.exposure)}</span> : null}</li>)}
          {!hits.length && <li className="none">{res.isFetching || q !== text.trim() ? "Searching…" : res.isError ? "Search is not available" : "Nothing by that name"}</li>}
        </ul>
      )}
    </div>
  );
}
