// Small pieces shared by the pages of a portfolio.
import type { ReactNode } from "react";
import { pct, money } from "./model";

/** Solid for what is held directly, hatched for the share held through the joint venture. */
export function SplitBar({ direct, through, max }: { direct: number; through: number; max: number }) {
  const w = (v: number) => `${Math.max((100 * v) / (max || 1), v > 0 ? 0.6 : 0)}%`;
  return (
    <span className="split-bar" title={`Direct ${money(direct)}${through ? `, through the joint venture ${money(through)}` : ""}`}>
      {direct > 0 && <i className="direct" style={{ width: w(direct) }} />}{through > 0 && <i className="through" style={{ width: w(through) }} />}
    </span>
  );
}

/** Fair value as a share of cost. Only a value well below cost is set apart, so the eye finds those. */
export function Mark({ v }: { v: number | null }) {
  return v === null ? <span className="muted">—</span> : <span className={v < 0.8 ? "lowmark" : ""}>{pct(v)}</span>;
}

/** A market move: percent for a price, percentage points for a rate that is itself in percent. */
export function moved(v: number | null | undefined, unit: string): string {
  if (typeof v !== "number" || !Number.isFinite(v)) return "—";
  const a = Math.abs(unit === "%" ? v : v * 100).toFixed(2), sign = Number(a) === 0 ? "" : v > 0 ? "+" : "−";
  return unit === "%" ? `${sign}${a} pts` : `${sign}${a}%`;
}
/** The class of a price that went down. A change that is written as 0.00% has not fallen. */
export const fell = (v: number | null | undefined, unit = ""): string => (moved(v, unit).startsWith("−") ? " fell" : "");

export function PageHead({ title, children, aside }: { title: string; children?: ReactNode; aside?: ReactNode }) {
  return <header className="page-head"><div><h1 className="page-title">{title}</h1>{children && <p className="lede">{children}</p>}</div>{aside && <div className="head-actions">{aside}</div>}</header>;
}

export function Seg<T extends string>({ value, options, onChange, label }: { value: T; options: [T, string][]; onChange: (v: T) => void; label: string }) {
  return <div className="seg" role="group" aria-label={label}>{options.map(([k, text]) => <button key={k} type="button" className={k === value ? "on" : ""} aria-pressed={k === value} onClick={() => onChange(k)}>{text}</button>)}</div>;
}
