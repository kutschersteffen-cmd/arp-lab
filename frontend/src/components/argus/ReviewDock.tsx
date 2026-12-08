import type { ReactNode } from "react";
import { usePref } from "../../lib/usePref";
import { stepCounts, type CheckStep } from "../../lib/checkLabels";
import { CheckList } from "../CheckList";

/** The decision bar at the foot of the flow: the question, the check counts and the decision buttons; opened it also lists every applied check. */
export function ReviewDock({ waiting, kicker, question, steps, why, selectedStep, onSelectStep, children }: {
  /** A person must decide this value: the dock carries the waiting colour. */
  waiting: boolean;
  kicker: string;
  question: string;
  steps: CheckStep[];
  /** The reason this value was routed to a person, in words. */
  why: string | null;
  selectedStep: string | null;
  onSelectStep: (s: CheckStep) => void;
  children?: ReactNode;
}) {
  const [expanded, setExpanded] = usePref("arp.argus.dock", false);
  const n = stepCounts(steps.filter((s) => s.category !== "YOU"));
  return (
    <div className="review-dock-sticky">
    <section className={`review-dock${waiting ? " argus-tile-await" : ""}${expanded ? " review-dock-open" : ""}`} aria-label="Review">
      <div className="review-dock-bar">
        <button type="button" className="review-dock-toggle" aria-expanded={expanded} aria-label={expanded ? "Collapse the checks" : "Show the checks"} onClick={() => setExpanded(!expanded)}>
          {expanded ? "⌄" : "⌃"}
        </button>
        <div className="review-dock-question">
          <span className={`review-dock-kicker${waiting ? " await-text" : ""}`}>{kicker}</span> <strong>{question}</strong>
        </div>
        <span className="review-dock-counts"><span className="check-count-pass">{n.pass} ✓</span> · <span className="check-count-warn">{n.warn} ⚠</span> · {n.block > 0 && <><span className="check-count-block">{n.block} ✕</span> · </>}{n.total} checks</span>
        <div className="review-dock-actions">{children}</div>
      </div>
      {expanded && (
        <div className="review-dock-body">
          {why && <p className="review-dock-why"><strong className="await-text">Why it needs you</strong> {why}</p>}
          <CheckList head={false} steps={steps} onSelect={onSelectStep} selectedId={selectedStep} />
        </div>
      )}
    </section>
    </div>
  );
}
