import { test } from "node:test";
import assert from "node:assert/strict";
import { appliedChecks, checkCategory, stepCounts } from "../src/lib/checkLabels.ts";
import type { Citation, ExtractedField, ItemContext } from "../src/types.ts";

// Argus results/detail, PR 1: the checks list shows only what the pipeline applied.

const cite = (over: Partial<Citation> = {}): Citation => ({ doc_id: "d", doc_type: "10-K", quote: "q", grounded: true, page: 3, match_method: "exact", match_score: 1, ...over });
const value = (over: Partial<ExtractedField> = {}): ExtractedField => ({
  field_id: "f", field_name: "F", value: 8.7, citations: [cite()], confidence: 0.7, grounded: true, conflicting_sources: false,
  extractor_confidence: 0.8, verifier_confidence: 0.9, checks: [], route: "review", route_reasons: [], ...over,
});
const ctx = (v: ExtractedField | null, over: Partial<ItemContext> = {}): ItemContext =>
  ({ value: v, failed_checks: [], route_reasons: v?.route_reasons ?? [], corrections: [], conflict: null, confidence: null, state: "pending", decisions: [], field_names: {}, ...over }) as unknown as ItemContext;
const ids = (c: ItemContext) => appliedChecks(c).map((s) => s.id);

test("a check that came out not_applicable is not shown; a field without a prior value shows no history step", () => {
  const checks = [
    { check_id: "plausibility.range", layer: 3, outcome: "pass", severity: "warn", detail: "" },
    { check_id: "prior.comparative_jump", layer: 4, outcome: "not_applicable", severity: "warn", detail: "" },
  ] as ExtractedField["checks"];
  const steps = appliedChecks(ctx(value({ checks })));
  assert.ok(steps.some((s) => s.id === "plausibility.range" && s.state === "pass"));
  assert.ok(!steps.some((s) => s.category === "HISTORY"));
});

test("steps follow the pipeline: extract, grounding, verifier, checks, routing, then your decision last", () => {
  const checks = [{ check_id: "numeric.row_label", layer: 2, outcome: "fail", severity: "warn", detail: "row label differs" }] as ExtractedField["checks"];
  const c = ctx(value({ checks }), { failed_checks: [{ check_id: "numeric.row_label", severity: "warn", plain: "The table row the number comes from does not name this field.", detail: "x" }] });
  assert.deepEqual(ids(c), ["extract", "grounding", "verifier", "numeric.row_label", "routing", "you"]);
  const steps = appliedChecks(c);
  assert.equal(steps.find((s) => s.id === "numeric.row_label")!.text, "The table row the number comes from does not name this field.");
  assert.equal(steps.find((s) => s.id === "numeric.row_label")!.state, "warn");
  assert.equal(steps.at(-1)!.state, "open");
  assert.deepEqual(stepCounts(steps), { pass: 3, warn: 2, block: 0, total: 6 });
});

test("an ungrounded quote blocks, a disagreeing verifier and an unresolved tie-break warn", () => {
  const v = value({ citations: [cite({ grounded: false })], route_reasons: ["verifier_disagrees", "adjudicator_unresolved", "first_audit_pending"] });
  const steps = appliedChecks(ctx(v));
  assert.equal(steps.find((s) => s.id === "grounding")!.state, "block");
  assert.equal(steps.find((s) => s.id === "verifier")!.state, "warn");
  assert.equal(steps.find((s) => s.id === "adjudicator")!.state, "warn");
  assert.equal(steps.find((s) => s.id === "routing")!.text, "The first values of a new schema version are always reviewed.");
});

test("a check with no words of its own reads from its id; a failed one falls back to its detail", () => {
  const checks = [
    { check_id: "rule.sum_a", layer: 3, outcome: "pass", severity: "warn", detail: "" },
    { check_id: "rule.sum_b", layer: 3, outcome: "fail", severity: "block", detail: "A is not B" },
  ] as ExtractedField["checks"];
  const steps = appliedChecks(ctx(value({ checks })));
  assert.equal(steps.find((s) => s.id === "rule.sum_a")!.text, "Check sum a passed.");
  const b = steps.find((s) => s.id === "rule.sum_b")!;
  assert.deepEqual([b.state, b.text, b.detail], ["block", "A is not B", "A is not B"]);
  assert.deepEqual(stepCounts(steps).block, 1);
});

test("an auto-accepted value says so; corrections and a conflict get their own steps", () => {
  const v = value({ route: "auto_accept", corrections: null });
  const c = ctx(v, { confidence: { final: 0.93, extractor: null, verifier: null, grounded: true, match_methods: [], auto_accept_min: 0.9 } });
  assert.equal(appliedChecks(c).find((s) => s.id === "routing")!.text, "Confidence 0.93 is above the auto-accept level; no review needed.");
  const withExtras = ctx(value(), {
    corrections: [{ rule: "unit_scale", attribute: "unit", original: "m", corrected: "k", reason: "scale" }],
    conflict: { conflicting_sources: true, alternatives: [{ value: 9, raw_value_text: null, source: "s", citations: [cite({ doc_id: "other" })] }] },
  });
  const steps = appliedChecks(withExtras);
  assert.ok(steps.some((s) => s.id === "correction.0" && s.text.startsWith("Auto-corrected (Unit scale)")));
  assert.equal(steps.find((s) => s.id === "conflict")!.citation!.doc_id, "other");
});

test("a value from before checks were stored lists only its failed checks; a decided item closes the list", () => {
  const c = ctx(value({ checks: null }), {
    failed_checks: [{ check_id: "plausibility.sign", severity: "block", plain: "The value is negative but the field cannot be.", detail: "" }],
    state: "final", decisions: [{ item_key: "k", decision: "approve", role: "approver", decided_at: "2026-11-30T10:00:00Z" }],
  });
  const steps = appliedChecks(c);
  assert.deepEqual(steps.map((s) => [s.id, s.state]), [["plausibility.sign", "block"], ["you", "pass"]]);
  assert.equal(steps.at(-1)!.text, "Accepted by approver.");
  assert.deepEqual(appliedChecks(ctx(null), ["YOU"]), []);
});

test("every check id the backend can emit lands in a layer", () => {
  assert.deepEqual(
    ["format.data_type", "action_id", "numeric.in_span", "plausibility.ratio", "round_trip", "rule.x", "prior.rejected", "consistency.entity", "cross_source"].map(checkCategory),
    ["FORMAT", "FORMAT", "EVIDENCE", "RULE", "RULE", "RULE", "HISTORY", "SOURCES", "SOURCES"],
  );
});
