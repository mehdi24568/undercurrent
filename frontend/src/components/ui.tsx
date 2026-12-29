import { X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { ApiError } from "../api";
import { riskColor } from "../lib/format";

export function Sev({ s, label }: { s: string; label?: string }) {
  const text = label ?? (s === "critical" ? "Critical" : s === "high" ? "High" : s === "watch" ? "Watch" : s);
  return <span className={`sev ${s}`}><i aria-hidden="true" />{text}</span>;
}

export function Kind({ k }: { k: string }) {
  return <span className={`kind ${k}`}>{k}</span>;
}

export function RiskDot({ pd, title }: { pd: number | null | undefined; title?: string }) {
  return <span className="riskdot" style={{ background: riskColor(pd) }} title={title} aria-hidden="true" />;
}

export function PanelHead({ label, title, tools, as = "h2" }: { label?: string; title: ReactNode; tools?: ReactNode; as?: "h2" | "h3" }) {
  const H = as;
  return (
    <div className="panel-head">
      <H>{label && <span className="label">{label}</span>}{title}</H>
      {tools && <div className="tools">{tools}</div>}
    </div>
  );
}

export function Fig({ label, value, sub, alert, hint }: { label: ReactNode; value: ReactNode; sub?: ReactNode; alert?: boolean; hint?: string }) {
  return (
    <div className={`fig${alert ? " alert" : ""}`} title={hint}>
      <div className="l">{label}</div>
      <div className="v">{value}</div>
      {sub && <div className="s">{sub}</div>}
    </div>
  );
}

export function Loading({ lines = 4, height = 14 }: { lines?: number; height?: number }) {
  return (
    <div className="stack" aria-busy="true" aria-label="Loading">
      {Array.from({ length: lines }).map((_, i) => <div key={i} className="skeleton" style={{ height, width: `${92 - i * 11}%` }} />)}
    </div>
  );
}

export function ErrorBox({ error, retry }: { error: unknown; retry?: () => void }) {
  const said = error instanceof ApiError || error instanceof Error ? error.message : "Something went wrong.", msg = /[.!?]$/.test(said) ? said : `${said}.`;
  const hint = error instanceof ApiError && error.status === 503 ? " The dataset may not be initialised — run the install script." : "";
  return (
    <div className="errorbox" role="alert">
      <b>Could not load.</b> {msg}{hint} {retry && <button className="btn sm ghost" onClick={retry}>Retry</button>}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><b>{title}</b>{children}</div>;
}

/** Open drawers, the front one last, so Escape closes one at a time. */
const stack: symbol[] = [];

/** Side panel used for traces and record details. Closes on Escape and returns focus to where it was. */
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
          <div>{eyebrow && <div className="eyebrow"><span className="dot" />{eyebrow}</div>}<h2>{title}</h2></div>
          <button className="iconbtn" onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        <div className="drawer-body">{children}</div>
      </aside>
    </>
  );
}

const CLAIM_LABELS: Record<string, string> = {
  observed_onchain: "Observed on-chain", verified_legal: "Verified record", third_party_attribution: "Stated by a third party",
  model_inference: "Inferred", uncertain: "Uncertain", unsupported: "Unsupported",
};
/** How well a relationship is known. The label carries the meaning; the border style only supports it. */
export function ClaimClass({ c, title }: { c: string; title?: string }) {
  return <span className={`cclass ${c}`} title={title}>{CLAIM_LABELS[c] || c.replace(/_/g, " ")}</span>;
}

export function LedgerStatus({ s, label }: { s: string; label?: string }) {
  const sev = s === "break" ? "high" : s === "unresolved" ? "watch" : s === "matched" || s === "adjusted" ? "good" : "";
  return <span className={`sev ${sev}`} style={sev ? undefined : { color: "var(--muted)" }}>{sev && <i aria-hidden="true" />}{label || s}</span>;
}

export function StatusPill({ status }: { status: string }) {
  const map: Record<string, string> = { open: "Open", drafted: "Drafted", in_review: "In review", approved: "Approved", returned: "Returned", closed: "Closed" };
  const sev = status === "approved" ? "good" : status === "returned" ? "high" : status === "in_review" ? "watch" : "";
  return <span className={`sev ${sev}`} style={sev ? undefined : { color: "var(--ink-2)" }}>{sev && <i aria-hidden="true" />}{map[status] || status}</span>;
}

export const SECTOR_SHORT: Record<string, string> = {
  SWT: "Software", HCS: "Healthcare", IND: "Industrials", AUT: "Auto comp.", CRT: "Retail", BSV: "Bus. services", BLD: "Building",
  FNB: "Food & bev.", TRL: "Transport", CHM: "Chemicals", MED: "Media", UNC: "Unclassified",
};
