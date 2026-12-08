/** Transition Intel workbench, slice 6 (spec transition-intel-workbench, Screens 5–7): API calls, types and pure
 * helpers for the Scorecard Builder, Assessments & Rankings and the Extraction Schemas studio. */
import { typedApi, unwrap } from "../api/typedClient";
import { API_BASE } from "../api/client";
import { PROJECT } from "./transitionWorkbench";

// --- scorecard definition (D22) ----------------------------------------------------------------------------

export type Op = ">=" | ">" | "=" | "<=" | "<";
export type Rule =
  | { type: "yes_no" }
  | { type: "scale"; bands: { op: Op; value: number; score: number }[] }
  | { type: "enum"; map: Record<string, number> }
  | { type: "conditional"; ast: unknown };
export type MissingPolicy = "score_0" | "reweight" | "exclude";
export type Normalisation = "pct_of_max" | "peer_min_max" | "raw_weighted_sum";
export interface IndicatorSpec { id: string; weight: number; missing_policy: MissingPolicy; rule: Rule }
export interface GroupSpec { id: string; weight: number; normalisation: Normalisation; cap?: { when: unknown; cap: number } | null; indicators: IndicatorSpec[] }
export interface Band { letter: string; min: number | null; stewardiq_grade: string }
export type RatingScale = "7_band" | "5_band" | { bands: Band[]; redline_cap_band?: string | null };
interface Gates { redline_cap: boolean; flag_penalty: boolean; divergence_tag: boolean; provisional: boolean }
export interface Definition { groups: GroupSpec[]; rating_scale: RatingScale; gates: Gates }

export interface ScorecardVersion { version: number; status: "draft" | "ratified"; definition: Definition; created_by: string | null; ratified_by: string | null }
export interface Scorecard { scorecard_id: string; name: string; version: number; status: "draft" | "ratified"; versions: ScorecardVersion[] }

export interface CompanyResult {
  groups: Record<string, { score: number | null; indicators: Record<string, { output: number | null }> }>;
  composite: number | null;
  letter_rating: string | null;
  stewardiq_grade: string | null;
  tags: string[];
  provisional: boolean;
}

export interface Indicator { id: string; identifier: string | null; category: string; classification: string; data_type?: string; question?: string; status: string; has_bundled: boolean }

export const RULE_TYPES: [Rule["type"], string][] = [["yes_no", "Yes / No (1 / 0)"], ["scale", "Threshold scale"], ["enum", "Category scale"], ["conditional", "Conditional (IF … THEN … ELSE)"]];
export const NORMALISATIONS: [Normalisation, string][] = [["pct_of_max", "Pct of max possible (0–100)"], ["peer_min_max", "Peer min-max (0–100)"], ["raw_weighted_sum", "Raw weighted sum"]];
export const MISSING: [MissingPolicy, string][] = [["score_0", "Score 0"], ["reweight", "Re-weight group"], ["exclude", "Exclude group"]];

/** D8: the default scales, best band first; `min` is the inclusive lower bound, null catches the rest. */
export const SCALES: Record<"7_band" | "5_band", { bands: Band[]; redline_cap_band: string }> = {
  "7_band": {
    redline_cap_band: "BB",
    bands: [["AAA", 85, "A"], ["AA", 70, "B"], ["A", 55, "B"], ["BBB", 40, "C"], ["BB", 25, "D"], ["B", 10, "E"], ["CCC", null, "F"]]
      .map(([letter, min, g]) => ({ letter: letter as string, min: min as number | null, stewardiq_grade: g as string })),
  },
  "5_band": {
    redline_cap_band: "C",
    bands: [["A+", 80, "A"], ["A", 60, "B"], ["B", 40, "C"], ["C", 20, "D"], ["D", null, "E"]]
      .map(([letter, min, g]) => ({ letter: letter as string, min: min as number | null, stewardiq_grade: g as string })),
  },
};
export const scaleOf = (s: RatingScale) => (typeof s === "string" ? SCALES[s] : { bands: s.bands, redline_cap_band: s.redline_cap_band ?? null });

/** D9: the 422 detail the API gives for these weights, or null when they sum to 100. */
export function weightError(groups: { weight: number }[]): string | null {
  const total = Math.round(groups.reduce((n, g) => n + (Number(g.weight) || 0), 0) * 100) / 100;
  return total === 100 ? null : `group weights sum to ${total}, must be 100`;
}

const CATEGORY_GROUPS: [id: string, category: string][] = [["G1", "target"], ["G2", "governance"], ["G3", "strategy"], ["G4", "tracking"]];
export const GROUP_NAMES: Record<string, string> = { G1: "Targets & Ambition", G2: "Governance & Policy", G3: "Strategy & Decarb Levers", G4: "Delivery & Tracking" };

