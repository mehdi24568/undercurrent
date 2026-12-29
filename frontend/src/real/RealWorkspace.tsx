// The real-data workspace: one lender's portfolio as its SEC filings state it.
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, ChevronDown, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, ApiError } from "../api";
import { useAuth } from "../auth";
import { Frame, Palette, useSettled, type PaletteItem } from "../components/Frame";
import { REAL_AREAS } from "../components/nav";
import { ErrorBox, Loading } from "../components/ui";
import { Login } from "../pages/Login";
import { RealProvider, useReal, useRealContext } from "./context";
import { FigureDrawer, PositionDrawer } from "./evidence";
import { day, usd, when, type Figure, type RealContext } from "./model";
import { Changes } from "./pages/Changes";
import { ExposurePage } from "./pages/Exposure";
import { Overview } from "./pages/Overview";
import { Positions } from "./pages/Positions";
import { Relationships } from "./pages/Relationships";
import { Scenarios } from "./pages/Scenarios";
import { Datasets, Filings, Library } from "./pages/Sources";
import { Timeline } from "./pages/Timeline";

export function RealWorkspace() {
  const { user, ready } = useAuth();
  const q = useRealContext();
  const [figure, setFigure] = useState<Figure | null>(null);
  const [position, setPosition] = useState<number | null>(null);
  const nav = useNavigate(), location = useLocation();
  const showFigure = useCallback((f: Figure) => { setPosition(null); setFigure(f); }, []);
  const showPosition = useCallback((id: number) => { setFigure(null); setPosition(id); }, []);
  if (q.isError && q.error instanceof ApiError && q.error.status === 401 && !user) return ready ? <Login /> : null;
  if (!q.data) {
    const early = q.error instanceof ApiError && q.error.status === 404 && /published by/.test(q.error.message);
    return (
      <Frame world="real" areas={REAL_AREAS} search="Find a company" palette={() => null}>
        <div className="page">
          {q.isError ? (
            <>
              <h1 className="page-title">{early ? "Nothing was public yet" : "The filings cannot be shown"}</h1>
              {early ? <p className="lede">Nothing about this company had been published by {day(new URLSearchParams(location.search).get("known"))}. <button className="linkbtn" onClick={() => nav("/real")}>Show what is known today</button></p>
                : <><p className="lede">No other figures are shown in their place.</p><div className="mt16"><ErrorBox error={q.error} retry={() => q.refetch()} /></div></>}
            </>
          ) : <><p className="muted" role="status">Reading the stored SEC records. The first start takes a few seconds longer.</p><Loading lines={6} height={18} /></>}
        </div>
      </Frame>
    );
  }
  return (
    <RealProvider info={q.data} onFigure={showFigure} onPosition={showPosition}>
      <RealFrame>
        <Routes>
          <Route index element={<Overview />} />
          <Route path="positions" element={<Positions />} />
          <Route path="exposure" element={<ExposurePage />} />
          <Route path="exposure/:key" element={<ExposurePage />} />
          <Route path="relationships" element={<Relationships />} />
          <Route path="changes" element={<Changes />} />
          <Route path="timeline" element={<Timeline />} />
          <Route path="monitoring" element={<Navigate to="/real/changes" replace />} />
          <Route path="scenarios" element={<Scenarios />} />
          <Route path="sources" element={<Filings />} />
          <Route path="sources/datasets" element={<Datasets />} />
          <Route path="sources/library" element={<Library />} />
          <Route path="*" element={<div className="page"><h1 className="page-title">Not found</h1><p className="lede">This page does not exist. Use Ctrl K to search.</p></div>} />
        </Routes>
      </RealFrame>
      {figure && <FigureDrawer f={figure} onClose={() => setFigure(null)} />}
      {position !== null && <PositionDrawer id={position} onClose={() => setPosition(null)} />}
    </RealProvider>
  );
}

function RealFrame({ children }: { children: ReactNode }) {
  const { info, known, setKnown, to } = useReal();
  const { user, logout } = useAuth();
  return (
    <Frame world="real" areas={REAL_AREAS} link={to} search="Find a company" context={<><PeriodPicker /><KnownPicker /></>}
      tools={user && <button className="btn sm ghost hide-sm" onClick={logout} title={`Signed in as ${user.display_name}`}>Sign out</button>}
      notice={known && <div className="knownbar" role="status"><CalendarClock size={14} aria-hidden="true" /><span>You see only what had been published by <b>{day(known)}</b>.</span><button className="linkbtn" onClick={() => setKnown(null)}>Back to today</button></div>}
      foot={<Freshness info={info} />}
      palette={(close, cycle) => <Commands onClose={close} toggleTheme={cycle} />}>
      {children}
    </Frame>
  );
}

