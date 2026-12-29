// Small pieces shared by the pages of the real workspace.
import type { ReactNode } from "react";
import { pct, usd } from "./model";

/** Solid for what is held directly, hatched for the share held through the joint venture. */
export function SplitBar({ direct, through, max }: { direct: number; through: number; max: number }) {
  const w = (v: number) => `${Math.max((100 * v) / (max || 1), v > 0 ? 0.6 : 0)}%`;
  return (
    <span className="split-bar" title={`Direct ${usd(direct)}${through ? `, through the joint venture ${usd(through)}` : ""}`}>
      {direct > 0 && <i className="direct" style={{ width: w(direct) }} />}{through > 0 && <i className="through" style={{ width: w(through) }} />}
    </span>
  );
}

/** Fair value as a share of cost. Only a value well below cost is set apart, so the eye finds those. */
export function Mark({ v }: { v: number | null }) {
  return v === null ? <span className="muted">—</span> : <span className={v < 0.8 ? "lowmark" : ""}>{pct(v)}</span>;
}

export function PageHead({ title, children, aside }: { title: string; children?: ReactNode; aside?: ReactNode }) {
  return <header className="page-head"><div><h1 className="page-title">{title}</h1>{children && <p className="lede">{children}</p>}</div>{aside && <div className="head-actions">{aside}</div>}</header>;
}

export function Seg<T extends string>({ value, options, onChange, label }: { value: T; options: [T, string][]; onChange: (v: T) => void; label: string }) {
  return <div className="seg" role="group" aria-label={label}>{options.map(([k, text]) => <button key={k} type="button" className={k === value ? "on" : ""} aria-pressed={k === value} onClick={() => onChange(k)}>{text}</button>)}</div>;
}