/** A starting scorecard from the project's indicators: one group per category, boolean indicators scored yes/no,
 * missing answers re-weighted, and the spec's example cap on the levers group (Screen 5). */
export function templateDefinition(items: Indicator[]): Definition {
  const groups = CATEGORY_GROUPS.map(([id, category]) => ({
    id,
    weight: 25,
    normalisation: "pct_of_max" as const,
    cap: id === "G3" ? { when: { op: "gt", args: [{ ref: "abatement_on_l_or_m_tech_pct" }, { const: 50 }] }, cap: 45 } : null,
    indicators: items
      .filter((i) => i.category === category && (i.data_type ?? "boolean") === "boolean")
      .map((i) => ({ id: i.id, weight: 1, missing_policy: "reweight" as const, rule: { type: "yes_no" as const } })),
  })).filter((g) => g.indicators.length > 0);
  const share = groups.length ? Math.floor(10000 / groups.length) / 100 : 0;
  groups.forEach((g, i) => { g.weight = i === groups.length - 1 ? Math.round((100 - share * (groups.length - 1)) * 100) / 100 : share; });
  return { groups, rating_scale: "7_band", gates: { redline_cap: true, flag_penalty: true, divergence_tag: true, provisional: true } };
}

export function defaultRule(type: Rule["type"]): Rule {
  if (type === "scale") return { type, bands: [{ op: ">=", value: 100, score: 5 }, { op: ">=", value: 80, score: 4 }, { op: ">=", value: 60, score: 3 }, { op: ">=", value: 40, score: 2 }, { op: ">=", value: 20, score: 1 }, { op: "<", value: 20, score: 0 }] };
  if (type === "enum") return { type, map: { Completed: 1, "FID Approved": 0.8, Pilot: 0.4, Delayed: 0.1 } };
  if (type === "conditional") return { type, ast: { op: "if", args: [{ op: "gte", args: [{ ref: "coverage_pct" }, { const: 50 }] }, { const: 1 }, { const: 0 }] } };
  return { type: "yes_no" };
}

/** Bands as text, one `op value score` per line, and back; lines that do not parse are left out. */
export const bandsText = (bands: { op: Op; value: number; score: number }[]) => bands.map((b) => `${b.op} ${b.value} → ${b.score}`).join("\n");
export function parseBands(text: string): { op: Op; value: number; score: number }[] {
  const out: { op: Op; value: number; score: number }[] = [];
  for (const line of text.split("\n")) {
    const m = /^\s*(>=|<=|>|<|=)\s*(-?[\d.]+)\s*(?:→|->|:|\s)\s*(-?[\d.]+)\s*$/.exec(line);
    if (m) out.push({ op: m[1] as Op, value: Number(m[2]), score: Number(m[3]) });
  }
  return out;
}
/** An enum map as `value = score` lines, and back; scores may be 0. */
export const mapText = (m: Record<string, number>) => Object.entries(m).map(([k, v]) => `${k} = ${v}`).join("\n");
export function parseMap(text: string): Record<string, number> {
  const out: Record<string, number> = {};
  for (const line of text.split("\n")) {
    const at = line.lastIndexOf("=");
    const key = line.slice(0, at).trim();
    const score = Number(line.slice(at + 1).trim());
    if (at > 0 && key && line.slice(at + 1).trim() !== "" && Number.isFinite(score)) out[key] = score;
  }
  return out;
}

/** How a person reads a rule in the trace. */
export function ruleSummary(rule: Rule): string {
  if (rule.type === "yes_no") return "YES → 1 · NO → 0";
  if (rule.type === "scale") return rule.bands.map((b) => `${b.op} ${b.value} → ${b.score}`).join(" · ");
  if (rule.type === "enum") return Object.entries(rule.map).map(([k, v]) => `${k} = ${v}`).join(" · ");
  return "IF … THEN … ELSE";
}

/** Each group's share of the composite: its weight over the weights of the groups that scored (D6 re-scaling). */
export function contributions(def: Definition, result: CompanyResult): Record<string, number | null> {
  const scored = def.groups.filter((g) => result.groups[g.id]?.score != null);
  const total = scored.reduce((n, g) => n + g.weight, 0);
  return Object.fromEntries(def.groups.map((g) => {
    const s = result.groups[g.id]?.score;
    return [g.id, s == null || total <= 0 ? null : Math.round((g.weight / total) * s * 10) / 10];
  }));
}

/** How many companies hold each letter of the scale, best first. */
export function distribution(letters: string[], results: (string | null)[]): { letter: string; count: number }[] {
  return letters.map((letter) => ({ letter, count: results.filter((r) => r === letter).length }));
}

// --- assessments (D10–D16) ---------------------------------------------------------------------------------

