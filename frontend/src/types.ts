// Payloads of the connected views. Amounts are USD millions, shares are fractions. The interface draws these figures;
// it never derives a financial figure of its own.

/** What stands behind a figure or an event. */
export type EvidenceKind = "observed" | "calculated" | "model" | "assumption" | "inference";

// ------------------------------------------------------------------ connected exposure
export interface Attention { records: number; amount: number; reasons: { type: string; label: string; records: number; amount: number }[] }
export interface TradeLink { supplier: number; supplier_name: string; customer: number; customer_name: string; share: number }
export interface WaterfallComponent {
  key: string; type: string; label: string; amount: number; records: number; attention: Attention; line_ids: string[];
  ledger: { group_id?: number; pathway?: string; status?: string; fund_id?: number };
  fund_entity_id?: number; relation?: string; our_facility?: number; pool_par?: number; par?: number; share?: number;
  group_id?: number; direct?: number; through_funds?: number; links?: TradeLink[]; names?: string[];
}
export interface WaterfallStep {
  key: string; label: string; kind: "start" | "add" | "subtotal" | "total"; amount: number; start: number; end: number; pct_tier1: number; end_pct_tier1: number;
  basis: "calculated" | "inference"; records: number; attention: Attention; components: WaterfallComponent[]; meaning: string; method: string;
  split?: { direct: number; through_funds: number } | null;
}
export interface WaterfallRecord {
  line_id: string; reference: string; product: string; raw_name: string; group_id: number | null; ead: number; pathway: string; pathway_label: string; status: string;
  reasons: string[]; report_date: string | null; fund: string | null; par: number | null; share: number | null;
}
export interface LimitLine { label: string; pct: number; amount: number }
export type LimitStatus = "within" | "large_exposure" | "breach";
export interface Limits { tier1: number; tier1_kind: string; threshold: LimitLine; limit: LimitLine; headroom: number | null; used: number | null; status: LimitStatus | null; note: string; applies_to?: string }
export interface ConnectedGroup {
  lead_group_id: number; name: string; members: { group_id: number; name: string; direct: number; through_funds: number }[]; lead_direct: number; direct: number; through_funds: number;
  total: number; pct_tier1: number; direct_pct_tier1: number; status: LimitStatus; hidden_by_direct_view: boolean; headroom: number;
}
export interface Waterfall {
  scope: "book" | "company"; group_id: number | null; name: string; period: string; knowledge_date: string; steps: WaterfallStep[]; records: WaterfallRecord[]; records_total: number;
  headline: { direct: number; total: number; beyond_direct: number; beyond_direct_share: number | null; multiple: number | null };
  limits: Limits;
  groups?: { shown: ConnectedGroup[]; total: number; connected: number; above_threshold: number; hidden_by_direct_view: number; breaches: number; adds: number; note: string };
  connected?: { name: string; lead_group_id: number; members: number; hidden_by_direct_view: boolean } | null;
  excluded: { line_id: string; reference: string; label: string; amount: number; reason: string; group_id: number | null; name: string | null }[];
  check: { records: number; unique_records: number; counted_twice: number; in_components: number; sum_of_records: number; total: number; difference: number; ok: boolean };
  missing: { item: string; why: string }[]; method: { title: string; text: string }[];
}

