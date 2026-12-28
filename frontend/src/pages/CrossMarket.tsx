import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { Fragment, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { BarList } from "../components/charts";
import { ClaimClass, Drawer, Empty, ErrorBox, Fig, Loading, PanelHead, RiskDot } from "../components/ui";
import { isNum, money, num, pct, pdPct, periodLabel, stamp, titleCase } from "../lib/format";

const TABS = [["book", "The bank's digital book"], ["public", "Public token contracts"], ["claims", "What counts as known"]];
const REL: Record<string, string> = {
  token_issuer: "issued by", token_represents: "represents", settlement_asset: "settles in", reserve_bank: "keeps reserves at", address_attributed: "attributed to", custodian: "held through",
  collateral_dependency: "depends on collateral", underlying_asset: "invests in",
};
const rel = (t: string) => REL[t] || t.replace(/_/g, " ");
/** Whole-dollar amounts of public tokens. The bank's book uses USD millions, so the two never share a formatter. */
export function dollars(v: number | null | undefined): string {
  if (!isNum(v)) return "—";
  const a = Math.abs(v);
  return a >= 1e9 ? `$${(v / 1e9).toFixed(2)}bn` : a >= 1e6 ? `$${(v / 1e6).toFixed(1)}m` : `$${num(v, 0)}`;
}
const short = (a: string) => (a.length > 16 ? `${a.slice(0, 8)}…${a.slice(-6)}` : a);

export function CrossMarket() {
  const [sp, setSp] = useSearchParams();
  const tab = TABS.find(([k]) => k === sp.get("tab"))?.[0] ?? "book";
  const q = useQuery({ queryKey: ["cross-market"], queryFn: () => api.get("/api/cross-market") });
  const d = q.data;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Cross-market intelligence</div>
          <h1 className="page-title">Tokenised assets, <em>on the same ledger as everything else</em></h1>
          <p className="lede">A token can hide the same borrower a bank already lends to. This page shows the bank's digital positions as the exposure ledger treats them, and reads a small set of public token contracts to show what can and cannot be known from a blockchain.</p>
        </div>
      </div>
      <div className="tabs" role="tablist">
        {TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setSp({ tab: k }, { replace: true })}>{l}</button>)}
      </div>
      {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !d ? <Loading lines={8} /> : tab === "public" ? <PublicTokens p={d.public} classes={d.claim_classes} /> : tab === "claims" ? <Claims d={d} /> : <DigitalBook b={d.book} classes={d.claim_classes} />}
      {d && <p className="panel-note mt24">{d.scope}</p>}
    </div>
  );
}

