// The Boards builder's model (spec rating-builder-2, slice 3): a format-2 rating definition and the pure edits the
// board makes to it. Weights stay whole numbers and every level keeps summing to 100 as cards move.

type Combine = "weighted" | "weakest" | "staircase";
export type MissingPolicy = "reweight" | "score_0" | "exclude";
export type Op = "=" | "<" | "<=" | ">" | ">=";
export type Better = "higher" | "lower";

export interface Threshold { op: Op; value: number; score: number }
type MetricRule =
  | { type: "yes_no" }
  | { type: "scale"; bands: Threshold[] }
  | { type: "enum"; map: Record<string, number> }
  | { type: "rank"; better: Better };
export interface Metric { field_id: string; weight: number; missing_policy: MissingPolicy; rule: MetricRule }
interface Theme { id: string; name: string; weight: number; combine: Combine; metrics: Metric[] }
interface Pillar { id: string; name: string; weight: number; combine: "weighted" | "weakest"; themes: Theme[] }
type RuleValue = boolean | number | string | null;
/** A rule block; `field_id` "" is a block whose "if" slot is still empty. */
export interface RuleBlock { type: "cap" | "notch"; field_id: string; op: Op; value: RuleValue; at_most: string; bands: 1 | 2 | 3 }
interface ScaleBand { letter: string; min: number | null; stewardiq_grade: string }
export interface Scale { bands: ScaleBand[]; redline_cap_band?: string | null }
export interface Draft { pillars: Pillar[]; rules: RuleBlock[]; scale: Scale; provisional_below: number }

/** One entry of `GET /api/ratings/fields`. */
export interface RatingField {
  field_id: string; name: string; data_type: string; unit: string | null; allowed_values: string[] | null;
  companies_with_value: number; suggested_rule: MetricRule;
}

export const SCALES: Record<string, Scale> = {
  "7_band": {
    redline_cap_band: "BB",
    bands: [["AAA", 85, "A"], ["AA", 70, "B"], ["A", 55, "B"], ["BBB", 40, "C"], ["BB", 25, "D"], ["B", 10, "E"], ["CCC", null, "F"]]
      .map(([letter, min, g]) => ({ letter, min, stewardiq_grade: g }) as ScaleBand),
  },
  "5_band": {
    redline_cap_band: "C",
    bands: [["A+", 80, "A"], ["A", 60, "B"], ["B", 40, "C"], ["C", 20, "D"], ["D", null, "E"]]
      .map(([letter, min, g]) => ({ letter, min, stewardiq_grade: g }) as ScaleBand),
  },
};

const clone = <T,>(x: T): T => structuredClone(x);
const sameScale = (a: Scale, b: Scale) => JSON.stringify(a.bands) === JSON.stringify(b.bands);

// ---- API shape ----

export function newDraft(): Draft {
  return {
    pillars: [{ id: "P1", name: "Pillar 1", weight: 100, combine: "weighted", themes: [{ id: "T1", name: "Theme 1", weight: 100, combine: "weighted", metrics: [] }] }],
    rules: [], scale: clone(SCALES["7_band"]), provisional_below: 50,
  };
}

interface StoredDefinition { pillars: Pillar[]; rules?: Partial<RuleBlock>[]; rating_scale: string | Scale; provisional_below: number }

/** The board's draft from a stored format-2 definition (the API's `definition`). */
export function fromApi(def: StoredDefinition): Draft {
  const scale = typeof def.rating_scale === "string" ? SCALES[def.rating_scale] : def.rating_scale;
  return {
    pillars: clone(def.pillars),
    rules: (def.rules ?? []).map((r) => ({ type: "cap", field_id: "", op: "=", value: null, at_most: "", bands: 1, ...r }) as RuleBlock),
    scale: clone(scale), provisional_below: def.provisional_below,
  };
}

const ruleToApi = (r: RuleBlock) =>
  r.type === "cap" ? { type: "cap", field_id: r.field_id, op: r.op, value: r.value, at_most: r.at_most }
    : { type: "notch", field_id: r.field_id, op: r.op, value: r.value, bands: r.bands };

/** The `definition` the API takes; the named scale when the bands are untouched, else a custom one. */
export function toApi(d: Draft) {
  const named = Object.keys(SCALES).find((k) => sameScale(SCALES[k], d.scale));
  return { pillars: d.pillars, rules: d.rules.map(ruleToApi), rating_scale: named ?? d.scale, provisional_below: d.provisional_below };
}

// ---- reading ----

