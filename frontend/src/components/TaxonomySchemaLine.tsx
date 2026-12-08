import { useEffect, useState } from "react";
import { api } from "../api/client";
import { bumpChangedFields } from "../lib/argusFlow";
import { useMe } from "../lib/reviewer";
import { openNewFlow } from "../pages/ArgusStart";
import type { DataPointSchema, Taxonomy } from "../types";
import { ConfirmSignedIn } from "./ConfirmSignedIn";
import { SchemaFieldsEditor } from "./SchemaFieldsEditor";

/** The workbench for the extraction schema attached to one taxonomy version. */
export function TaxonomySchemaLine({ taxonomy }: { taxonomy: Taxonomy }) {
  const me = useMe();
  const [schema, setSchema] = useState<DataPointSchema | null | undefined>(undefined);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [fieldId, setFieldId] = useState("");
  const [draft, setDraft] = useState<DataPointSchema | null>(null);
  const canEdit = me && me.role !== "viewer";
  const ratified = taxonomy.status === "ratified";

  useEffect(() => {
    if (!ratified) return;
    let active = true;
    api
      .getTaxonomySchema(taxonomy.taxonomy_id, taxonomy.version)
      .then((value) => { if (active) setSchema(value); })
      .catch((err: Error) => {
        if (!active) return;
        if (err.message.startsWith("404")) setSchema(null);
        else setError(err.message);
      });
    return () => { active = false; };
  }, [ratified, taxonomy.taxonomy_id, taxonomy.version]);

  async function act(call: () => Promise<DataPointSchema>, after?: () => void) {
    setConfirming(false);
    setBusy(true);
    setError(null);
    try {
      setSchema(await call());
      after?.();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!ratified) return <p className="muted">Schema: ratify this version first</p>;
  if (schema === undefined) return error ? <p className="error-text" role="alert">{error}</p> : null;
  const fields = (draft ?? schema)?.fields ?? [];
  const field = fields.find((item) => item.field_id === fieldId) ?? fields[0];
  return (
    <div>
      <div className="toolbar">
        {confirming && schema && (
          <ConfirmSignedIn
            title={`Release schema ${schema.schema_id}?`}
            confirmLabel="Release schema"
            onConfirm={() => act(() => api.releaseSchema(schema.schema_id, schema.version ?? 1))}
            onCancel={() => setConfirming(false)}
          >
            <p>Releasing lets Theme Builder runs and extraction jobs use this schema for final results.</p>
          </ConfirmSignedIn>
        )}
        <span>
          Schema:{" "}
          {schema === null
            ? "Not generated"
            : schema.release_flag
              ? `Released by ${schema.released_by} on ${schema.released_at?.slice(0, 10)}`
              : "Not released"}
        </span>
        {schema === null && me && me.role !== "viewer" && (
          <button onClick={() => act(() => api.generateTaxonomySchema(taxonomy.taxonomy_id, taxonomy.version))} disabled={busy}>
            Generate schema
          </button>
        )}
        {schema && (
          <button type="button" className="secondary" aria-expanded={open} onClick={() => setOpen(!open)}>
            Schema Workbench
          </button>
        )}
        {schema && !schema.release_flag && !draft && me?.role === "approver" && (
          <button onClick={() => setConfirming(true)} disabled={busy}>
            Release schema
          </button>
        )}
        {error && <p className="error-text" role="alert">{error}</p>}
      </div>
      {open && schema && (
        <section className="card" aria-label="Schema Workbench">
          <div className="toolbar">
            <strong>{schema.name} · schema v{schema.version} · {schema.release_flag ? "released" : "draft"}</strong>
            {canEdit && !draft && (
              <>
                <button type="button" onClick={() => setDraft(schema)} disabled={busy || !field}>Edit fields</button>
                <button type="button" className="secondary" disabled={busy || !field} onClick={() => act(async () => {
                  await openNewFlow({ schema: { schema_id: schema.schema_id, version: schema.version ?? 1 } });
                  return schema;
                })}>{schema.release_flag ? "Use in Argus" : "Try in Argus"}</button>
              </>
            )}
            {draft && (
              <>
                <button type="button" disabled={busy} onClick={() => act(
                  () => api.registerSchema(bumpChangedFields(schema, draft), schema.version),
                  () => setDraft(null),
                )}>Save new draft version</button>
                <button type="button" className="secondary" onClick={() => setDraft(null)} disabled={busy}>Cancel</button>
              </>
            )}
          </div>
          {field && (
            <>
              <label className="field-label">
                Schema field
                <select value={field.field_id} onChange={(e) => setFieldId(e.target.value)}>
                  {fields.map((f) => <option key={f.field_id} value={f.field_id}>{f.name}</option>)}
                </select>
              </label>
              {draft ? (
                <SchemaFieldsEditor fields={[field]} onChange={([edited]) =>
                  setDraft({ ...draft, fields: fields.map((f) => f.field_id === edited.field_id ? edited : f) })} />
              ) : (
                <>
                  <p>{field.description}</p>
                  <dl>
                    <dt>Type and unit</dt><dd>{field.data_type}{field.unit ? ` · ${field.unit}` : ""}</dd>
                    <dt>Extraction instructions</dt><dd>{field.extraction_instructions || "—"}</dd>
                    <dt>Seed keywords</dt><dd>{field.seed_keywords.join(", ") || "—"}</dd>
                    <dt>Document types</dt><dd>{(field.document_routing?.doc_types ?? field.source_doc_types).join(", ") || "All available types"}</dd>
                    <dt>Section headings</dt><dd>{field.document_routing?.sections?.join(", ") || "All sections"}</dd>
                    {field.document_routing && (
                      <><dt>Source fallback</dt><dd>{field.document_routing.fallback ? "Broaden to available sources" : "Keep the preferred scope"}</dd></>
                    )}
                  </dl>
                </>
              )}
            </>
          )}
        </section>
      )}
    </div>
  );
}