function DigitalBook({ b, classes }: { b: any; classes: any }) {
  const [cls, setCls] = useState("");
  if (!b.instruments.length) return <Empty title="No digital positions">The exposure ledger holds no records from a digital-asset book.</Empty>;
  const hit = b.overlap.filter((r: any) => r.elsewhere > 0);
  const rels = b.relationships.filter((r: any) => !cls || r.claim_class === cls);
  const present = Array.from(new Set(b.relationships.map((r: any) => r.claim_class))) as string[];
  return (
    <>
      <div className="callout" style={{ marginBottom: 16 }}>Synthetic positions of the fictional bank, {periodLabel(b.as_of)}. The names, terms and addresses below were generated for the demonstration and do not exist on any blockchain.</div>
      <div className="strip">
        <Fig label="Carrying amount" value={money(b.carrying)} sub={`${b.instruments.length} instruments`} />
        <Fig label="Counted as exposure" value={money(b.ead)} sub={<Link to="/exposure?system=digital_assets" className="linkbtn">see the ledger records</Link>} />
        <Fig label="Not counted twice" value={money(b.excluded)} sub="token of a bond we already hold" alert={b.excluded > 0} />
        <Fig label="Borrowers we already know" value={`${hit.length} of ${b.overlap.length}`} sub="also owe us through another channel" alert={hit.length > 0} />
      </div>
      <div className="grid">
        <section className="panel c12">
          <PanelHead label="01" title="How each instrument is treated" />
          <div className="tablewrap"><table className="t">
            <thead><tr><th>Instrument</th><th>Issuer</th><th className="r">Carrying</th><th className="r">EAD</th><th>Treatment</th><th>What the holder is entitled to</th></tr></thead>
            <tbody>{b.instruments.map((i: any) => (
              <tr key={i.instrument_id}><td style={{ minWidth: 190 }}><span className="name">{i.name}</span><span className="sub">{titleCase(i.type)} · {i.ref}</span></td><td>{i.issuer}</td><td className="r num">{money(i.carrying)}</td><td className="r num">{money(i.ead)}</td>
                <td style={{ minWidth: 240 }}><b className="small">{i.treatment}</b><span className="sub">{i.why}{i.unlinked > 0 ? ` ${money(i.unlinked)} sits on names not yet linked to a company.` : ""}</span></td><td className="small ink2" style={{ minWidth: 220 }}>{i.rights}</td></tr>
            ))}</tbody>
          </table></div>
        </section>
        <section className="panel c7">
          <PanelHead label="02" title="The same borrowers, reached through a token" tools={<span className="muted tiny">total exposure, USD m</span>} />
          <BarList rows={b.overlap.slice(0, 10).map((r: any) => ({ key: String(r.group_id), label: <Link to={`/obligor/${r.group_id}?tab=exposure`}><RiskDot pd={r.pd_12m} title={`PD ${pdPct(r.pd_12m)}`} /> {r.name}{r.non_accrual ? <span className="muted"> · non-accrual</span> : ""}</Link>, a: r.elsewhere, b: r.via_token }))}
            aLabel="Already in the book" bLabel="Through the tokenised fund" format={(v) => money(v)} />
          <p className="panel-note">Buying the tokenised credit fund adds exposure to companies the bank already lends to. On the token's own page they would look like new names.</p>
        </section>
        <section className="panel c5">
          <PanelHead label="03" title="Dependence on one settlement token" />
          {b.dependencies.map((x: any) => (
            <div key={x.on}>
              <table className="recon"><tbody>
                <tr><td>{x.on}, held directly</td><td className="r">{money(x.direct)}</td></tr>
                {x.through.map((t: any) => <tr key={t.name}><td>{t.name}<span className="sub">pays out in {x.on}</span></td><td className="r">{money(t.carrying)}</td></tr>)}
                <tr className="total"><td>Would be affected if the token failed</td><td className="r">{money(x.total)}</td></tr>
              </tbody></table>
              {x.reserves.length > 0 && <>
                <div className="eyebrow mt16">Where the token's reserves are kept</div>
                <ul className="mini">{x.reserves.map((r: any) => <li key={r.entity_id}><span>{r.bank}{r.is_us && <span className="pill warn" style={{ marginLeft: 6 }}>this bank</span>}<span className="sub">{r.method}</span></span><span className="right"><b className="num">{isNum(r.share) ? pct(r.share, 0) : "share unknown"}</b><span className="sub"><ClaimClass c={r.claim_class} /></span></span></li>)}</ul>
                {x.reserves.some((r: any) => r.is_us) && <p className="panel-note">The issuer keeps part of its reserves with this bank. Stress at the bank would weaken the token, and a run on the token would drain deposits.</p>}
              </>}
            </div>
          ))}
          {!b.dependencies.length && <Empty title="No shared dependency found" />}
        </section>
        <section className="panel c12">
          <PanelHead label="04" title="Relationships behind these positions" tools={<select className="select" value={cls} onChange={(e) => setCls(e.target.value)} aria-label="How well it is known"><option value="">Every level of certainty</option>{present.map((c) => <option key={c} value={c}>{classes[c].label}</option>)}</select>} />
          <Relations rows={rels} classes={classes} />
        </section>
        <section className="panel c12">
          <PanelHead label="05" title="Addresses and who they are attributed to" />
          <div className="tablewrap"><table className="t compact">
            <thead><tr><th>Address</th><th>Role</th><th>Attributed to</th><th>How well known</th><th>Method</th><th className="r">Confidence</th><th>Observed</th></tr></thead>
            <tbody>{b.addresses.map((a: any) => (
              <tr key={a.id}><td className="mono tiny">{a.address}</td><td>{a.label}<span className="sub">{titleCase(a.kind)}</span></td><td>{a.entity_label || <span className="muted">nobody</span>}</td><td><ClaimClass c={a.claim_class} title={classes[a.claim_class]?.text} /></td><td className="small ink2">{a.method}</td><td className="r num">{pct(a.confidence, 0)}</td><td className="num small">{stamp(a.observed_at, false)}</td></tr>
            ))}</tbody>
          </table></div>
          <p className="panel-note">An address is never treated as a company. Uncertain attributions are shown for investigation and are not used in any figure.</p>
        </section>
      </div>
    </>
  );
}

