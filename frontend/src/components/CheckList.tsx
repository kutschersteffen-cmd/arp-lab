import { stepCounts, type CheckStep } from "../lib/checkLabels";

const MARK = { pass: "✓", warn: "⚠", block: "✕", open: "●" } as const;
const WORD = { pass: "passed", warn: "warning", block: "blocking", open: "open" } as const;

/** The checks applied to one value: state, category and one sentence each. A step with a quote can be clicked to show it in the source panel. */
export function CheckList({ steps, onSelect, selectedId, head = true }: { steps: CheckStep[]; onSelect?: (s: CheckStep) => void; selectedId?: string | null; head?: boolean }) {
  if (steps.length === 0) return null;
  const n = stepCounts(steps);
  return (
    <div className="check-list">
      {head && <p className="check-list-head">
        <span className="check-count-pass">{n.pass} ✓</span> · <span className="check-count-warn">{n.warn} ⚠</span> · {n.block > 0 && <><span className="check-count-block">{n.block} ✕</span> · </>}{n.total} {n.total === 1 ? "check" : "checks"}
      </p>}
      <ol aria-label="Checks applied to this value">
        {steps.map((s) => {
          const body = (
            <>
              <span className={`check-mark${s.state === "open" ? " await-text" : ""}`} aria-hidden="true">{MARK[s.state]}</span>
              <span className="visually-hidden">{WORD[s.state]}: </span>
              <span className="check-category">{s.category}</span>
              <span className={`check-text${s.state === "open" ? " await-text" : ""}`} title={s.detail}>{s.text}</span>
            </>
          );
          return (
            <li key={s.id} className={`check-step check-step-${s.state}`} aria-current={selectedId === s.id ? "true" : undefined}>
              {onSelect && s.citation ? (
                <button type="button" className="check-step-button" onClick={() => onSelect(s)}>{body}</button>
              ) : (
                <div className="check-step-body">{body}</div>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
