import { useEffect, useState } from "react";
import { modePatch } from "../lib/argusProfiles";
import type { ArgusProfileSettings, StepSettings } from "../types";

type Key = keyof ArgusProfileSettings;
type Patch = Partial<ArgusProfileSettings>;
const MODES = [["cheap", "Cheap"], ["normal", "Normal"], ["max", "Max"]] as const;
const OCR = [["auto", "Only when a page has no text"], ["always", "Always"], ["off", "Never"]] as const;

/** The element ids, as step 3 had them before profiles (`argus-mode`, `argus-evidence`). */
const IDS: Record<Key, string> = {
  mode: "mode", passages_per_field: "evidence", batch_size: "group", send_below_score: "score", model: "model", ocr: "ocr", cost_limit_usd: "cost", run_review: "review",
};

/** A number that is typed freely and taken when it is a whole or decimal value inside the range. */
function NumberField({ id, label, hint, value, min, max, step, disabled, onChange, onBlur }: {
  id: string; label: string; hint: string; value: number; min: number; max: number; step: number; disabled?: boolean;
  onChange: (n: number) => void; onBlur?: () => void;
}) {
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  return (
    <label className="field-label">
      {label}
      <input
        id={id} type="number" min={min} max={max} step={step} value={text} disabled={disabled} aria-describedby={`${id}-hint`}
        onChange={(e) => {
          setText(e.target.value);
          const n = Number(e.target.value);
          if (e.target.value.trim() !== "" && Number.isFinite(n) && n >= min && n <= max) onChange(n);
        }}
        onBlur={() => {
          setText(String(value)); // a value outside the range is dropped
          onBlur?.();
        }}
      />
      <span id={`${id}-hint`} className="muted">{hint}</span>
    </label>
  );
}

/** The settings of one profile as form rows. `onChange` takes each change at once (`now`: a choice, to be saved right away);
 * `onCommit` is a typed field left. */
export function ArgusProfileFields({ value, onChange, onCommit, disabled, prefix, keys, modes = null }: {
  modes?: Record<string, StepSettings> | null; value: ArgusProfileSettings; onChange: (patch: Patch, now?: boolean) => void; onCommit?: () => void; disabled?: boolean; prefix: string; keys?: Key[];
}) {
  const id = (k: Key) => `${prefix}-${IDS[k]}`;
  const rows: Record<Key, React.ReactNode> = {
    mode: (
      <label className="field-label" key="mode">
        Quality
        <select id={id("mode")} value={value.mode} disabled={disabled} onChange={(e) => { onChange(modePatch(e.target.value as ArgusProfileSettings["mode"], modes), true); }}>
          {MODES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <span className="muted">Picks the models and how much is checked, and fills the evidence count, fields per call and review score for it. Cheap is fastest, Max is most thorough.</span>
      </label>
    ),
    model: (
      <label className="field-label" key="model">
        Extractor model
        <input id={id("model")} type="text" value={value.model ?? ""} placeholder="as the quality sets it" disabled={disabled}
          onChange={(e) => onChange({ model: e.target.value.trim() ? e.target.value : null })} onBlur={onCommit} />
        <span className="muted">Leave empty to use the model the quality picks.</span>
      </label>
    ),
    passages_per_field: <NumberField key="p" id={id("passages_per_field")} label="Evidence passages" hint="Passages each field's extractor sees, 1 to 50." value={value.passages_per_field} min={1} max={50} step={1} disabled={disabled}
      onChange={(n) => onChange({ passages_per_field: n })} onBlur={onCommit} />,
    batch_size: <NumberField key="b" id={id("batch_size")} label="Fields per call" hint="Fields extracted in one model call, 0 to 20; 0 or 1 is one call per field." value={value.batch_size} min={0} max={20} step={1} disabled={disabled}
      onChange={(n) => onChange({ batch_size: n })} onBlur={onCommit} />,
    send_below_score: <NumberField key="s" id={id("send_below_score")} label="Send to review below score" hint="A value under this score goes to the review queue, 0 to 1." value={value.send_below_score} min={0} max={1} step={0.05} disabled={disabled}
      onChange={(n) => onChange({ send_below_score: n })} onBlur={onCommit} />,
    ocr: (
      <label className="field-label" key="ocr">
        Read scanned pages (OCR)
        <select id={id("ocr")} value={value.ocr} disabled={disabled} onChange={(e) => { onChange({ ocr: e.target.value as ArgusProfileSettings["ocr"] }, true); }}>
          {OCR.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <span className="muted">Whether a value whose quote is not in the text is read off the page image.</span>
      </label>
    ),
    cost_limit_usd: <NumberField key="c" id={id("cost_limit_usd")} label="Stop a run at (USD)" hint="No new company starts once a run has cost this much; those running finish." value={value.cost_limit_usd} min={0.01} max={100000} step={1} disabled={disabled}
      onChange={(n) => onChange({ cost_limit_usd: n })} onBlur={onCommit} />,
    run_review: (
      <label className="checkbox-label" key="run_review">
        <input id={id("run_review")} type="checkbox" checked={value.run_review} disabled={disabled} onChange={(e) => { onChange({ run_review: e.target.checked }, true); }} />
        Review the run when it ends
      </label>
    ),
  };
  return <>{(keys ?? (Object.keys(rows) as Key[])).map((k) => rows[k])}</>;
}
