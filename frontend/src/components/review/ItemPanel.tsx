import { useEffect, useRef, useState, type FormEvent } from "react";
import { aroundQuote, passageLines, type ReviewRow } from "../../lib/reviewRows";
import { ruleSentence } from "../../lib/ruleSentence";
import type { FieldDefinition, ItemContext } from "../../types";

const ZOOM = { min: 50, max: 200, step: 10, start: 100 };

/** The quoted passage in its page text, marked, with a stepper over the item's passages and a zoom. */
function SourcePane({ ctx }: { ctx: ItemContext }) {
  const lines = passageLines(ctx);
  const [at, setAt] = useState(0);
  const [zoom, setZoom] = useState(ZOOM.start);
  const line = lines[at];
  const [before, after] = line ? aroundQuote(line.evidence) : ["", ""];
  // A page is longer than the pane: scroll the marked quote into view, a third from the top.
  const page = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = page.current;
    const mark = box?.querySelector<HTMLElement>(".rv-mark");
    if (box && mark) box.scrollTop = Math.max(0, mark.offsetTop - box.clientHeight / 3);
  }, [at, zoom]);
  return (
    <section className="rv-source" aria-label="Source">
      <div className="rv-source-bar">
        <span className="rv-source-doc">{line ? (line.evidence.title ?? line.evidence.source_filename ?? line.evidence.doc_id) : "No passage"}</span>
        <button type="button" aria-label="Previous passage" disabled={at <= 0} onClick={() => setAt(at - 1)}>‹</button>
        <span>{line ? `p. ${line.page ?? "—"} · ${at + 1} / ${lines.length}` : "—"}</span>
        <button type="button" aria-label="Next passage" disabled={at >= lines.length - 1} onClick={() => setAt(at + 1)}>›</button>
        <button type="button" aria-label="Zoom out" disabled={zoom <= ZOOM.min} onClick={() => setZoom(zoom - ZOOM.step)}>−</button>
        <span aria-live="polite">{zoom} %</span>
        <button type="button" aria-label="Zoom in" disabled={zoom >= ZOOM.max} onClick={() => setZoom(zoom + ZOOM.step)}>+</button>
      </div>
      <div ref={page} className="rv-page" style={{ fontSize: `${zoom}%` }}>
        {line ? (
          <p>
            {before}
            <mark className="rv-mark">{line.evidence.quote}</mark>
            {after}
          </p>
        ) : (
          <p className="rv-empty">No passage was cited for this value.</p>
        )}
      </div>
      {lines.length > 0 && (
        <div className="rv-passages">
          <h3>Passages</h3>
          <ul>
            {lines.map((l, i) => (
              <li key={`${l.evidence.doc_id}/${l.evidence.char_start}`}>
                <button type="button" aria-current={i === at} onClick={() => setAt(i)}>
                  <span>p. {l.page ?? "—"}{l.chunk && <> · #{l.chunk}</>}</span>
                  <span className="rv-passage-quote">{l.evidence.quote}</span>
                  <span>{l.score === null ? "" : l.score.toFixed(2)}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

/** Override: type the value that is right, confirm it. */
function OverrideForm({ onConfirm, onCancel }: { onConfirm: (value: string) => void; onCancel: () => void }) {
  const [typed, setTyped] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (typed.trim()) onConfirm(typed.trim());
  };
  return (
    <form className="rv-override" onSubmit={submit}>
      <input autoFocus aria-label="Corrected value" value={typed} onChange={(e) => setTyped(e.target.value)} onKeyDown={(e) => e.key === "Escape" && onCancel()} />
      <button type="submit" disabled={!typed.trim()}>Confirm</button>
      <button type="button" className="rv-ghost" onClick={onCancel}>Cancel</button>
    </form>
  );
}

/** The right column: the chosen item's value, its three buttons, the source pane and the passages. */
export function ItemPanel({ row, ctx, loadFailed, openOnly, overriding, ready, error, onDecide, onOpenOverride, onOverride, onCloseOverride }: {
  row: ReviewRow;
  ctx: ItemContext | undefined;
  loadFailed: boolean;
  /** The item's kind needs more than approve, override or reject: it is decided in Needs you. */
  openOnly: boolean;
  overriding: boolean;
  /** The context is loaded and no decision is in flight. */
  ready: boolean;
  error: string | null;
  onDecide: (decision: "approve" | "reject") => void;
  onOpenOverride: () => void;
  onOverride: (value: string) => void;
  onCloseOverride: () => void;
}) {
  return (
    <aside className="rv-side" aria-label="Item">
      <header className="rv-side-head">
        <h2>{row.company} <span>· {row.field}</span></h2>
        <p className="rv-value">{row.value}</p>
      </header>
      {openOnly ? (
        <a className="rv-open" href={`#/review/${row.item.run_type}/${encodeURIComponent(row.item.run_id)}`}>Decide in Needs you →</a>
      ) : (
        <div className="rv-actions">
          <button type="button" disabled={!ready} onClick={() => onDecide("approve")}>Approve</button>
          <button type="button" className="rv-ghost" disabled={!ready} onClick={onOpenOverride}>Override</button>
          <button type="button" className="rv-ghost rv-reject" disabled={!ready} onClick={() => onDecide("reject")}>Reject</button>
        </div>
      )}
      {overriding && <OverrideForm onConfirm={onOverride} onCancel={onCloseOverride} />}
      {error && <p className="rv-error" role="alert">{error}</p>}
      {loadFailed && <p className="rv-error" role="alert">Could not load this item.</p>}
      {ctx ? <SourcePane ctx={ctx} /> : <p className="rv-empty" role="status">Loading…</p>}
    </aside>
  );
}

/** The field definition under the table: what the field means, how it is read, the rules on its value. */
export function FieldCard({ ctx }: { ctx: ItemContext | undefined }) {
  const def = ctx?.field_definition as (Partial<FieldDefinition> & { name?: string }) | null | undefined;
  if (!def) return null;
  // A rule is normally an object; a plain sentence is shown as it is, anything else is left out.
  const rules = (def.rules ?? []).flatMap((r) => (typeof r === "string" ? [r] : r && typeof r === "object" ? [ruleSentence(r, def.field_id ?? "", [def as FieldDefinition])] : []));
  return (
    <section className="rv-field" aria-label="Field definition">
      <h3>{def.name} <span>{def.field_id}{def.unit && ` · ${def.unit}`}</span></h3>
      <dl>
        {def.description && <><dt>Definition</dt><dd>{def.description}</dd></>}
        {def.extraction_instructions && <><dt>Instruction</dt><dd>{def.extraction_instructions}</dd></>}
        {rules.length > 0 && <><dt>Rules</dt><dd>{rules.join(" · ")}</dd></>}
      </dl>
    </section>
  );
}