const metricsOf = (d: Draft): Metric[] => d.pillars.flatMap((p) => p.themes.flatMap((t) => t.metrics));
export const usedFields = (d: Draft): Set<string> => new Set(metricsOf(d).map((m) => m.field_id));
/** The metrics whose threshold list is still empty: the system never invents one. */
export const awaitingThresholds = (d: Draft): Metric[] => metricsOf(d).filter((m) => m.rule.type === "scale" && m.rule.bands.length === 0);
export const ruleComplete = (r: RuleBlock): boolean => r.field_id !== "" && r.value !== null && r.value !== "" && !Number.isNaN(r.value);
export const weightSum = (items: { weight: number }[]): number => items.reduce((a, x) => a + x.weight, 0);
export const sumsOk = (d: Draft): boolean => weightSum(d.pillars) === 100 && d.pillars.every((p) => weightSum(p.themes) === 100);

/** Why the draft cannot be saved yet, or null. */
export function blocker(d: Draft): string | null {
  if (metricsOf(d).length === 0) return "Drag a field onto a theme to add the first metric.";
  if (!sumsOk(d)) return "Weights at one level do not add up to 100.";
  if (awaitingThresholds(d).length) return "A numeric metric still needs a threshold.";
  if (d.rules.some((r) => !ruleComplete(r))) return "A rule still needs its field and value.";
  return null;
}

/** A threshold nobody reaches. A metric that awaits its thresholds is previewed with it, only so the strip can show
 * where the companies' values lie; the live result is not shown until every metric has real thresholds. */
const NOBODY: Threshold = { op: ">=", value: 1e15, score: 0 };

/** What `POST /api/ratings/preview` takes (a draft without a half-built rule), or null with no metric yet. */
export function previewBody(d: Draft) {
  if (metricsOf(d).length === 0) return null;
  const pillars = d.pillars.map((p) => ({ ...p, themes: p.themes.map((t) => ({ ...t, metrics: t.metrics.map((m) =>
    m.rule.type === "scale" && m.rule.bands.length === 0 ? { ...m, rule: { type: "scale", bands: [NOBODY] } as MetricRule } : m) })) }));
  return toApi({ ...d, pillars, rules: d.rules.filter(ruleComplete) });
}

const letterIndex = (scale: Scale, letter: string | null | undefined): number => scale.bands.findIndex((b) => b.letter === letter);

// ---- structure edits ----

export type Target = { theme: [number, number] } | { newTheme: number } | { newPillar: true };
const nextName = (prefix: string, taken: string[]) => {
  let n = taken.length + 1;
  while (taken.includes(`${prefix} ${n}`)) n++;
  return `${prefix} ${n}`;
};
const nextId = (prefix: string, taken: string[]) => {
  let n = taken.length + 1;
  while (taken.includes(`${prefix}${n}`)) n++;
  return `${prefix}${n}`;
};
const biggest = <T extends { weight: number }>(items: T[]): T => items.reduce((a, x) => (x.weight > a.weight ? x : a), items[0]);

/** Takes up to `w` points from the heaviest item (never more than half of it) and returns what it took. */
function take(items: { weight: number }[], w: number): number {
  const big = biggest(items);
  const t = Math.min(w, Math.floor(big.weight / 2));
  big.weight -= t;
  return t;
}

/** A column or theme that lost its last metric disappears; its weight goes to the heaviest sibling. */
function prune(d: Draft): Draft {
  for (const p of d.pillars) {
    for (const t of p.themes.filter((x) => x.metrics.length === 0)) {
      p.themes.splice(p.themes.indexOf(t), 1);
      if (p.themes.length) biggest(p.themes).weight += t.weight;
    }
  }
  for (const p of d.pillars.filter((x) => x.themes.length === 0)) {
    d.pillars.splice(d.pillars.indexOf(p), 1);
    if (d.pillars.length) biggest(d.pillars).weight += p.weight;
  }
  return d;
}

/** Puts a metric into a theme, or into a new theme or pillar (which takes weight from the heaviest sibling). */
function placeMetric(d: Draft, metric: Metric, to: Target): Draft {
  const next = clone(d);
  if ("theme" in to) next.pillars[to.theme[0]].themes[to.theme[1]].metrics.push(metric);
  else if ("newTheme" in to) {
    const p = next.pillars[to.newTheme];
    const weight = p.themes.length ? take(p.themes, 25) : 100;
    p.themes.push({ id: nextId("T", next.pillars.flatMap((x) => x.themes.map((t) => t.id))), name: nextName("Theme", next.pillars.flatMap((x) => x.themes.map((t) => t.name))), weight, combine: "weighted", metrics: [metric] });
  } else {
    const weight = next.pillars.length ? take(next.pillars, 20) : 100;
    next.pillars.push({ id: nextId("P", next.pillars.map((x) => x.id)), name: nextName("Pillar", next.pillars.map((x) => x.name)), weight, combine: "weighted",
      themes: [{ id: nextId("T", next.pillars.flatMap((x) => x.themes.map((t) => t.id))), name: nextName("Theme", next.pillars.flatMap((x) => x.themes.map((t) => t.name))), weight: 100, combine: "weighted", metrics: [metric] }] });
  }
  return next;
}

