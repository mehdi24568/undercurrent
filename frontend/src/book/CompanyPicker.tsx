// Type a name, pick a company. Lists only names that stand in the stored records.
import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useSettled } from "../lib/hooks";
import { useBook, type Company } from "./context";
import { money } from "./model";

export function CompanyPicker({ onPick, placeholder = "Find a company", heldOnly = false }: { onPick: (c: Company) => void; placeholder?: string; heldOnly?: boolean }) {
  const { pid, known, info } = useBook();
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [i, setI] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const s = useSettled(q.trim());
  const found = useQuery({ queryKey: ["book", pid, "search", s, known], queryFn: () => api.get<{ key: string; name: string; total: number | null; held: boolean }[]>(`/api/portfolios/${pid}/search?q=${encodeURIComponent(s)}${known ? `&known=${known}` : ""}`), enabled: s.length >= 2 });
  const hits = s.length >= 2 ? (found.data || []).filter((h) => !heldOnly || h.held).slice(0, 8) : [];
  useEffect(() => setI(0), [s]);
  useEffect(() => {
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, []);
  const pick = (k: number) => { const h = hits[k]; if (h) { onPick({ key: h.key, name: h.name }); setQ(""); setOpen(false); } };
  return (
    <div className="copick" ref={box}>
      <label className="findbox"><Search size={14} aria-hidden="true" />
        <input value={q} placeholder={placeholder} aria-label={placeholder} role="combobox" aria-expanded={open && hits.length > 0} aria-controls="company-hits" onFocus={() => setOpen(true)} onChange={(e) => { setQ(e.target.value); setOpen(true); }}
          onKeyDown={(e) => { if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(hits.length - 1, x + 1)); } else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); } else if (e.key === "Enter") { e.preventDefault(); pick(i); } else if (e.key === "Escape") setOpen(false); }} />
      </label>
      {open && s.length >= 2 && !found.isLoading && (
        <ul id="company-hits" role="listbox">
          {hits.map((h, k) => <li key={h.key} role="option" aria-selected={k === i} className={k === i ? "on" : ""} onMouseEnter={() => setI(k)} onMouseDown={(e) => { e.preventDefault(); pick(k); }}><span>{h.name}</span><small className="num">{h.held ? money(h.total) : "not held now"}</small></li>)}
          {!hits.length && <li className="muted">No company of that name in {info.kind === "file" ? "your files" : "the filings"}</li>}
        </ul>
      )}
    </div>
  );
}