function Relations({ rows, classes }: { rows: any[]; classes: any }) {
  if (!rows.length) return <Empty title="No relationships at this level" />;
  return (
    <div className="tablewrap"><table className="t compact relrow">
      <thead><tr><th>Relationship</th><th>How well known</th><th>Method</th><th className="r">Confidence</th><th>Observed</th><th>Evidence</th></tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={r.id}><td><span className="ends"><b>{r.source.label}</b><span className="arrow">{rel(r.type)}</span><b>{r.target.label}</b></span></td><td><ClaimClass c={r.claim_class} title={classes[r.claim_class]?.text} /></td><td className="small ink2">{r.method}</td><td className="r num">{pct(r.confidence, 0)}</td><td className="num small">{stamp(r.observed_at, false)}</td>
          <td className="small">{r.evidence.map((e: any, i: number) => (typeof e.value === "string" && e.value.startsWith("https://") ? <a key={i} className="ext" href={e.value} target="_blank" rel="noreferrer noopener">{e.label}</a> : <span key={i} className="evref">{e.label || e.type}{e.value ? `: ${e.value}` : ""}</span>))}</td></tr>
      ))}</tbody>
    </table></div>
  );
}

const Check = ({ s }: { s: string }) => <span className={`sev ${s === "ok" ? "good" : s === "attention" ? "high" : ""}`} style={s === "unknown" ? { color: "var(--muted)" } : undefined}>{s !== "unknown" && <i aria-hidden="true" />}{s === "ok" ? "Within convention" : s === "attention" ? "Look closer" : "Unknown"}</span>;
const checkValue = (c: any) => (!isNum(c.value) ? "—" : c.key === "price_age" ? `${num(c.value, 1)} h` : pct(c.value, c.key === "price_gap" ? 2 : 1));

