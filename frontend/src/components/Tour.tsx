import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { readStore, writeStore } from "../lib/storage";

// A guided demonstration of one connected workflow, on the synthetic showcase obligor.
// It only navigates and explains: every screen it opens is the real application.
const STEPS: { title: string; text: string; route: (g: number) => string }[] = [
  { title: "The whole book, and what a direct view misses", text: "The overview starts with where our exposure comes from. Loans in our own name are only about half of it. The rest reaches us through funds we finance. Below that is what changed since last quarter. The lender and its borrowers are synthetic.", route: () => "/overview" },
  { title: "One company, step by step", text: "Varrow Motion Systems owes us money directly, owes more to funds we finance, and has a supplier that depends on it. Each step adds only what is new. Select a bar to see the records behind it.", route: (g) => `/connected/${g}` },
  { title: "Settle an uncertain name", text: "Sources spell names differently. Clear matches are linked automatically; doubtful ones wait here for a person, with the reasons for and against. Every decision can be undone.", route: () => "/data?tab=resolution" },
  { title: "See who is connected, and how we know", text: "Every line is a named relationship. A solid line rests on a registry or our own system, a dashed one on another party's report, a dotted one on an inference. Select a company for the evidence, or open its own relationships.", route: (g) => `/relationships?node=G${g}` },
  { title: "Put the events in order", text: "Records, calculations and model estimates sit in separate lanes on one time axis. A tail shows how long it took before we could know. Switch to “When we knew” to see the story as it reached us.", route: (g) => `/timeline/${g}` },
  { title: "Read an alert properly", text: "Select an alert. It says what changed, when, why it matters, the evidence, how often this kind of alert was right in the backtest, and what to check.", route: (g) => `/obligor/${g}` },
  { title: "Ask what a bad year would cost", text: "A scenario changes earnings, rates, collateral or fund values, re-scores every company and simulates losses again. The two shapes show today's book and the stressed one on the same scale, and the list shows who the worst years are made of.", route: (g) => `/scenarios?key=severe_global&focus=${g}` },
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
