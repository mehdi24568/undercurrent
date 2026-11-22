import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { readStore, writeStore } from "../lib/storage";

// A five-minute guided demonstration of one connected workflow, on the synthetic showcase obligor.
// It only navigates and explains: every screen it opens is the real application.
const STEPS: { title: string; text: string; route: (g: number) => string }[] = [
  { title: "What changed", text: "The daily brief lists what changed since last quarter, as known on the knowledge date: new signals, the obligors and exposure they affect, and the suggested next step. Nothing here is a live feed; it is the latest imported data.", route: () => "/overview" },
  { title: "Start with a company", text: "Varrow Motion Systems is a direct borrower. The dossier shows our loans, the 12-month PD and covenant headroom. Financial figures come from the latest package actually received, labelled with its date.", route: (g) => `/obligor/${g}` },
  { title: "Find the indirect exposure", text: "The exposure trace reproduces the headline number line by line: our direct facilities, plus our back-leverage to funds allocated to their positions in this company. Every line shows its inputs and formula.", route: (g) => `/portfolio?trace=${g}` },
  { title: "See what connects", text: "The relationship registry shows who else is linked: funds holding its debt, registry filings by other secured parties, its receivables SPV. Each link has a source, validity period and verification status.", route: (g) => `/entities?node=G${g}` },
  { title: "Trace the signal to its source", text: "A loan to the company's SPV appears in a fund report but not in the borrower's own debt schedule. The evidence tab links each finding to the fund report and filing records it came from.", route: (g) => `/obligor/${g}?tab=evidence` },
  { title: "Explore what could happen", text: "Stress scenarios re-score PDs, re-test covenants and re-simulate losses with supplier contagion. The sensitivity panel shows how much the tail loss depends on assumptions such as correlation.", route: () => "/scenarios?run=severe_global" },
  { title: "Investigate", text: "Open an investigation from the signals. Findings arrive with their source records; open questions and follow-up tasks are tracked; the report is exportable. Local AI, if connected, can suggest a synthesis, but never saves it.", route: (g) => `/investigations?subject=${g}` },
  { title: "Decide with evidence", text: "Escalate to a decision case and draft the memo. Every figure is checked against the evidence it cites; unsupported or mis-cited figures block submission.", route: () => "/cases" },
  { title: "Review, approve, measure", text: "A different person, the credit officer, must approve (sign in as Jun Okafor). Approved decisions create monitoring items. Value realisation reports what the work measurably did, without claiming losses avoided. Reset the demo any time in Settings.", route: () => "/value" },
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