const newMetric = (f: RatingField): Metric => ({ field_id: f.field_id, weight: 1, missing_policy: "reweight", rule: clone(f.suggested_rule) });

/** A new metric from a palette field; a field that is already a metric is not added twice. */
export function addField(d: Draft, f: RatingField, to: Target): Draft {
  return usedFields(d).has(f.field_id) ? d : placeMetric(d, newMetric(f), to);
}

export type MetricAt = [number, number, number];

/** Where the metric for a field sits on the board. */
export function findMetric(d: Draft, fieldId: string): MetricAt | null {
  for (const [pi, p] of d.pillars.entries()) for (const [ti, t] of p.themes.entries()) {
    const mi = t.metrics.findIndex((m) => m.field_id === fieldId);
    if (mi >= 0) return [pi, ti, mi];
  }
  return null;
}

export function moveMetric(d: Draft, from: MetricAt, to: Target): Draft {
  // the target is named by position, so remember which theme it is before the source is taken out
  const target = "theme" in to ? d.pillars[to.theme[0]].themes[to.theme[1]] : null;
  const pillar = "newTheme" in to ? d.pillars[to.newTheme] : null;
  const next = clone(d);
  const [metric] = next.pillars[from[0]].themes[from[1]].metrics.splice(from[2], 1);
  const placed = target ? { theme: findTheme(next, target.id) } : pillar ? { newTheme: next.pillars.findIndex((p) => p.id === pillar.id) } : to;
  return prune(placeMetric(next, metric, placed as Target));
}

const findTheme = (d: Draft, id: string): [number, number] => {
  const pi = d.pillars.findIndex((p) => p.themes.some((t) => t.id === id));
  return [pi, d.pillars[pi].themes.findIndex((t) => t.id === id)];
};

export function removeMetric(d: Draft, at: MetricAt): Draft {
  const next = clone(d);
  next.pillars[at[0]].themes[at[1]].metrics.splice(at[2], 1);
  return prune(next);
}

/** The theme and pillar names a card can move to, as Move-to menu entries. */
export function moveTargets(d: Draft): { label: string; to: Target }[] {
  return [
    ...d.pillars.flatMap((p, pi) => p.themes.map((t, ti) => ({ label: `${p.name} › ${t.name}`, to: { theme: [pi, ti] } as Target }))),
    ...d.pillars.map((p, pi) => ({ label: `New theme in ${p.name}`, to: { newTheme: pi } as Target })),
    { label: "New pillar", to: { newPillar: true } as Target },
  ];
}

/** The metric at a board position. */
export const metricAt = (d: Draft, [pi, ti, mi]: MetricAt): Metric => d.pillars[pi].themes[ti].metrics[mi];

export function mapMetric(d: Draft, at: MetricAt, fn: (m: Metric) => Metric): Draft {
  const next = clone(d);
  next.pillars[at[0]].themes[at[1]].metrics[at[2]] = fn(metricAt(next, at));
  return next;
}

/** Moves whole-number weight between neighbours `i` and `i + 1` only, so the sum stays what it was. */
export function setSplit(items: { weight: number }[], i: number, weight: number): void {
  const pair = items[i].weight + items[i + 1].weight;
  const w = Math.max(0, Math.min(pair, Math.round(weight)));
  items[i].weight = w;
  items[i + 1].weight = pair - w;
}

// ---- thresholds ----

/** 1 when the companies' values span at most 50, 5 up to 500, else 10. */
export const stepFor = (values: number[]): number => {
  const span = values.length ? Math.max(...values) - Math.min(...values) : 0;
  return span <= 50 ? 1 : span <= 500 ? 5 : 10;
};
export const snapTo = (x: number, step: number) => Math.round(x / step) * step;

export const betterOf = (bands: Threshold[]): Better => (bands[0]?.op.startsWith("<") ? "lower" : "higher");
const sortBands = (bands: Threshold[], better: Better) => bands.sort((a, b) => (better === "higher" ? b.value - a.value : a.value - b.value));
const ladder = (n: number) => Array.from({ length: n }, (_, i) => n - i);

/** Adds a threshold at `value`; points count up from 1 for the weakest to n for the best. */
export function addThreshold(bands: Threshold[], value: number, better: Better = betterOf(bands)): Threshold[] {
  if (bands.some((b) => b.value === value)) return bands;
  const wasLadder = bands.every((b, i) => b.score === ladder(bands.length)[i]);
  const t: Threshold = { op: better === "higher" ? ">=" : "<=", value, score: 1 };
  const next = sortBands([...bands.map((b) => ({ ...b })), t], better);
  if (wasLadder) next.forEach((b, i) => (b.score = next.length - i));
  else t.score = next.length - next.indexOf(t);
  return next;
}