export interface Override { override_id: string; issuer_ref: string; letter_rating: string; rationale: string; evidence_url: string | null; status: "proposed" | "ratified" | "superseded"; proposed_by: string; ratified_by: string | null }
export interface AssessedCompany extends CompanyResult {
  rank: number;
  issuer_ref: string;
  company: string;
  sector: string | null;
  abatement_on_l_or_m_tech_pct: number | null;
  coverage_pct: number | null;
  override_status: "proposed" | "ratified" | "superseded" | null;
  computed_letter_rating: string | null;
  overrides: Override[];
  levers: { name: string | null; verdict: string }[];
}
export interface Assessment { assessment_id: string; scorecard_id: string; scorecard_version: number; created_at: string | null; created_by: string | null; groups: string[]; definition: Definition; companies: AssessedCompany[] }

// --- Extraction Schemas (Screen 7) -------------------------------------------------------------------------

export const DATA_TYPES = ["number", "currency_amount", "percentage", "boolean", "enum", "string", "date"] as const;
export const DOC_TYPES = ["10-K", "DEF-14A", "sustainability_report", "earnings_transcript", "investor_presentation", "product_page", "research_paper", "transition_plan", "other"] as const;
const BUNDLED_PRESETS = ["sch_green_lowcarbon", "sch_eu_taxonomy", "transition_plan_indicators", "sch_transition_capex", "sch_transition_plan_actions", "sch_transition_delivery_kpis"];

export interface StudioField {
  field_id: string;
  name: string;
  description: string;
  data_type: (typeof DATA_TYPES)[number];
  unit?: string | null;
  allowed_values?: string[] | null;
  required: boolean;
  extraction_instructions: string;
  seed_keywords: string[];
  source_doc_types: string[];
  document_routing?: { doc_types?: string[]; sections: string[]; fallback: boolean } | null;
  xbrl_tags: string[];
  applicability_rules?: { sector_codes: string[]; countries: string[]; regimes: string[] } | null;
  check_config?: Record<string, unknown>;
  auto_accept_min: number;
  high_risk: boolean;
  status?: string;
  effective_from?: string | null;
  planned_field_id?: string | null;
  rules?: unknown[];
  derived_rule?: { all_of: string[]; any_of: string[]; min_true: number | null } | null;
  [k: string]: unknown;
}
export interface StudioSchema { schema_id: string; name: string; description: string; version: number; release_flag: boolean; fields: StudioField[]; [k: string]: unknown }

/** The invariants of `DataPointSchema` a person can break in the editor, worded as the API words them, keyed by
 * field_id (`""` for the schema itself). Publishing is disabled while any is listed. */
export function schemaErrors(s: StudioSchema): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  const add = (k: string, m: string) => { (out[k] ??= []).push(m); };
  if (!s.schema_id.trim()) add("", "schema_id is required");
  else if (BUNDLED_PRESETS.includes(s.schema_id)) add("", `preset id ${s.schema_id} is bundled`);
  if (!s.name.trim()) add("", "name is required");
  const byId = new Map<string, StudioField>();
  for (const f of s.fields) {
    if (!f.field_id.trim()) add(f.field_id, "field_id is required");
    else if (byId.has(f.field_id)) add(f.field_id, `${f.field_id}: field_id repeats`);
    byId.set(f.field_id, f);
  }
  for (const f of s.fields) {
    if (!f.name.trim()) add(f.field_id, "name is required");
    if (f.data_type === "enum" && !(f.allowed_values ?? []).length) add(f.field_id, "an enum field needs allowed_values");
    if (f.auto_accept_min < 0 || f.auto_accept_min > 1) add(f.field_id, "auto_accept_min must be between 0 and 1");
    const d = f.derived_rule;
    if (!d) continue;
    if (f.data_type !== "boolean") add(f.field_id, "derived_rule needs a boolean field");
    const inputs = [...new Set([...d.all_of, ...d.any_of])];
    if (!inputs.length) add(f.field_id, "derived_rule: list the boolean field_ids it is derived from");
    if (d.min_true != null && (d.min_true < 1 || d.min_true > inputs.length)) add(f.field_id, `min_true must be between 1 and ${inputs.length}`);
    for (const i of inputs) {
      const src = byId.get(i);
      if (!src || i === f.field_id) add(f.field_id, `derived_rule names unknown or self field_id ${i}`);
      else if (src.data_type !== "boolean") add(f.field_id, `derived_rule input ${i} is not a boolean field`);
      else if (src.derived_rule) add(f.field_id, `derived_rule input ${i} is itself derived`);
    }
  }
  return out;
}

export const blankField = (n: number): StudioField => ({
  field_id: `ti_custom_${n}`, name: "", description: "", data_type: "boolean", unit: null, allowed_values: null, required: false,
  extraction_instructions: "", seed_keywords: [], source_doc_types: [], document_routing: null, xbrl_tags: [], applicability_rules: null,
  check_config: {}, auto_accept_min: 0.9, high_risk: false, status: "draft", effective_from: null, planned_field_id: null, rules: [], derived_rule: null,
});

