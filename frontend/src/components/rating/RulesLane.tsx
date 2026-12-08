import { useState } from "react";
import { completeIndex, hitsOf, newRule, ruleComplete, withField, type Op, type PreviewResult, type RatingField, type RuleBlock } from "../../lib/ratingBoard";
import { Draggable, DropZone, useBoard } from "./dnd";
import type { Edit } from "./shared";

const NUMBER_OPS: Op[] = ["<", "<=", ">", ">="];

function Condition({ rule, field, set, disabled }: { rule: RuleBlock; field: RatingField | undefined; set: (patch: Partial<RuleBlock>) => void; disabled: boolean }) {
  if (!field) return null;
  if (field.data_type === "boolean") {
    return <> is <select aria-label="Rule value" value={String(rule.value)} disabled={disabled} onChange={(e) => set({ value: e.target.value === "true" })}><option value="false">no</option><option value="true">yes</option></select></>;
  }
  if (field.data_type === "enum") {
    return <> is <select aria-label="Rule value" value={String(rule.value)} disabled={disabled} onChange={(e) => set({ value: e.target.value })}>{(field.allowed_values ?? []).map((v) => <option key={v}>{v}</option>)}</select></>;
  }
  return (
    <>
      {" "}<select aria-label="Rule comparison" value={rule.op} disabled={disabled} onChange={(e) => set({ op: e.target.value as Op })}>{NUMBER_OPS.map((o) => <option key={o}>{o}</option>)}</select>
      <input type="number" aria-label="Rule value" placeholder="value" className="rb-rule-value" data-waiting={rule.value === null ? "" : undefined} disabled={disabled}
        value={rule.value === null ? "" : String(rule.value)} onChange={(e) => set({ value: e.target.value === "" ? null : Number(e.target.value) })} />
    </>
  );
}

/** Caps and notches that act on the letter after the score; each block says how many companies it changed. */
export function RulesLane({ edit, fields, result }: { edit: Edit; fields: RatingField[]; result: PreviewResult | null }) {
  const { edit: canEdit } = useBoard();
  const [menu, setMenu] = useState(false);
  const byId = new Map(fields.map((f) => [f.field_id, f]));
  const letters = edit.draft.scale.bands.map((b) => b.letter);
  const patch = (i: number, p: Partial<RuleBlock>) => edit.set((d) => { d.rules[i] = { ...d.rules[i], ...p }; });
  const add = (type: "cap" | "notch") => { edit.set((d) => { d.rules.push(newRule(type)); }); setMenu(false); };
  return (
    <section className="rb-panel" aria-label="Rules on top of the score">
      <h2 className="rb-h2"><span>Rules on top of the score</span><span className="rb-dim">notches first, then caps</span></h2>
      {edit.draft.rules.map((r, i) => {
        const field = byId.get(r.field_id);
        const k = completeIndex(edit.draft.rules, i);
        const hits = k === null ? 0 : hitsOf(result, k);
        const kind = r.type === "cap" ? "Cap" : "Notch";
        return (
          <div key={i} className="rb-rule" role="group" aria-label={`${kind} rule ${i + 1}`} data-incomplete={ruleComplete(r) ? undefined : ""}>
            <Draggable payload={{ kind: "rule", index: i }} label={kind} className="rb-grip" title="Drag to the bin to remove">⋮⋮</Draggable>
            <b>{kind}</b> if
            <DropZone className="rb-slot" data-filled={field ? "" : undefined} accept={(p) => p.kind === "field"} onDrop={(p) => p.kind === "field" && edit.set((d) => { d.rules[i] = withField(d.rules[i], p.field); })}>
              {canEdit ? (
                <select aria-label="Choose field" value={r.field_id} onChange={(e) => { const f = byId.get(e.target.value); if (f) edit.set((d) => { d.rules[i] = withField(d.rules[i], f); }); }}>
                  <option value="">drop a field here, or choose one</option>
                  {fields.map((f) => <option key={f.field_id} value={f.field_id}>{f.name}</option>)}
                </select>
              ) : <span>{field ? field.name : "no field"}</span>}
            </DropZone>
            <Condition rule={r} field={field} set={(p) => patch(i, p)} disabled={!canEdit} />
            {r.type === "cap" ? (
              <> then at most <select aria-label="At most band" value={r.at_most} disabled={!canEdit} onChange={(e) => patch(i, { at_most: e.target.value })}>{letters.map((l) => <option key={l}>{l}</option>)}</select></>
            ) : (
              <> then down <select aria-label="Bands down" value={r.bands} disabled={!canEdit} onChange={(e) => patch(i, { bands: Number(e.target.value) as 1 | 2 | 3 })}>{[1, 2, 3].map((n) => <option key={n}>{n}</option>)}</select> band{r.bands > 1 ? "s" : ""}</>
            )}
            {field && <span className="rb-hits" data-on={hits ? "" : undefined} title="Companies whose letter this rule changed">{hits} {hits === 1 ? "company" : "companies"} hit</span>}
            {canEdit && <button type="button" className="rb-quiet" onClick={() => edit.set((d) => { d.rules.splice(i, 1); })}>Remove</button>}
          </div>
        );
      })}
      <DropZone className="rb-drop-new" accept={(p) => p.kind === "rulekind" || p.kind === "field"}
        onDrop={(p) => { if (p.kind === "field") edit.set((d) => { d.rules.push(withField(newRule("cap"), p.field)); }); else if (p.kind === "rulekind") add(p.type); }}>
        Drop a rule block here, or a field to start a cap rule
      </DropZone>
      {canEdit && (
        <div className="rb-addrule">
          <button type="button" className="rb-quiet" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu(!menu)}>Add rule</button>
          {menu && (
            <div role="menu" className="rb-menu">
              <button type="button" role="menuitem" onClick={() => add("cap")}>Cap</button>
              <button type="button" role="menuitem" onClick={() => add("notch")}>Notch</button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