/** A stored copy is called a stored copy, with its date. */
function Freshness({ info }: { info: RealContext }) {
  return (
    <p className="fresh" title={`${info.datasets.count} SEC data sets, the newest with ${info.datasets.covers}. Retrieved ${when(info.retrieved_at)}`}>
      Stored copy, not a live feed.<br />SEC records retrieved {day(info.retrieved_at)}.
      {info.stale && <><br /><b>A newer report was due by {day(info.next_due)}.</b></>}
    </p>
  );
}

function Popover({ button, label, children }: { button: ReactNode; label: string; children: (close: () => void) => ReactNode }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className="pop" ref={box}>
      <button type="button" className="ctxbtn" aria-expanded={open} aria-label={label} onClick={() => setOpen((v) => !v)}>{button}<ChevronDown size={13} aria-hidden="true" /></button>
      {open && <div className="pop-body">{children(() => setOpen(false))}</div>}
    </div>
  );
}

function PeriodPicker() {
  const { info, period, setPeriod } = useReal();
  return (
    <Popover label={`Reporting period ${day(period)}. Change`} button={<><span className="hide-sm muted">Positions at</span> <b>{day(period)}</b></>}>
      {(close) => (
        <ul className="pop-list" role="listbox" aria-label="Reporting periods">
          {info.periods.map((p, i) => {
            const f = p.versions[p.versions.length - 1];
            return (
              <li key={p.period}>
                <button type="button" role="option" aria-selected={p.period === period} onClick={() => { setPeriod(i === 0 ? null : p.period); close(); }}>
                  <b>{day(p.period)}</b><span>{f.form}{p.versions.length > 1 ? ", amended" : ""} · public since {day(f.available)}</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </Popover>
  );
}

function KnownPicker() {
  const { info, known, setKnown } = useReal();
  const first = info.periods[info.periods.length - 1]?.versions[0].available?.slice(0, 10);
  const [draft, setDraft] = useState(known || "");
  useEffect(() => setDraft(known || ""), [known]);
  return (
    <Popover label={known ? `As known on ${day(known)}. Change` : "As known today. Change the date"} button={known ? <>As known on <b>{day(known)}</b></> : <span className="muted">As known today</span>}>
      {(close) => (
        <form className="pop-form" onSubmit={(e) => { e.preventDefault(); setKnown(draft || null); close(); }}>
          <p>Hide every filing that was not public yet on a past date.</p>
          <label className="field">Date<input className="input" type="date" value={draft} min={known ? undefined : first} onChange={(e) => setDraft(e.target.value)} /></label>
          <div className="row"><button className="btn sm primary" disabled={!draft}>Show that day</button>{known && <button type="button" className="btn sm ghost" onClick={() => { setKnown(null); close(); }}><X size={13} />Today</button>}</div>
        </form>
      )}
    </Popover>
  );
}

function Commands({ onClose, toggleTheme }: { onClose: () => void; toggleTheme: () => void }) {
  const { to, known } = useReal();
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const s = useSettled(q.trim());
  const found = useQuery({ queryKey: ["real", "search", s, known], queryFn: () => api.get<{ key: string; name: string; total: number | null; held: boolean }[]>(`/api/real/search?q=${encodeURIComponent(s)}${known ? `&known=${known}` : ""}`), enabled: s.length >= 2 });
  const items = useMemo(() => {
    const out: PaletteItem[] = (s.length >= 2 && found.data ? found.data : []).map((r) => ({ group: "Companies", label: r.name, sub: r.held ? `${usd(r.total)} connected exposure` : "not in the latest filing", run: () => nav(r.held ? to(`/real/exposure/${encodeURIComponent(r.key)}`) : to("/real/timeline", { company: r.key })) }));
    const l = q.toLowerCase();
    for (const p of REAL_AREAS.flatMap((a) => a.pages)) if (!l || p.label.toLowerCase().includes(l)) out.push({ group: "Go to", label: p.label, sub: `g ${p.key}`, run: () => nav(to(p.to)) });
    for (const a of [{ label: "Change theme", run: toggleTheme }, { label: "Open the synthetic sandbox", run: () => nav("/overview") }]) if (!l || a.label.toLowerCase().includes(l)) out.push({ group: "Actions", ...a });
    return out;
  }, [found.data, s, q, nav, to, toggleTheme]);
  return <Palette q={q} setQ={setQ} items={items} placeholder="Search the borrowers in the filings, or type a command…" onClose={onClose} />;
}