function PublicTokens({ p, classes }: { p: any; classes: any }) {
  const qc = useQueryClient();
  const { can } = useAuth();
  const [sel, setSel] = useState<string | null>(null);
  const read = useMutation({ mutationFn: () => api.post("/api/cross-market/observe"), onSuccess: () => qc.invalidateQueries({ queryKey: ["cross-market"] }) });
  const L = p.latest;
  const tok = p.tokens.find((t: any) => t.key === sel);
  return (
    <>
      <div className="callout info between" style={{ marginBottom: 16 }}>
        <span><b>Real public data.</b> {L ? <>{L.mode === "recorded" ? "Recorded" : "Live read"} from {p.network.label} at block <span className="num">{num(L.block.number, 0)}</span>, {stamp(L.block.time)}, through {L.endpoint}.{L.mode === "recorded" ? " This copy ships with the product and works offline." : ` Read by ${L.observed_by}.`}</> : "Nothing has been read yet."} None of these tokens is held by, or linked to, the fictional bank.</span>
        {can("observe_chain") && (p.live_enabled
          ? <button className="btn" onClick={() => read.mutate()} disabled={read.isPending} title={p.notice}><RefreshCw size={13} />{read.isPending ? "Reading the contracts…" : "Read the current state"}</button>
          : <span className="pill">live reads are switched off</span>)}
      </div>
      {read.isError && <ErrorBox error={read.error} />}
      {read.data && <p className="panel-note">Stored {read.data.stored} values from block {num(read.data.block.number, 0)}{read.data.stored === 0 ? " (this block was already stored)" : ""}.{read.data.problems.length > 0 && ` ${read.data.problems.length} value${read.data.problems.length > 1 ? "s" : ""} could not be read and stay unknown.`}</p>}
      {can("observe_chain") && p.live_enabled && <p className="panel-note" style={{ marginTop: 0 }}>{p.notice}</p>}
      {!p.tokens.length ? <Empty title="No observations stored" /> : (
        <div className="grid mt16">
          <section className="panel c12">
            <PanelHead label="01" title="What the contracts say" tools={<span className="muted tiny">tokens on {p.network.label} only</span>} />
            <div className="tablewrap"><table className="t">
              <thead><tr><th>Token</th><th className="r">Tokens issued</th><th className="r">Published price</th><th className="r">Implied value</th><th>Checks</th><th className="r" style={{ whiteSpace: "normal", maxWidth: 90 }}>Change since last read</th><th>Not known from here</th></tr></thead>
              <tbody>{p.tokens.map((t: any) => (
                <tr key={t.key} className="click" onClick={() => setSel(t.key)}>
                  <td style={{ minWidth: 180 }}><button className="linkbtn name" onClick={(e) => { e.stopPropagation(); setSel(t.key); }}>{t.symbol}</button><span className="sub">{t.label}</span></td>
                  <td className="r num">{num(t.supply, 0)}</td>
                  <td className="r num">{t.reference_price != null ? num(t.reference_price, 4) : <span className="muted">not read</span>}</td>
                  <td className="r num">{t.implied_value != null ? dollars(t.implied_value) : <span className="muted">unknown</span>}</td>
                  <td>{t.checks.map((c: any) => <div key={c.key} className="small" style={{ minWidth: 230 }}><Check s={c.status} /> <span className="muted">{c.title.toLowerCase()}{isNum(c.value) ? `, ${checkValue(c)}` : ""}</span></div>)}</td>
                  <td className="r num">{t.supply_change == null ? <span className="muted">first read</span> : pct(t.supply_change, 2)}</td>
                  <td className="small ink2" style={{ minWidth: 200 }}>{t.unknown[0] || "—"}{t.unknown.length > 1 && <span className="muted"> +{t.unknown.length - 1} more</span>}</td>
                </tr>
              ))}</tbody>
            </table></div>
            <p className="panel-note">Issued tokens and prices are read from the contracts. Implied value is tokens × price: a calculation, not an audited net asset value. The checks use our own conventions: {p.conventions.map((c: any) => c.text).join(" ")}</p>
          </section>
          <section className="panel c7">
            <PanelHead label="02" title="Published dependencies" />
            <Relations rows={p.relationships} classes={classes} />
          </section>
          <section className="panel c5">
            <PanelHead label="03" title="Reads on file" />
            <table className="t compact"><thead><tr><th>Block</th><th>Time</th><th>Origin</th><th>Read by</th></tr></thead>
              <tbody>{p.history.map((h: any) => <tr key={`${h.block.number}-${h.mode}`}><td className="num">{num(h.block.number, 0)}</td><td className="small">{stamp(h.block.time)}</td><td>{h.mode === "live" ? "Live read" : "Recorded copy"}</td><td className="small">{h.observed_by}</td></tr>)}</tbody></table>
          </section>
        </div>
      )}
      {tok && <TokenDetail t={tok} L={L} onClose={() => setSel(null)} />}
    </>
  );
}