/** Moves threshold `i` to `value`; the list stays in order and keeps each threshold's own points. */
export function moveThreshold(bands: Threshold[], i: number, value: number): Threshold[] {
  const next = bands.map((b) => ({ ...b }));
  next[i].value = value;
  return sortBands(next, betterOf(bands));
}

export function flipBetter(bands: Threshold[], better: Better): Threshold[] {
  const next = bands.map((b) => ({ ...b, op: (better === "higher" ? (b.op === ">" || b.op === "<" ? ">" : ">=") : (b.op === ">" || b.op === "<" ? "<" : "<=")) as Op }));
  return sortBands(next, better);
}

// ---- rules ----

export function newRule(type: "cap" | "notch"): RuleBlock {
  return { type, field_id: "", op: "=", value: null, at_most: type === "cap" ? "BB" : "", bands: 1 };
}

/** A field in a rule's slot: yes/no starts at `= no`, a list at its last allowed value, a number with no value. */
export function withField(r: RuleBlock, f: RatingField): RuleBlock {
  const base = { ...r, field_id: f.field_id };
  if (f.data_type === "boolean") return { ...base, op: "=", value: false };
  if (f.data_type === "enum") return { ...base, op: "=", value: f.allowed_values?.at(-1) ?? null };
  return { ...base, op: r.op === "=" ? "<" : r.op, value: null };
}

// ---- reading a result ----

export interface CompanyResult {
  issuer_ref: string; company: string | null; score: number | null; letter: string | null; calc_letter: string | null; coverage_pct: number;
  provisional: boolean;
  pillars: Record<string, { score: number | null; themes: Record<string, number | null> }>;
  rules_applied: { rule: number; type: string; from: string; to: string }[];
  indicators: Record<string, { value: unknown; points: number | null; max_points: number; missing: boolean }>;
}
export interface PreviewResult { companies: CompanyResult[] }

/** Who changed letter between two results, with the direction on the scale (up = better). */
export function movedBetween(scale: Scale, before: PreviewResult | null, after: PreviewResult | null) {
  if (!before || !after) return null;
  const was = new Map(before.companies.map((c) => [c.issuer_ref, c.letter]));
  return after.companies.flatMap((c) => {
    const from = was.get(c.issuer_ref);
    if (from === undefined || from === c.letter) return [];
    const [a, b] = [letterIndex(scale, from), letterIndex(scale, c.letter)];
    return [{ issuer_ref: c.issuer_ref, company: c.company ?? c.issuer_ref, from: from ?? "–", to: c.letter ?? "–", up: b !== -1 && (a === -1 || b < a) }];
  });
}

/** The rule's number among the complete rules (the only ones the preview gets), or null while it is incomplete. */
export const completeIndex = (rules: RuleBlock[], i: number): number | null => (ruleComplete(rules[i]) ? rules.slice(0, i).filter(ruleComplete).length : null);

/** Companies for which rule number `i` (from 0, among the complete rules) changed the letter. */
export const hitsOf = (result: PreviewResult | null, i: number): number =>
  result ? result.companies.filter((c) => c.rules_applied.some((r) => r.rule === i + 1)).length : 0;

/** A rating as `GET /api/ratings[/{id}]` returns it: its versions carry the stored definition (format 2 has `pillars`). */
export interface RatingVersion { version: number; status: "draft" | "ratified"; definition: Record<string, unknown>; created_by: string | null; ratified_by: string | null }
export interface RatingSummary { id: string; name: string; version: number; status: "draft" | "ratified"; versions: RatingVersion[] }
export const isFormat2 = (v: RatingVersion): boolean => "pillars" in v.definition;

let pendingName = "";
/** The name typed on the list's New rating; the unsaved board starts with it until it is saved. */
export const setPendingRatingName = (name: string): void => { pendingName = name; };
export const pendingRatingName = (): string => pendingName || "Untitled rating";

/** The fill of a letter: red at the bottom of the scale through yellow to green at the top, one step per letter. */
export function letterFill(scale: Scale, letter: string | null | undefined): string | undefined {
  const i = letterIndex(scale, letter);
  if (i < 0) return undefined;
  const best = scale.bands.length > 1 ? 1 - i / (scale.bands.length - 1) : 1;
  return best >= 0.5
    ? `color-mix(in oklab, var(--high-fill) ${Math.round((best - 0.5) * 200)}%, var(--mid-fill))`
    : `color-mix(in oklab, var(--mid-fill) ${Math.round(best * 200)}%, var(--low-fill))`;
}