// ------------------------------------------------------------------ relationship graph
export interface NodeCard {
  id: string; kind: string; label: string; group_id: number | null; entity_id: number | null;
  exposure: { direct: number; through_funds: number; total: number; pct_tier1: number; note?: string } | null;
  pd: number | null; severity: string | null; default: boolean; sub: string | null; links: number; signals?: number;
}
export interface LinkRecord {
  id: string; type: string; type_label: string; source: { id: string; label: string }; target: { id: string; label: string }; claim_class: string; verification: string;
  confidence: number | null; confidence_basis: string | null; valid_from: string | null; valid_to: string | null; observed_at: string | null; ended: boolean;
  record: { type: string; id: number | string | null; ref?: string | null; source_document_id?: number | null } | null;
  facts: { label: string; value: number | string | null; unit: string }[]; our_amount: number | null;
}
export interface GraphLink {
  id: string; branch: string; family: string; types: string[]; node: NodeCard; our_amount: number | null; amount_label: string | null;
  size: { value: number; label: string; unit: "pct100" | "share" | "usd_m" } | null; claim_class: string; best_class: string; confidence: number | null; records: LinkRecord[]; ended: boolean;
  far_entities: string[]; near_entities: string[];
}
export interface GraphBranch { key: string; family: string; side: "left" | "right"; label: string; meaning: string; count: number; hidden: number; ended: number; our_amount: number | null; offset: number; links: GraphLink[] }
export interface GraphPayload {
  node: NodeCard; branches: GraphBranch[]; legal_entities: number; filters: Record<string, unknown>; families: Record<string, string>;
  claim_classes: Record<string, { label: string; text: string }>; as_of: string; knowledge_date: string;
}
export interface TailShare { scenario: string; key: string; run_id: number; run_at: string; run_by: string; current: boolean; companies: number; /* null when the company is not in the simulation */ contribution: number | null; base_contribution: number | null; share: number | null; rank: number | null; confidence: number }
export interface ConnectedSummary { name: string; lead_group_id: number; total: number; pct_tier1: number; status: LimitStatus; members: { group_id: number; name: string }[]; hidden_by_direct_view: boolean }
export interface NodeDetail {
  node: NodeCard; connected: ConnectedSummary | null; concentration: { share_of_book: number; pct_tier1: number; tier1: number } | null;
  owners: { id: string; label: string; role: string; size: { value: number; label: string; unit: string } | null; claim_class: string }[];
  counterparties: { branch: string; label: string; count: number; our_amount: number | null; top: { id: string; label: string; amount: number | null }[] }[];
  legal_entities: number; signals: { code: string; title: string; severity: string; basis: string; observed_at: string | null; first_seen: string | null }[];
  investigations: { id: number; title: string; status: string }[]; tail: TailShare | null; reconciliation: { unreported: number; filings: number } | null;
}
export interface EntityContext {
  group_id: number; name: string; sector: string; exposure: { direct: number; through_funds: number; total: number; pct_tier1: number }; pd: number | null; severity: string | null; default: boolean;
  signals: number; connected: ConnectedSummary | null; tail: TailShare | null; investigation: { id: number; title: string; status: string } | null; knowledge_date: string;
}

// ------------------------------------------------------------------ deterioration timeline
export type EventKind = "observed" | "calculated" | "model";
export interface TimelineSeries {
  key: string; label: string; kind: EventKind; unit: "usd_m" | "price" | "multiple" | "share"; source: string; worse_when: "lower" | "higher"; role?: string; note?: string;
  limit?: { value: number; label: string }; points: { period: string; period_end: string; value: number | null; known_on: string | null }[];
}
export interface TimelineEvidence { type: string; id: number | string | null; label: string; source_document_id?: number | null; period?: string }
export interface TimelineEvent {
  id: string; kind: EventKind; category: string; title: string; detail: string; happened_on: string; reported_on: string | null; known_on: string; severity: string | null; period: string | null;
  evidence: TimelineEvidence[]; date_note?: string; code?: string; rule?: string; still_on?: boolean; hindsight?: boolean; limit?: string; level?: number; value?: number; based_on?: string;
  based_on_received?: string | null; fund_entity_id?: number;
}
export interface Crossing { level: number; severity: string; period: string; on: string; value: number; at_start: boolean; held: boolean }
export interface Timeline {
  group_id: number; name: string; periods: { period: string; period_end: string; decided_on: string }[]; as_of: string; knowledge_date: string; start: string; series: TimelineSeries[]; events: TimelineEvent[];
  receipts: { period: string; period_end: string; received_on: string | null; quality: string; days: number | null; statement_id: number; source_document_id: number | null }[];
  counts: Record<EventKind, number>; restatements: number; gaps: { item: string; why: string }[];
  detection: {
    available: boolean; note: string; first_elevated?: { period: string; on: string; value: number; level: number; based_on: string | null; received: string | null } | null; crossings?: Crossing[];
    starts?: { period: string; on: string; value: number } | null; latest?: { period: string; value: number; on: string } | null; peak?: { period: string; value: number } | null; trained_to?: string; valid_from?: string;
    first_evidence?: { id: string; title: string; kind: EventKind; on: string; happened_on: string } | null; evidence_at_detection?: { id: string; title: string }[]; outcome?: { title: string; on: string } | null;
  };
  prediction: { value: number; made_on: string; horizon_ends: string; model_version: string; note: string } | null; kinds: Record<EventKind, string>;
}

// ------------------------------------------------------------------ stress testing
export interface LossDistribution {
  edges: number[]; bin_width: number; baseline: number[]; stressed: number[]; stressed_without_contagion: number[];
  beyond: { baseline: number; stressed: number; stressed_without_contagion: number }; years: number; unit: string;
}
export interface TailContributor {
  group_id: number; name: string; sector: string; base_ead: number; ead: number; base_pd: number; pd: number; base_contribution: number; contribution: number; base_share: number; share: number;
  direct: number; through_funds: number; default_rate_in_tail: number; mean_loss: number; rank: number;
}
export interface Drivers {
  run_id: number; baseline: Record<"el" | "var_99" | "es_99", number>; stressed: Record<"el" | "var_99" | "es_99", number>;
  shocks: { key: string; label: string; params: Record<string, unknown>; el: number; var_99: number; es_99: number }[]; combined: Record<"el" | "var_99" | "es_99", number>; n_sims: number; method: string;
}