// --- API ---------------------------------------------------------------------------------------------------

const pid = { project_id: PROJECT };
const as = <T>(r: unknown) => unwrap(r as never) as unknown as T;

export const slice6 = {
  indicators: () => typedApi.GET("/api/transition-projects/{project_id}/indicators", { params: { path: pid } }).then((r) => as<Indicator[]>(r)),
  scorecards: () => typedApi.GET("/api/transition-projects/{project_id}/scorecards", { params: { path: pid } }).then((r) => as<Scorecard[]>(r)),
  createScorecard: (name: string, def: Definition) =>
    typedApi.POST("/api/transition-projects/{project_id}/scorecards", { params: { path: pid }, body: { name, scorecard: def } as never }).then((r) => as<Scorecard>(r)),
  newVersion: (id: string, name: string, def: Definition) =>
    typedApi.POST("/api/transition-projects/{project_id}/scorecards/{scorecard_id}/versions", { params: { path: { ...pid, scorecard_id: id } }, body: { name, scorecard: def } as never })
      .then((r) => as<ScorecardVersion>(r)),
  updateVersion: (id: string, version: number, name: string, def: Definition) =>
    typedApi.PUT("/api/transition-projects/{project_id}/scorecards/{scorecard_id}/versions/{version}", { params: { path: { ...pid, scorecard_id: id, version } }, body: { name, scorecard: def } as never })
      .then((r) => as<ScorecardVersion>(r)),
  ratifyVersion: (id: string, version: number) =>
    typedApi.POST("/api/transition-projects/{project_id}/scorecards/{scorecard_id}/versions/{version}/ratify", { params: { path: { ...pid, scorecard_id: id, version } } })
      .then((r) => as<ScorecardVersion>(r)),
  preview: (def: Definition, values: Record<string, Record<string, unknown>>) =>
    typedApi.POST("/api/transition-projects/{project_id}/scorecards/preview", { params: { path: pid }, body: { scorecard: def, values } as never })
      .then((r) => as<{ companies: Record<string, CompanyResult> }>(r)),

  assessments: () => typedApi.GET("/api/transition-projects/{project_id}/assessments", { params: { path: pid } })
    .then((r) => as<{ assessment_id: string; scorecard_id: string; scorecard_version: number; created_at: string | null }[]>(r)),
  assessment: (id: string) => typedApi.GET("/api/transition-projects/{project_id}/assessments/{assessment_id}", { params: { path: { ...pid, assessment_id: id } } })
    .then((r) => as<Assessment>(r)),
  runAssessment: () => typedApi.POST("/api/transition-projects/{project_id}/assessments", { params: { path: pid }, body: {} as never }).then((r) => as<Assessment>(r)),
  proposeOverride: (id: string, body: { issuer_ref: string; letter_rating: string; rationale: string; evidence_url: string | null }) =>
    typedApi.POST("/api/transition-projects/{project_id}/assessments/{assessment_id}/overrides", { params: { path: { ...pid, assessment_id: id } }, body })
      .then((r) => as<Override>(r)),
  ratifyOverride: (id: string, overrideId: string) =>
    typedApi.POST("/api/transition-projects/{project_id}/assessments/{assessment_id}/overrides/{override_id}/ratify", { params: { path: { ...pid, assessment_id: id, override_id: overrideId } } })
      .then((r) => as<Override>(r)),
  handoffGrades: (id: string) =>
    typedApi.POST("/api/transition-projects/{project_id}/assessments/{assessment_id}/handoff/stewardship-grades", { params: { path: { ...pid, assessment_id: id } }, body: {} as never })
      .then((r) => as<{ handoff_id: string; [k: string]: unknown }>(r)),
  handoffProgramme: (id: string, issuerIds: string[], programmeName: string) =>
    typedApi.POST("/api/transition-projects/{project_id}/assessments/{assessment_id}/handoff/stewardship-programme", { params: { path: { ...pid, assessment_id: id } }, body: { issuer_ids: issuerIds, programme_name: programmeName } })
      .then((r) => as<{ handoff_id: string; programme_id?: string; [k: string]: unknown }>(r)),
  csvUrl: (id: string) => `${API_BASE}/api/transition-projects/${PROJECT}/assessments/${encodeURIComponent(id)}/export.csv`,

  compose: () => typedApi.GET("/api/transition-projects/{project_id}/schemas/compose", { params: { path: pid } }).then((r) => as<StudioSchema>(r)),
  publishPreset: (s: StudioSchema) =>
    typedApi.POST("/api/transition-projects/{project_id}/schemas/publish-preset", { params: { path: pid }, body: s as never })
      .then((r) => as<{ preset_id: string; registry_version: number; schema: StudioSchema }>(r)),
};