function TokenDetail({ t, L, onClose }: { t: any; L: any; onClose: () => void }) {
  return (
    <Drawer label={`${t.symbol} details`} eyebrow={<>Public token contract · {titleCase(t.kind)}</>} title={t.label} onClose={onClose}>
      <dl className="kv"><dt>Contract</dt><dd className="mono tiny" style={{ wordBreak: "break-all" }}>{t.address}</dd><dt>Address from</dt><dd><a className="ext" href={t.address_source.url} target="_blank" rel="noreferrer noopener">{t.address_source.label}</a></dd></dl>
      <h3 className="subhead">Read from the ledger <ClaimClass c="observed_onchain" /></h3>
      <div className="tablewrap"><table className="t compact"><thead><tr><th>Value</th><th>Contract</th><th className="r">Reading</th><th>Call</th></tr></thead>
        <tbody>{t.observations.map((o: any, i: number) => <tr key={i}><td>{titleCase(o.metric)}</td><td className="mono tiny" title={o.address}>{short(o.address)}</td><td className="r num">{o.metric === "price_updated_at" && isNum(o.value) ? stamp(new Date(o.value * 1000).toISOString()) : isNum(o.value) ? num(o.value, o.metric === "price" ? 6 : 2) : String(o.value_raw).slice(0, 40)}</td><td className="mono tiny muted">{o.method}</td></tr>)}</tbody></table></div>
      <p className="panel-note">All values were read at one block, {num(L.block.number, 0)}, so they describe the same moment.</p>
      <h3 className="subhead">Checks <span className="kind calculated">calculated</span></h3>
      <table className="recon"><tbody>{t.checks.map((c: any) => <tr key={c.key}><td>{c.title}<span className="sub">{c.detail}</span></td><td className="r">{checkValue(c)}</td><td className="right"><Check s={c.status} /></td></tr>)}</tbody></table>
      {t.facts.length > 0 && <><h3 className="subhead">What the issuer states</h3>
        <ul className="plain">{t.facts.map((f: any, i: number) => <li key={i}>{f.statement} <ClaimClass c={f.claim_class} /><span className="sub"><a className="ext" href={f.url} target="_blank" rel="noreferrer noopener">{f.label}</a>, read {stamp(f.read_on, false)}</span></li>)}</ul></>}
      <h3 className="subhead">What we do not know</h3>
      <ul className="plain">{t.unknown.map((u: string) => <li key={u}>{u}</li>)}</ul>
    </Drawer>
  );
}

function Claims({ d }: { d: any }) {
  const n: Record<string, number> = {};
  for (const r of [...d.book.relationships, ...d.public.relationships, ...d.book.addresses]) n[r.claim_class] = (n[r.claim_class] || 0) + 1;
  for (const t of d.public.tokens) { n.observed_onchain = (n.observed_onchain || 0) + t.observations.length; for (const f of t.facts) n[f.claim_class] = (n[f.claim_class] || 0) + 1; }
  return (
    <div className="grid">
      <section className="panel c7">
        <PanelHead label="01" title="Six levels of certainty" />
        <table className="t"><thead><tr><th>Level</th><th>What it means</th><th className="r">On this page</th></tr></thead>
          <tbody>{Object.entries(d.claim_classes).map(([k, v]: [string, any]) => <tr key={k}><td><ClaimClass c={k} /></td><td className="ink2">{v.text}</td><td className="r num">{n[k] || 0}</td></tr>)}</tbody></table>
      </section>
      <section className="panel c5">
        <PanelHead label="02" title="Four things we never assume" />
        <dl className="distinct">{d.distinctions.map((x: any) => <Fragment key={x.title}><dt>{x.title}</dt><dd>{x.text}</dd></Fragment>)}</dl>
      </section>
    </div>
  );
}
