import { useState } from "react";
import { addField, moveTargets, usedFields, type RatingField, type Target } from "../../lib/ratingBoard";
import { Draggable, useBoard } from "./dnd";
import type { Edit } from "./shared";

const GROUPS: [string, string[]][] = [
  ["Yes / no", ["boolean"]],
  ["Percentages", ["percentage"]],
  ["Numbers and amounts", ["number", "currency_amount"]],
  ["Lists", ["enum"]],
];

/** Palette: the Argus fields a rating can use, searchable; plus the two rule blocks. Drag one onto the board or use its menu. */
export function Palette({ fields, edit, covered, onAdded }: { fields: RatingField[]; edit: Edit; covered: number | null; onAdded: (fieldId: string) => void }) {
  const [q, setQ] = useState("");
  const { edit: canEdit } = useBoard();
  const used = usedFields(edit.draft);
  const targets = moveTargets(edit.draft);
  const needle = q.trim().toLowerCase();
  const shown = fields.filter((f) => !needle || f.name.toLowerCase().includes(needle) || f.field_id.toLowerCase().includes(needle));
  const place = (f: RatingField, to: Target) => { edit.replace((d) => addField(d, f, to)); onAdded(f.field_id); };
  return (
    <aside className="rb-panel rb-palette" aria-label="Building blocks">
      <h2 className="rb-h2"><span>Building blocks</span></h2>
      <input type="search" aria-label="Search fields" placeholder="Search by name or field id" value={q} onChange={(e) => setQ(e.target.value)} />
      {GROUPS.map(([title, types]) => {
        const rows = shown.filter((f) => types.includes(f.data_type));
        return rows.length === 0 ? null : (
          <div key={title} role="group" aria-label={title}>
            <h3 className="rb-h3">{title}</h3>
            {rows.map((f) => (
              <Draggable key={f.field_id} payload={{ kind: "field", field: f }} label={f.name} className="rb-chip" data-used={used.has(f.field_id) ? "" : undefined} data-field={f.field_id}>
                <span className="rb-chip-name" title={f.field_id}>{f.name}</span>
                <small className="rb-dim" title="Companies with a value">{f.companies_with_value}{covered ? `/${covered}` : ""}</small>
                {canEdit && !used.has(f.field_id) && <MoveTo label={`Add ${f.name} to…`} text="Add to…" targets={targets} onPick={(to) => place(f, to)} />}
              </Draggable>
            ))}
          </div>
        );
      })}
      {shown.length === 0 && <p className="rb-dim">No field matches “{q}”.</p>}
      <h3 className="rb-h3">Rules</h3>
      <Draggable payload={{ kind: "rulekind", type: "cap" }} label="Cap" className="rb-chip rb-chip-rule">Cap · at most a band</Draggable>
      <Draggable payload={{ kind: "rulekind", type: "notch" }} label="Notch" className="rb-chip rb-chip-rule">Notch · down n bands</Draggable>
      <p className="rb-dim rb-note">Fields with sourced Argus values; the number is how many companies have one.</p>
    </aside>
  );
}

/** The keyboard path for a card or chip: the themes, a new theme in each pillar, a new pillar, and for a card Remove. */
export function MoveTo({ label, text = "Move to…", targets, onPick, onRemove }: { label: string; text?: string; targets: { label: string; to: Target }[]; onPick: (to: Target) => void; onRemove?: () => void }) {
  return (
    <select
      className="rb-moveto"
      aria-label={label}
      value=""
      onClick={(e) => e.stopPropagation()}
      onChange={(e) => {
        const v = e.target.value;
        if (v === "remove") onRemove?.();
        else if (v) onPick(targets[Number(v)].to);
      }}
    >
      <option value="">{text}</option>
      {targets.map((t, i) => <option key={i} value={i}>{t.label}</option>)}
      {onRemove && <option value="remove">Remove</option>}
    </select>
  );
}
