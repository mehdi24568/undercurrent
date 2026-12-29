// One portfolio: a lender's, as its SEC filings state it, or one a person imported from a file.
import { CalendarClock, ChevronDown, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import { ApiError } from "../api";
import { Frame, LAST_BOOK } from "../app/Frame";
import { ErrorBox, Loading } from "../components/ui";
import { writeStore } from "../lib/storage";
import { BookProvider, useBook, useBookContext } from "./context";
import { FigureDrawer, PositionDrawer } from "./evidence";
import { day, setCurrency, when, type BookContext, type Figure } from "./model";
import { Changes } from "./pages/Changes";
import { ExposurePage } from "./pages/Exposure";
import { Overview } from "./pages/Overview";
import { Positions } from "./pages/Positions";
import { Relationships } from "./pages/Relationships";
import { Scenarios } from "./pages/Scenarios";
import { Datasets, Filings } from "./pages/Sources";
import { Timeline } from "./pages/Timeline";

export function BookWorkspace() {
  const pid = useParams().pid || "";
  const q = useBookContext();
  const [figure, setFigure] = useState<Figure | null>(null);
  const [position, setPosition] = useState<number | null>(null);
  const nav = useNavigate(), location = useLocation();
  const showFigure = useCallback((f: Figure) => { setPosition(null); setFigure(f); }, []);
  const showPosition = useCallback((id: number) => { setFigure(null); setPosition(id); }, []);
  setCurrency(q.data?.currency || "USD"); // before anything below writes an amount
  const found = !!q.data;
  useEffect(() => { if (found) writeStore(LAST_BOOK, pid); }, [pid, found]);
  useEffect(() => { setFigure(null); setPosition(null); }, [pid]);
  if (!q.data) {
    const missing = q.error instanceof ApiError && q.error.status === 404, early = missing && /published by/.test(q.error!.message);
    return (
      <Frame pid={pid}>
        <div className="page">
          {q.isError ? (
            <>
              <h1 className="page-title">{early ? "Nothing was public yet" : missing ? "This portfolio is not here" : "The records cannot be shown"}</h1>
              {early ? <p className="lede">Nothing about this company had been published by {day(new URLSearchParams(location.search).get("known"))}. <button className="linkbtn" onClick={() => nav(`/p/${pid}/overview`)}>Show what is known today</button></p>
                : missing ? <p className="lede">It may have been removed. <Link className="linkbtn" to="/lenders">Open a lender</Link> or <Link className="linkbtn" to="/import">import a file</Link>.</p>
                  : <><p className="lede">No other figures are shown in their place.</p><div className="mt16"><ErrorBox error={q.error} retry={() => q.refetch()} /></div></>}
            </>
          ) : <><p className="muted" role="status">Reading the stored records.</p><Loading lines={6} height={18} /></>}
        </div>
      </Frame>
    );
  }
  return (
    <BookProvider key={pid} pid={pid} info={q.data} onFigure={showFigure} onPosition={showPosition}>
      <BookFrame>
        <Routes>
          <Route index element={<Navigate to={`/p/${pid}/overview`} replace />} />
          <Route path="overview" element={<Overview />} />
          <Route path="positions" element={<Positions />} />
          <Route path="exposure" element={<ExposurePage />} />
          <Route path="exposure/:key" element={<ExposurePage />} />
          <Route path="relationships" element={<Relationships />} />
          <Route path="changes" element={<Changes />} />
          <Route path="timeline" element={<Timeline />} />
          <Route path="scenarios" element={<Scenarios />} />
          <Route path="sources" element={<Filings />} />
          <Route path="sources/datasets" element={<Datasets />} />
          <Route path="*" element={<div className="page"><h1 className="page-title">Not found</h1><p className="lede">This page does not exist. Use Ctrl K to search.</p></div>} />
        </Routes>
      </BookFrame>
      {figure && <FigureDrawer f={figure} onClose={() => setFigure(null)} />}
      {position !== null && <PositionDrawer id={position} onClose={() => setPosition(null)} />}
    </BookProvider>
  );
}

function BookFrame({ children }: { children: ReactNode }) {
  const { pid, info, file, known, setKnown, to } = useBook();
  return (
    <Frame pid={pid} link={to} context={<><PeriodPicker />{!file && <KnownPicker />}</>} foot={<Freshness info={info} />}
      notice={known && <div className="knownbar" role="status"><CalendarClock size={14} aria-hidden="true" /><span>You see only what had been published by <b>{day(known)}</b>.</span><button className="linkbtn" onClick={() => setKnown(null)}>Back to today</button></div>}>
      {children}
    </Frame>
  );
}

/** A stored copy is called a stored copy, with its date. */
function Freshness({ info }: { info: BookContext }) {
  if (info.kind === "file") return <p className="fresh">From your file, imported {day(info.retrieved_at)}.<br />It changes when you import again.</p>;
  return (
    <p className="fresh" title={`${info.datasets.count} SEC data sets, the newest with ${info.datasets.covers}. Retrieved ${when(info.retrieved_at)}`}>
      Reported each quarter, not live.<br />SEC records retrieved {day(info.retrieved_at)}.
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
  const { info, file, period, setPeriod } = useBook();
  return (
    <Popover label={`${file ? "Balance date" : "Reporting period"} ${day(period)}. Change`} button={<><span className="hide-sm muted">Positions at</span> <b>{day(period)}</b></>}>
      {(close) => (
        <ul className="pop-list" role="listbox" aria-label={file ? "Balance dates" : "Reporting periods"}>
          {info.periods.map((p, i) => {
            const f = p.versions[p.versions.length - 1];
            return (
              <li key={p.period}>
                <button type="button" role="option" aria-selected={p.period === period} onClick={() => { setPeriod(i === 0 ? null : p.period); close(); }}>
                  <b>{day(p.period)}</b><span>{file ? `imported ${day(f.accepted)}` : `${f.form}${p.versions.length > 1 ? ", amended" : ""} · public since ${day(f.available)}`}</span>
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
  const { info, known, setKnown } = useBook();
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
