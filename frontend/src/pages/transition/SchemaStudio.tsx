import { ScreenHead } from "../../components/ScreenHead";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { DraftInput } from "../../components/DraftInput";
import { flowHref } from "../../lib/argusFlow";
import { listText, parseList } from "../../lib/draftInput";
import { DATA_TYPES, DOC_TYPES, blankField, schemaErrors, slice6, type StudioField, type StudioSchema } from "../../lib/transitionScorecard";
import type { DataPointSchema } from "../../types";

/** Which building block a composed field comes from, by its field_id prefix (arp/presets naming). */
function block(f: StudioField): string {
  if (f.field_id.startsWith("tp_")) return "Walk / Talk indicators";
  if (f.field_id.startsWith("tc_")) return "Pathway capex, R&D & redlines";
  if (f.field_id.startsWith("ta_")) return "Plan actions, levers & policy assumptions";
  if (f.field_id.startsWith("tk_")) return "Delivery KPIs";
  return "Custom fields";
}

/** Screen 7 (`#/transition/schemas`): compose a full `DataPointSchema` from the ratified indicators and pathways,
 * edit every field's Argus specification with live validation, and hand it to Argus. */
export function SchemaStudio() {
  const composed = useQuery({ queryKey: ["transition", "compose"], queryFn: slice6.compose });
  const [schema, setSchema] = useState<StudioSchema | null>(null);
  const [index, setIndex] = useState(0); // by position, so renaming a field_id keeps it open
  const [asPreset, setAsPreset] = useState(true);
  const [filter, setFilter] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<ReactNode>(null);

  useEffect(() => {
    if (composed.data && !schema) {
      setSchema({ ...composed.data, schema_id: "sch_ti_climate_transition", release_flag: false });
    }
  }, [composed.data, schema]);

  const errors = useMemo(() => (schema ? schemaErrors(schema) : {}), [schema]);
  const errorCount = Object.values(errors).reduce((n, e) => n + e.length, 0);
  const blocks = useMemo(() => {
    const out = new Map<string, { f: StudioField; i: number }[]>();
    const needle = filter.trim().toLowerCase();
    (schema?.fields ?? []).forEach((f, i) => {
      if (needle && !`${f.field_id} ${f.name}`.toLowerCase().includes(needle)) return;
      out.set(block(f), [...(out.get(block(f)) ?? []), { f, i }]);
    });
    return [...out.entries()];
  }, [schema, filter]);

  if (composed.isError) return <div className="page ti-page scr-page"><ScreenHead crumbs={[["Extraction Schemas"]]} title="Extraction Schemas" /><p className="error-text" role="alert">{(composed.error as Error).message}</p></div>;
  if (!schema) return <div className="page ti-page scr-page"><ScreenHead crumbs={[["Extraction Schemas"]]} title="Extraction Schemas" /><p className="muted" role="status">Loading…</p></div>;

  const field = schema.fields[index] ?? null;
  const setField = (f: StudioField) => setSchema({ ...schema, fields: schema.fields.map((x, i) => (i === index ? f : x)) });
  const act = async (fn: () => Promise<ReactNode>) => {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      setNote(await fn());
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  /** Saves the schema (as a published preset when the toggle is on) and returns its id and registry version. */
  const save = async (preset: boolean): Promise<{ schema_id: string; version: number }> => {
    if (preset) {
      const r = await slice6.publishPreset(schema);
      return { schema_id: r.preset_id, version: r.registry_version };
    }
    const s = await api.registerSchema(schema as unknown as DataPointSchema);
    return { schema_id: s.schema_id, version: s.version ?? 1 };
  };
  const launch = () => act(async () => {
    const s = await save(asPreset);
    const flow = await api.createArgusFlow();
    await api.patchArgusFlow(flow.flow_id, { schema_choice: { kind: "schema", schema_id: s.schema_id, version: s.version, profile: null } });
    window.location.hash = flowHref(flow.flow_id, 1);
    return null;
  });
  const blocked = busy || errorCount > 0;

  return (
    <div className="page ti-page scr-page">
      <ScreenHead crumbs={[["Extraction Schemas"]]} title="Extraction Schemas" lead="An Argus preset schema composed from the ratified indicators, pathways and levers. Edit any field's full specification; it is validated as you type and handed to Argus as a preset or a new extraction." />

      <section className="card ti-card" aria-label="Schema header">
        <div className="ti-meta">
          <label className="ti-field">schema_id<input className="mono" value={schema.schema_id} onChange={(e) => setSchema({ ...schema, schema_id: e.target.value })} /></label>
          <label className="ti-field ti-grow">Name<input value={schema.name} onChange={(e) => setSchema({ ...schema, name: e.target.value })} /></label>
          <label className="ti-field">Version<input type="number" className="ti-num" value={schema.version} onChange={(e) => setSchema({ ...schema, version: Number(e.target.value) || 1 })} /></label>
          <span className="ti-field">Release<span className="ti-status">{schema.release_flag ? "Released" : "Draft"}</span></span>
        </div>
        <label className="ti-field">Description<textarea rows={2} value={schema.description} onChange={(e) => setSchema({ ...schema, description: e.target.value })} /></label>
        <label className="ti-check"><input type="checkbox" checked={asPreset} onChange={(e) => setAsPreset(e.target.checked)} /> Register as Argus preset (listed in Argus step 3)</label>
        {errors[""]?.map((m) => <p key={m} className="error-text" role="alert">{m}</p>)}
        <div className="ti-actions">
          <button type="button" className="secondary" disabled={blocked} onClick={() => act(async () => { const s = await save(false); return <>Saved {s.schema_id} v{s.version} to the schema registry.</>; })}>Save to Schema Registry</button>
          <button type="button" className="secondary" disabled={blocked} onClick={() => act(async () => { const s = await save(true); return <>Published {s.schema_id} as an Argus preset. <a href="#/argus/new">Open Argus →</a></>; })}>Publish as Argus Preset</button>
          <button type="button" disabled={blocked} onClick={launch}>Save &amp; Launch Argus Extraction Flow</button>
        </div>
        <p className={errorCount ? "error-text ti-sub" : "muted ti-sub"} role="status">
          {schema.fields.length} fields · {errorCount ? `${errorCount} validation error${errorCount === 1 ? "" : "s"}: fix them to publish` : "valid DataPointSchema"}
        </p>
        {error && <p className="error-text" role="alert">{error}</p>}
        {note && <p className="muted" role="status">{note}</p>}
      </section>

      <div className="ti-studio">
        <nav className="card ti-blocks" aria-label="Fields">
          <input type="search" className="ti-search" aria-label="Find a field" placeholder="Find a field" value={filter} onChange={(e) => setFilter(e.target.value)} />
          {blocks.map(([name, fields]) => (
            <div key={name}>
              <h3 className="ti-sub-h">{name} <span className="muted">{fields.length}</span></h3>
              <ul className="ti-field-list">
                {fields.map(({ f, i }) => (
                  <li key={i}>
                    <button type="button" className={`ti-field-pick${i === index ? " on" : ""}`} aria-current={i === index} onClick={() => setIndex(i)}>
                      <span className="mono">{f.field_id}</span>
                      {errors[f.field_id] && <span className="ti-err-dot" title={errors[f.field_id].join("; ")} aria-label="has errors" />}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
          <button type="button" className="link-button" onClick={() => {
            const f = blankField(schema.fields.length + 1);
            setSchema({ ...schema, fields: [...schema.fields, f] });
            setIndex(schema.fields.length);
          }}>+ Add Custom Field</button>
        </nav>
        {field ? (
          <FieldEditor key={`${index}-${schema.fields.length}`} f={field} errors={errors[field.field_id] ?? []} onChange={setField}
            onRemove={() => { setSchema({ ...schema, fields: schema.fields.filter((_, i) => i !== index) }); setIndex(Math.max(0, index - 1)); }} />
        ) : <div className="card ti-empty"><p className="muted">Pick a field to edit.</p></div>}
      </div>
    </div>
  );
}

const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <fieldset className="ti-fs"><legend>{title}</legend>{children}</fieldset>
);

function ListInput({ label, value, onChange }: { label: string; value: string[] | undefined; onChange: (v: string[]) => void }) {
  return <label className="ti-field">{label}<DraftInput value={listText(value ?? [])} onText={(t) => onChange(parseList(t))} /></label>;
}

function NumberInput({ label, value, onChange, step }: { label: string; value: unknown; onChange: (v: number | null) => void; step?: string }) {
  return (
    <label className="ti-field">
      {label}
      <input type="number" step={step} className="ti-num" value={value == null ? "" : String(value)} onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} />
    </label>
  );
}

function FieldEditor({ f, errors, onChange, onRemove }: { f: StudioField; errors: string[]; onChange: (f: StudioField) => void; onRemove: () => void }) {
  const set = (patch: Partial<StudioField>) => onChange({ ...f, ...patch });
  const check = (f.check_config ?? {}) as Record<string, unknown>;
  const setCheck = (k: string, v: unknown) => set({ check_config: { ...check, [k]: v } });
  const routing = f.document_routing ?? { sections: [], fallback: true };
  const appl = f.applicability_rules ?? { sector_codes: [], countries: [], regimes: [] };
  const derivedKind = !f.derived_rule ? "" : f.derived_rule.min_true != null ? "min_true" : f.derived_rule.any_of.length && !f.derived_rule.all_of.length ? "any_of" : "all_of";
  const derivedInputs = f.derived_rule ? [...f.derived_rule.all_of, ...f.derived_rule.any_of] : [];
  const setDerived = (kind: string, inputs: string[], minTrue: number | null) =>
    set({ derived_rule: !kind ? null : { all_of: kind === "any_of" ? [] : inputs, any_of: kind === "any_of" ? inputs : [], min_true: kind === "min_true" ? (minTrue ?? 1) : null } });
  const [rulesText, setRulesText] = useState(() => JSON.stringify(f.rules ?? [], null, 1));
  const [rulesBad, setRulesBad] = useState(false);

  return (
    <section className="card ti-card ti-field-editor" aria-label={`Field ${f.field_id}`}>
      <div className="ti-company-head">
        <h2 className="mono">{f.field_id || "(no field_id)"}</h2>
        <button type="button" className="link-button" onClick={onRemove}>Remove field</button>
      </div>
      {errors.map((m) => <p key={m} className="error-text" role="alert">{m}</p>)}

      <Section title="Core">
        <div className="ti-meta">
          <label className="ti-field">field_id<input className="mono" value={f.field_id} onChange={(e) => set({ field_id: e.target.value })} /></label>
          <label className="ti-field ti-grow">name<input value={f.name} onChange={(e) => set({ name: e.target.value })} /></label>
          <label className="ti-field">
            data_type
            <select value={f.data_type} onChange={(e) => set({ data_type: e.target.value as StudioField["data_type"] })}>
              {DATA_TYPES.map((t) => <option key={t}>{t}</option>)}
            </select>
          </label>
          <label className="ti-field">unit<input className="ti-num" value={f.unit ?? ""} onChange={(e) => set({ unit: e.target.value || null })} /></label>
          <label className="ti-check"><input type="checkbox" checked={f.required} onChange={(e) => set({ required: e.target.checked })} /> required</label>
        </div>
        <label className="ti-field">description<textarea rows={2} value={f.description} onChange={(e) => set({ description: e.target.value })} /></label>
        {f.data_type === "enum" && <ListInput label="allowed_values (comma-separated)" value={f.allowed_values ?? []} onChange={(v) => set({ allowed_values: v })} />}
      </Section>

      <Section title="Retrieval & document routing">
        <label className="ti-field">extraction_instructions<textarea rows={3} value={f.extraction_instructions} onChange={(e) => set({ extraction_instructions: e.target.value })} /></label>
        <ListInput label="seed_keywords" value={f.seed_keywords} onChange={(v) => set({ seed_keywords: v })} />
        <fieldset className="ti-doc-types">
          <legend>source_doc_types</legend>
          {DOC_TYPES.map((d) => (
            <label key={d} className="ti-check">
              <input type="checkbox" checked={f.source_doc_types.includes(d)} onChange={(e) => set({ source_doc_types: e.target.checked ? [...f.source_doc_types, d] : f.source_doc_types.filter((x) => x !== d) })} /> {d}
            </label>
          ))}
        </fieldset>
        <ListInput label="document_routing.sections" value={routing.sections} onChange={(v) => set({ document_routing: { ...routing, sections: v } })} />
        <label className="ti-check"><input type="checkbox" checked={routing.fallback} onChange={(e) => set({ document_routing: { ...routing, fallback: e.target.checked } })} /> document_routing.fallback</label>
        <ListInput label="xbrl_tags" value={f.xbrl_tags} onChange={(v) => set({ xbrl_tags: v })} />
      </Section>

      <Section title="Applicability rules">
        <ListInput label="sector_codes (ISIC Rev.4 prefixes)" value={appl.sector_codes} onChange={(v) => set({ applicability_rules: { ...appl, sector_codes: v } })} />
        <ListInput label="countries (ISO-2)" value={appl.countries} onChange={(v) => set({ applicability_rules: { ...appl, countries: v } })} />
        <ListInput label="regimes (CSRD, SEC, ISSB)" value={appl.regimes} onChange={(v) => set({ applicability_rules: { ...appl, regimes: v } })} />
      </Section>

      <Section title="Validation (check_config)">
        <div className="ti-meta">
          <NumberInput label="min_value" value={check.min_value} onChange={(v) => setCheck("min_value", v)} />
          <NumberInput label="max_value" value={check.max_value} onChange={(v) => setCheck("max_value", v)} />
          <NumberInput label="prior_change_max" step="0.01" value={check.prior_change_max} onChange={(v) => setCheck("prior_change_max", v)} />
          <NumberInput label="cross_source_tolerance" step="0.01" value={check.cross_source_tolerance} onChange={(v) => setCheck("cross_source_tolerance", v ?? 0.01)} />
          <label className="ti-check"><input type="checkbox" checked={!!check.non_negative} onChange={(e) => setCheck("non_negative", e.target.checked)} /> non_negative</label>
        </div>
        <div className="ti-meta">
          <label className="ti-field">part_of<input className="mono" value={(check.part_of as string) ?? ""} onChange={(e) => setCheck("part_of", e.target.value || null)} /></label>
          <ListInput label="sum_of" value={check.sum_of as string[]} onChange={(v) => setCheck("sum_of", v)} />
          <ListInput label="ratio_of (numerator, denominator)" value={check.ratio_of as string[]} onChange={(v) => setCheck("ratio_of", v)} />
        </div>
      </Section>

      <Section title="Governance & logic">
        <div className="ti-meta">
          <NumberInput label="auto_accept_min" step="0.05" value={f.auto_accept_min} onChange={(v) => set({ auto_accept_min: v ?? 0.9 })} />
          <label className="ti-check"><input type="checkbox" checked={f.high_risk} onChange={(e) => set({ high_risk: e.target.checked })} /> high_risk</label>
          <label className="ti-field">status<select value={f.status ?? "draft"} onChange={(e) => set({ status: e.target.value })}><option>draft</option><option>released</option></select></label>
          <label className="ti-field">effective_from<input type="date" value={f.effective_from ?? ""} onChange={(e) => set({ effective_from: e.target.value || null })} /></label>
          <label className="ti-field">planned_field_id<input className="mono" value={f.planned_field_id ?? ""} onChange={(e) => set({ planned_field_id: e.target.value || null })} /></label>
        </div>
        <div className="ti-meta">
          <label className="ti-field">
            derived_rule
            <select value={derivedKind} onChange={(e) => setDerived(e.target.value, derivedInputs, f.derived_rule?.min_true ?? null)}>
              <option value="">none (extracted)</option>
              <option value="all_of">all_of</option>
              <option value="any_of">any_of</option>
              <option value="min_true">min_true</option>
            </select>
          </label>
          {derivedKind && <ListInput label="derived from (boolean field_ids)" value={derivedInputs} onChange={(v) => setDerived(derivedKind, v, f.derived_rule?.min_true ?? null)} />}
          {derivedKind === "min_true" && <NumberInput label="min_true" value={f.derived_rule?.min_true} onChange={(v) => setDerived("min_true", derivedInputs, v)} />}
        </div>
        {errors.filter((m) => m.includes("derived")).map((m) => <p key={m} className="error-text ti-sub">{m}</p>)}
        <label className="ti-field">
          rules (RequiresRule, ThresholdRule, SeriesRule as JSON)
          <textarea className="mono ti-lines" rows={3} value={rulesText} onChange={(e) => {
            setRulesText(e.target.value);
            try { const v = JSON.parse(e.target.value); if (Array.isArray(v)) { set({ rules: v }); setRulesBad(false); } else setRulesBad(true); } catch { setRulesBad(true); }
          }} />
        </label>
        {rulesBad && <p className="error-text ti-sub">Rules must be a JSON list; the last valid list is kept.</p>}
      </Section>
    </section>
  );
}
