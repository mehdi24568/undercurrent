import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { readStore, writeStore } from "../lib/storage";

// A guided demonstration of one connected workflow, on the synthetic showcase obligor.
// It only navigates and explains: every screen it opens is the real application.
const STEPS: { title: string; text: string; route: (g: number) => string }[] = [
  { title: "What changed", text: "The overview lists what changed since last quarter, as known on the reporting date: new alerts, the companies and exposure they touch, and what to look into. Nothing here is a live feed. The lender and its borrowers are synthetic.", route: () => "/overview" },
  { title: "Who the company is", text: "Varrow Motion Systems is a direct borrower. This page shows its legal entities, ownership, identifiers and every name our sources use for it, with the evidence class of each relationship.", route: (g) => `/entities?node=G${g}` },
  { title: "Settle an uncertain name", text: "Sources spell names differently. Clear matches are linked automatically; doubtful ones wait here for a person, with the reasons for and against. Every decision can be undone.", route: () => "/data?tab=resolution" },
  { title: "Trace the exposure to its records", text: "Each amount is a source record with its currency, date, pathway and adjustments. Loans to funds are shared out over the companies those funds lend to, and the total is never counted twice.", route: (g) => `/exposure?group_id=${g}` },
  { title: "See who it is connected to", text: "A key supplier earns half its revenue from Varrow, so the two count as one risk. The map shows trade, fund, lending and sponsor links, and lets you simulate a default spreading along them.", route: (g) => `/network?node=G${g}` },
  { title: "Read an alert properly", text: "Select an alert. It says what changed, when, why it matters, the evidence, how often this kind of alert was right in the backtest, and what to check.", route: (g) => `/obligor/${g}` },
  { title: "Ask what could happen", text: "A scenario changes earnings, rates, collateral, currencies or fund values, re-scores every company and simulates losses again. Runs are stored with their settings and can be reproduced.", route: () => "/scenarios?run=severe_global" },
  { title: "Look across to tokenised assets", text: "The same exposure model covers tokenised funds and bonds. The public-contracts tab shows real readings from Ethereum, kept apart from the synthetic book.", route: () => "/cross-market" },
  { title: "Investigate", text: "Open an investigation from the alerts. Findings arrive with their records. Rate the risk, write recommendations and send it to a second person for review.", route: (g) => `/investigations?subject=${g}` },
  { title: "Decide with evidence", text: "Draft the memo in a decision case. Every figure is checked against the evidence it cites, and unsupported figures block submission. A different person must approve it.", route: () => "/cases" },
  { title: "Check the record", text: "The audit log chains every action to the one before it, so later changes show. Value measures what the work did, against simpler ways of doing it, without claiming losses avoided.", route: () => "/data?tab=audit" },
];

const EVT = "uc-tour";

export function startTour() {
  writeStore("uc.tour", "0");
  window.dispatchEvent(new Event(EVT));
}

export function Tour({ showcase }: { showcase: number | null }) {
  const nav = useNavigate();
  const [step, setStep] = useState<number | null>(() => { const v = readStore("uc.tour"); return v === null || v === "" ? null : Number(v); });
  useEffect(() => {
    const on = () => { const v = readStore("uc.tour"); setStep(v === null || v === "" ? null : Number(v)); };
    window.addEventListener(EVT, on);
    return () => window.removeEventListener(EVT, on);
  }, []);
  useEffect(() => { if (step !== null && showcase) nav(STEPS[step].route(showcase)); }, [step, showcase, nav]);
  if (step === null || showcase === null) return null;
  const go = (k: number | null) => { writeStore("uc.tour", k === null ? "" : String(k)); setStep(k); };
  const s = STEPS[step];
  return (
    <div className="tour" role="dialog" aria-label="Guided demonstration" aria-live="polite">
      <div className="t-step">Guided demo · step {step + 1} of {STEPS.length}</div>
      <h4>{s.title}</h4>
      <p>{s.text}</p>
      <div className="t-acts">
        <div className="t-dots" aria-hidden="true">{STEPS.map((_, i) => <i key={i} className={i === step ? "on" : ""} />)}</div>
        <div className="row" style={{ gap: 6 }}>
          <button className="btn sm" onClick={() => go(null)}>End</button>
          <button className="btn sm" disabled={step === 0} onClick={() => go(step - 1)}>Back</button>
          {step < STEPS.length - 1 ? <button className="btn sm primary" onClick={() => go(step + 1)}>Next</button>
            : <button className="btn sm primary" onClick={() => go(null)}>Finish</button>}
        </div>
      </div>
    </div>
  );
}
