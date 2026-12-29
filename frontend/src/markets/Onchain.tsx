// Treasury funds and a dollar coin issued as tokens, read from the public contracts themselves. Reading only: no wallet, no key, no transaction.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Minus, RefreshCw, TriangleAlert } from "lucide-react";
import { api } from "../api";
import { Outside } from "../book/evidence";
import { money, pct, when } from "../book/model";
import { PageHead } from "../book/parts";
import { ErrorBox, Loading } from "../components/ui";

interface Token {
  key: string; symbol: string; name: string; address: string; supply: number | null; reference_price: number | null; implied_value: number | null; prices: { key: string; label: string; address: string; price: number; updated_at: string | null; age_hours: number | null }[];
  redemption_balance: number | null; redemption_cover: number | null; checks: { key: string; title: string; value: number | null; status: "ok" | "attention" | "unknown"; detail: string }[]; facts: { statement: string; label: string; url: string }[]; unknown: string[];
}
export interface OnchainData { tokens: Token[]; block: { number: number; time: string }; collected_at: string; endpoint: string; recorded: boolean; problems: { item: string; error: string }[]; conventions: { key: string; text: string }[]; network: string }
const ICON = { ok: Check, attention: TriangleAlert, unknown: Minus };
const shown = (k: string, v: number | null) => (v === null ? "not known" : k === "price_age" ? `${v < 48 ? `${v.toFixed(1)} hours` : `${(v / 24).toFixed(1)} days`}` : pct(v, 2));

export function Onchain() {
  const q = useQuery({ queryKey: ["onchain"], queryFn: () => api.get<OnchainData>("/api/markets/onchain"), staleTime: 60_000 }), qc = useQueryClient();
  const read = useMutation({ mutationFn: () => api.post<OnchainData>("/api/markets/onchain"), onSuccess: (d) => qc.setQueryData(["onchain"], d) });
  const d = q.data;
  if (!d) return <div className="page"><PageHead title="Funds on a blockchain" />{q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : <Loading lines={8} height={20} />}</div>;
  return (
    <div className="page">
      <PageHead title="Funds on a blockchain" aside={<button type="button" className="btn" disabled={read.isPending} onClick={() => read.mutate()}><RefreshCw size={14} aria-hidden="true" />{read.isPending ? "Reading the contracts…" : "Read now"}</button>}>
        Four Treasury funds and one dollar coin issued as tokens: supply and published prices, taken from the contracts on {d.network} at block {d.block.number.toLocaleString("en-US")} of {when(d.block.time)}. {d.recorded && "This is the reading that ships with the application."}
      </PageHead>
      {read.isError && <div className="mb16"><ErrorBox error={read.error} title="Not read." /></div>}
      <div className="tokens">
        {d.tokens.map((t) => (
          <section key={t.key} className="token" aria-label={t.name}>
            <h2>{t.name}</h2>
            <dl className="tokenfacts">
              <div><dt>Tokens on this network</dt><dd className="num">{t.supply === null ? "not read" : Math.round(t.supply).toLocaleString("en-US")}</dd></div>
              <div><dt>Published price</dt><dd className="num">{t.reference_price === null ? "none read" : `$${t.reference_price.toFixed(4)}`}</dd></div>
              <div><dt>Tokens times price</dt><dd className="num">{t.implied_value === null ? "—" : money(t.implied_value)}</dd></div>
              {t.redemption_balance !== null && <div><dt>Ready to pay out</dt><dd className="num">{money(t.redemption_balance)}</dd></div>}
            </dl>
            <ul className="tokenchecks">{t.checks.map((c) => { const I = ICON[c.status]; return <li key={c.key} className={c.status} title={c.detail}><I size={13} aria-hidden="true" /><span>{c.title}</span><b className="num">{shown(c.key, c.value)}</b></li>; })}</ul>
            <details className="more"><summary>What the issuer says, and what is not known</summary>
              <ul className="srcs">{t.facts.map((f) => <li key={f.statement}><small>{f.statement} <Outside href={f.url}>{f.label}</Outside></small></li>)}{t.unknown.map((u) => <li key={u}><small className="muted">Not known here: {u}</small></li>)}</ul>
              <p className="mono small muted wrap">{t.address}</p>
            </details>
          </section>
        ))}
      </div>
      {d.problems.length > 0 && <p className="aside">Not read: {d.problems.map((p) => `${p.item}: ${p.error}`).join("; ")}</p>}
      <p className="panel-note">{d.conventions.map((c) => c.text).join(" ")} These limits are our own conventions, not a rating. The contracts are read through {d.endpoint}. Nothing here is a recommendation.</p>
    </div>
  );
}
