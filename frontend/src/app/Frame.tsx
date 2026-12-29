// The frame around every page: which portfolio is in view, where to go, search, and the page.
import { Check, ChevronsUpDown, Landmark, Menu, Monitor, Moon, Search, Sun, Upload } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAppState, type Book } from "../api";
import { day, money } from "../book/model";
import { Mark } from "../components/Brand";
import { PageBoundary } from "../components/PageBoundary";
import { readStore } from "../lib/storage";
import { useTheme } from "../lib/theme";
import { Commands } from "./Commands";
import { bookAreas, locate, WORLD_AREAS, type Area } from "./nav";

export const LAST_BOOK = "uc.book";
export const kindText = (b: Pick<Book, "kind">) => (b.kind === "sec" ? "SEC filings" : "Your file");

/** The portfolio the menu belongs to: the one in the address, else the one opened last, else the first. */
export function useCurrentBook(pid?: string): Book | undefined {
  const books = useAppState().data?.portfolios;
  if (pid) return books?.find((b) => b.id === pid);
  const last = readStore(LAST_BOOK);
  return books?.find((b) => b.id === last) || books?.[0];
}

function BookSwitch({ book, inBook }: { book: Book | undefined; inBook: boolean }) {
  const [open, setOpen] = useState(false);
  const nav = useNavigate(), loc = useLocation(), box = useRef<HTMLDivElement>(null);
  const books = useAppState().data?.portfolios || [];
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  const go = (to: string) => { setOpen(false); nav(to); };
  const page = (inBook && loc.pathname.split("/")[3]) || "overview"; // the same view of the other portfolio
  return (
    <div className="bsw" ref={box}>
      <button type="button" aria-expanded={open} aria-haspopup="true" aria-label={book ? `Portfolio: ${book.short}. Change portfolio` : "No portfolio open. Choose one"} onClick={() => setOpen((v) => !v)}>
        <div><b>{book ? book.short : "No portfolio yet"}</b><span>{book ? `${kindText(book)}, ${day(book.period)}` : "Choose or import one"}</span></div><ChevronsUpDown size={14} aria-hidden="true" />
      </button>
      {open && (
        <div className="bsw-menu">
          <div className="bsw-list">
            {books.map((b) => (
              <button key={b.id} type="button" aria-current={b.id === book?.id} onClick={() => go(`/p/${b.id}/${page}`)}>
                <b>{b.short}{b.id === book?.id && <Check size={13} aria-hidden="true" />}</b><span>{kindText(b)}, {day(b.period)}, {money(b.investments, { currency: b.currency })}</span>
              </button>
            ))}
          </div>
          <button type="button" className="add" onClick={() => go("/lenders")}><Landmark size={14} aria-hidden="true" />Open another lender</button>
          <button type="button" className="add" onClick={() => go("/import")}><Upload size={14} aria-hidden="true" />Import your own portfolio</button>
        </div>
      )}
    </div>
  );
}

export function Frame({ pid, context, notice, foot, link = (p) => p, children }: { pid?: string; context?: ReactNode; notice?: ReactNode; foot?: ReactNode; link?: (path: string) => string; children: ReactNode }) {
  const loc = useLocation(), nav = useNavigate();
  const { theme, cycle } = useTheme();
  const [menu, setMenu] = useState(false);
  const [find, setFind] = useState(false);
  const pending = useRef(false);
  const book = useCurrentBook(pid), id = pid || book?.id, kind = book?.kind || "sec";
  const mine = useMemo(() => (id ? bookAreas(id, kind) : []), [id, kind]);
  const areas = useMemo(() => [...mine, ...WORLD_AREAS], [mine]);
  const here = locate(areas, loc.pathname);
  const at = useCallback((to: string) => (pid && to.startsWith("/p/") ? link(to) : to), [pid, link]);
  useEffect(() => { setMenu(false); }, [loc.pathname]);
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement, typing = ["INPUT", "TEXTAREA", "SELECT"].includes(t?.tagName) || t?.isContentEditable;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setFind((p) => !p); return; }
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "/") { e.preventDefault(); setFind(true); return; }
      if (pending.current) {
        pending.current = false;
        const hit = areas.flatMap((a) => a.pages).find((p) => p.key === e.key.toLowerCase());
        if (hit) nav(at(hit.to));
        return;
      }
      if (e.key === "g") { pending.current = true; setTimeout(() => { pending.current = false; }, 900); }
    };
    window.addEventListener("keydown", down);
    return () => window.removeEventListener("keydown", down);
  }, [areas, nav, at]);

  const entry = (a: Area) => {
    const on = here?.area === a, many = a.pages.length > 1;
    return (
      <div key={a.label}>
        <Link to={at(a.pages[0].to)} className={`side-link${on ? " active" : ""}`} aria-current={on && !many ? "page" : undefined}><a.icon size={16} strokeWidth={1.8} aria-hidden="true" /><span className="lbl">{a.label}</span></Link>
        {on && many && (
          <div className="side-sub">{a.pages.map((p) => <Link key={p.to} to={at(p.to)} className={`side-link${here?.page === p ? " active" : ""}`} aria-current={here?.page === p ? "page" : undefined} title={`g then ${p.key}`}><span className="lbl">{p.label}</span></Link>)}</div>
        )}
      </div>
    );
  };

  return (
    <div className="shell">
      <a href="#main" className="skip">Skip to content</a>
      <nav className={`sidebar${menu ? " open" : ""}`} aria-label="Primary">
        <Link to={mine[0] ? at(mine[0].pages[0].to) : "/lenders"} className="side-brand" aria-label="Undercurrent, start page"><Mark size={24} />Undercurrent</Link>
        <BookSwitch book={book} inBook={!!pid} />
        {mine.length > 0 && <div className="side-areas" role="group" aria-label="This portfolio">{mine.map(entry)}</div>}
        <div className="side-areas apart" role="group" aria-label="Everything else">{WORLD_AREAS.filter((a) => !a.quiet).map(entry)}</div>
        <div className="side-foot"><div className="side-areas">{WORLD_AREAS.filter((a) => a.quiet).map(entry)}</div>{foot}</div>
      </nav>
      {menu && <div className="drawer-bg" onClick={() => setMenu(false)} aria-hidden="true" />}
      <header className="topbar">
        <button className="iconbtn menubtn" onClick={() => setMenu((v) => !v)} aria-label="Open navigation"><Menu size={18} /></button>
        {context && <div className="topctx">{context}</div>}
        <div className="top-right">
          <button className="searchbtn" onClick={() => setFind(true)} aria-label="Search and commands"><Search size={14} aria-hidden="true" /><span className="lbl">Search everything</span><kbd>Ctrl K</kbd></button>
          <button className="iconbtn" onClick={cycle} aria-label={`Theme: ${theme}. Change`} title={`Theme: ${theme}`}>{theme === "dark" ? <Moon size={16} /> : theme === "light" ? <Sun size={16} /> : <Monitor size={16} />}</button>
        </div>
      </header>
      <div className="body"><main className="main" id="main">{notice}<PageBoundary key={loc.pathname}>{children}</PageBoundary></main></div>
      {find && <Commands book={pid && book ? book : undefined} areas={areas} at={at} cycleTheme={cycle} onClose={() => setFind(false)} />}
    </div>
  );
}
