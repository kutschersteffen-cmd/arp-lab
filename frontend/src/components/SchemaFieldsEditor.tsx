import type { DocType, FieldDefinition } from "../types";
import { DraftInput } from "./DraftInput";
import { listText, parseList } from "../lib/draftInput";

const DOCUMENT_TYPES: { value: DocType; label: string }[] = [
  { value: "10-K", label: "SEC annual report (10-K)" },
  { value: "DEF-14A", label: "SEC proxy (DEF-14A)" },
  { value: "sustainability_report", label: "Sustainability report" },
  { value: "earnings_transcript", label: "Earnings transcript" },
  { value: "investor_presentation", label: "Investor presentation" },
  { value: "product_page", label: "Product page" },
  { value: "research_paper", label: "Research paper" },
  { value: "transition_plan", label: "Transition plan" },
  { value: "other", label: "Other" },
];

function SourceRouting({ field, onChange }: { field: FieldDefinition; onChange: (patch: Partial<FieldDefinition>) => void }) {
  const routing = field.document_routing;
  const types = routing?.doc_types ?? [];
  const setTypes = (doc_types: DocType[]) => onChange({
    document_routing: { ...routing, doc_types, fallback: routing?.fallback ?? true },
  });
  function move(index: number, offset: number) {
    const reordered = [...types];
    [reordered[index], reordered[index + offset]] = [reordered[index + offset], reordered[index]];
    setTypes(reordered);
  }
  return (
    <details>
      <summary>Source routing</summary>
      <label className="checkbox-label">
        <input type="checkbox" checked={!!routing} onChange={(e) => onChange({
          document_routing: e.target.checked ? { doc_types: field.source_doc_types, sections: [], fallback: true } : null,
        })} />
        Set document and section preferences
      </label>
      {routing && (
        <>
          {types.length > 0 && (
            <ol>
              {types.map((type, index) => {
                const label = DOCUMENT_TYPES.find((option) => option.value === type)?.label ?? type;
                return (
                  <li key={type}>
                    {label}{" "}
                    <button type="button" className="secondary" aria-label={`Search ${label} earlier`} disabled={index === 0} onClick={() => move(index, -1)}>↑</button>{" "}
                    <button type="button" className="secondary" aria-label={`Search ${label} later`} disabled={index === types.length - 1} onClick={() => move(index, 1)}>↓</button>{" "}
                    <button type="button" className="secondary" aria-label={`Remove ${label}`} onClick={() => setTypes(types.filter((t) => t !== type))}>Remove</button>
                  </li>
                );
              })}
            </ol>
          )}
          <label className="field-label">
            Add preferred document type
            <select value="" onChange={(e) => setTypes([...types, e.target.value as DocType])}>
              <option value="" disabled>Choose a document type</option>
              {DOCUMENT_TYPES.filter(({ value }) => !types.includes(value)).map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label className="field-label">
            Preferred section headings (comma-separated)
            <DraftInput value={listText(routing.sections ?? [])}
              onText={(text) => onChange({ document_routing: { ...routing, sections: parseList(text) } })} />
          </label>
          <label className="checkbox-label">
            <input type="checkbox" checked={routing.fallback ?? true}
              onChange={(e) => onChange({ document_routing: { ...routing, fallback: e.target.checked } })} />
            Broaden the search if a preferred source or section is unavailable
          </label>
        </>
      )}
    </details>
  );
}

/** `markers`: a read-only rules note per field id (from the Rules list); clicking one calls `onMarkerClick`. */
export function SchemaFieldsEditor({
  fields,
  onChange,
  markers = {},
  onMarkerClick,
}: {
  fields: FieldDefinition[];
  onChange: (fields: FieldDefinition[]) => void;
  markers?: Record<string, string>;
  onMarkerClick?: (fieldId: string) => void;
}) {
  const update = (idx: number, patch: Partial<FieldDefinition>) =>
    onChange(fields.map((f, i) => (i === idx ? { ...f, ...patch } : f)));

  return (
    <>
    {fields.map((f, idx) => (
      <div className="activity-editor" key={f.field_id}>
        <input aria-label={`Field ${idx + 1} name`} value={f.name} onChange={(e) => update(idx, { name: e.target.value })} />
        {markers[f.field_id] && (
          <button type="button" className="secondary rules-marker" onClick={() => onMarkerClick?.(f.field_id)}>
            {markers[f.field_id]}
          </button>
        )}
        <label className="field-label">
          Description
          <textarea rows={2} value={f.description} onChange={(e) => update(idx, { description: e.target.value })} />
        </label>
        <label className="field-label">
          Extraction instructions
          <textarea
            rows={3}
            value={f.extraction_instructions}
            onChange={(e) => update(idx, { extraction_instructions: e.target.value })}
          />
        </label>
        <div className="field-label">Data type / unit</div>
        <div className="inline-fields">
          <span>{f.data_type}</span>
          <input
            aria-label={`Field ${idx + 1} unit`}
            placeholder="unit"
            value={f.unit ?? ""}
            onChange={(e) => update(idx, { unit: e.target.value })}
          />
        </div>
        <label className="field-label">
          Seed keywords (comma-separated)
          <DraftInput
            value={listText(f.seed_keywords)}
            onText={(t) => update(idx, { seed_keywords: parseList(t) })}
          />
        </label>
        <SourceRouting field={f} onChange={(patch) => update(idx, patch)} />
      </div>
    ))}
    </>
  );
}
