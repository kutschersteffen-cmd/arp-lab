import type { CSSProperties } from "react";
import { useNumberPref } from "../../lib/usePref";
import { ResizeHandle } from "./ResizeHandle";

/** The width of the strip between a value and its passage; the split is the value's share of the row without it. */
const STRIP_PX = 20;

export interface FlowCard {
  key: string;
  /** The field's id and period, as written in the schema. */
  code: string;
  /** What the schema asks of the field; null when the schema could not be read. */
  question: string | null;
  /** The field's name, and the schema and data type it belongs to (null when the schema could not be read). */
  field: string;
  schemaLine: string | null;
  value: string;
  /** Confidence and what is asked of the person. */
  line: string;
  open: boolean;
  /** The quote the value was read from, and the line under it. */
  passage: string | null;
  passageLabel: string;
  passageLine: string;
  passageBad: boolean;
}

/** One company's values, each a card with the question and the verdict on the left and the passage it was read from on the right.
 * The whole card is framed when its value is selected; the strip between the halves moves the split for every card. */
export function FieldFlow({ company, cards, selectedKey, onSelect, onPassage }: {
  company: string;
  cards: FlowCard[];
  selectedKey: string;
  onSelect: (key: string) => void;
  onPassage: (key: string) => void;
}) {
  const [split, setSplit] = useNumberPref("arp.argus.split", 46, 30, 70);
  const waiting = cards.filter((c) => c.open).length;
  return (
    <div className="field-flow" style={{ "--split-value": `${split}fr`, "--split-passage": `${100 - split}fr` } as CSSProperties}>
      <div className="pair-head">
        <span>Value · {cards.length} · <span className="await-text">{waiting} need you</span></span>
        <span aria-hidden="true" />
        <span>Passage in the source</span>
      </div>
      <ol className="field-flow-cards" aria-label={`Values of ${company}`}>
        {cards.map((c) => (
          <li key={c.key} className={`field-flow-row pair${c.passageBad ? " pair-bad" : ""}`} aria-current={c.key === selectedKey ? "true" : undefined}>
            <button type="button" className="pair-value" aria-label={c.field} onClick={() => onSelect(c.key)}>
              <span className="pair-code">{c.code}</span>
              {c.question && <span className="pair-question">{c.question}</span>}
              <span className="pair-topic">
                <span className="pair-field">{c.field}</span>
                {c.schemaLine && <span className="pair-schema">{c.schemaLine}</span>}
              </span>
              <span className="pair-foot">
                <span className="pair-verdict">{c.value}</span>
                <span className={c.open ? "await-text" : undefined}>
                  {c.open && <span className="argus-mark await-text" aria-hidden="true" />}
                  {c.line}
                </span>
              </span>
            </button>
            <ResizeHandle
              label="Resize value and passage columns"
              className="pair-handle"
              onDrag={(dx, strip) => setSplit((s) => s + (dx / ((strip.parentElement?.clientWidth ?? 0) - STRIP_PX || 1)) * 100)}
              onStep={(dir) => setSplit((s) => s + dir * 2)}
            />
            <div className="pair-passage">
              <div className="pair-passage-head">
                <span>{c.passageLabel}</span>
                <button type="button" className="link-button" disabled={!c.passage} onClick={() => onPassage(c.key)}>Show in source</button>
              </div>
              <blockquote className="pair-quote">{c.passage ?? "No passage"}</blockquote>
              <p className="pair-foot-line"><span className="pair-dot" aria-hidden="true" />{c.passageLine}</p>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
