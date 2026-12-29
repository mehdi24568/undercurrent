import { X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import type { Job } from "../api";

export function Loading({ lines = 4, height = 14 }: { lines?: number; height?: number }) {
  return (
    <div className="stack" aria-busy="true" aria-label="Loading">
      {Array.from({ length: lines }).map((_, i) => <div key={i} className="skeleton" style={{ height, width: `${92 - i * 11}%` }} />)}
    </div>
  );
}

export function ErrorBox({ error, retry, title = "Could not load." }: { error: unknown; retry?: () => void; title?: string }) {
  const said = error instanceof Error ? error.message : "Something went wrong.", msg = /[.!?]$/.test(said) ? said : `${said}.`;
  return <div className="errorbox" role="alert"><b>{title}</b> {msg} {retry && <button className="btn sm ghost" onClick={retry}>Try again</button>}</div>;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><b>{title}</b>{children}</div>;
}

/** Work on the server, step by step, while it runs. */
export function Progress({ job }: { job?: Job }) {
  if (!job || job.status !== "running") return null;
  return (
    <div className="progress" role="status">
      <span>{job.step || job.title}{job.of > 0 && <span className="num muted"> {job.done} of {job.of}</span>}</span>
      <i style={{ "--done": job.of ? `${(100 * job.done) / job.of}%` : "8%" } as React.CSSProperties} aria-hidden="true" />
    </div>
  );
}

/** Open drawers, the front one last, so Escape closes one at a time. */
const stack: symbol[] = [];

/** Side panel used for evidence and record details. Closes on Escape and returns focus to where it was. */
export function Drawer({ eyebrow, title, onClose, children, label }: { eyebrow?: ReactNode; title: ReactNode; onClose: () => void; children: ReactNode; label: string }) {
  const box = useRef<HTMLElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const me = Symbol("drawer");
    stack.push(me);
    box.current?.focus();
    const k = (e: KeyboardEvent) => { if (e.key === "Escape" && stack[stack.length - 1] === me) { e.stopImmediatePropagation(); close.current(); } };
    window.addEventListener("keydown", k);
    return () => { stack.splice(stack.indexOf(me), 1); window.removeEventListener("keydown", k); before?.focus?.(); };
  }, []);
  return (
    <>
      <div className="drawer-bg" onClick={onClose} aria-hidden="true" />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={label} ref={box} tabIndex={-1}>
        <div className="drawer-head">
          <div>{eyebrow && <div className="eyebrow">{eyebrow}</div>}<h2>{title}</h2></div>
          <button className="iconbtn" onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        <div className="drawer-body">{children}</div>
      </aside>
    </>
  );
}

/** A second question before something is removed for good. */
export function Confirm({ title, children, action, onYes, onNo, busy }: { title: string; children: ReactNode; action: string; onYes: () => void; onNo: () => void; busy?: boolean }) {
  return (
    <div className="overlay ask" role="dialog" aria-modal="true" aria-label={title} onKeyDown={(e) => { if (e.key === "Escape") onNo(); }}>
      <div className="askbox"><h2>{title}</h2><div>{children}</div><div className="row"><button type="button" className="btn" autoFocus onClick={onNo}>Keep it</button><button type="button" className="btn primary" disabled={busy} onClick={onYes}>{action}</button></div></div>
    </div>
  );
}
