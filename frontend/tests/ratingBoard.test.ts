import { test } from "node:test";
import assert from "node:assert/strict";
import {
  SCALES, addField, addThreshold, awaitingThresholds, blocker, findMetric, flipBetter, fromApi, hitsOf, mapMetric, moveMetric, moveTargets, movedBetween,
  moveThreshold, newDraft, newRule, previewBody, removeMetric, ruleComplete, setSplit, snapTo, stepFor, sumsOk, pendingRatingName, setPendingRatingName,
  letterFill, completeIndex, toApi, usedFields, weightSum, withField, type Draft, type PreviewResult, type RatingField, type RuleBlock,
} from "../src/lib/ratingBoard.ts";

// Rating builder 2, slice 3 (docs/superpowers/specs/2026-12-06-rating-builder-2.md): the Boards builder's pure edits.

const field = (id: string, data_type: string, over: Partial<RatingField> = {}): RatingField => ({
  field_id: id, name: id.toUpperCase(), data_type, unit: null, allowed_values: null, companies_with_value: 3,
  suggested_rule: data_type === "boolean" ? { type: "yes_no" } : data_type === "enum" ? { type: "enum", map: { low: 0, high: 0 } } : { type: "scale", bands: [] }, ...over,
});
const PCT = field("f_pct", "percentage"), BOOL = field("f_bool", "boolean"), NUM = field("f_num", "number"), ENUM = field("f_enum", "enum", { allowed_values: ["low", "high"] });
const T11 = { theme: [0, 0] } as const;

function three(): Draft {
  let d = newDraft();
  d = addField(d, PCT, T11);
  d = addField(d, BOOL, T11);
  d = addField(d, NUM, { newPillar: true });
  return d;
}

test("a new draft is one pillar and one theme at weight 100, on the 7-band scale", () => {
  const d = newDraft();
  assert.equal(d.pillars.length, 1);
  assert.equal(d.pillars[0].themes[0].weight, 100);
  assert.equal(d.scale.bands.length, 7);
  assert.equal(blocker(d), "Drag a field onto a theme to add the first metric.");
  assert.equal(previewBody(d), null);
});

test("a field dropped on a theme becomes a metric with the field's suggested rule; twice does nothing", () => {
  const d = addField(newDraft(), PCT, T11);
  assert.deepEqual(d.pillars[0].themes[0].metrics[0], { field_id: "f_pct", weight: 1, missing_policy: "reweight", rule: { type: "scale", bands: [] } });
  assert.equal(addField(d, PCT, T11), d);
  assert.deepEqual([...usedFields(d)], ["f_pct"]);
});

test("a new pillar takes weight from the heaviest one and the sums stay 100", () => {
  const d = three();
  assert.deepEqual(d.pillars.map((p) => p.weight), [80, 20]);
  assert.equal(d.pillars[1].id, "P2");
  assert.ok(sumsOk(d));
  const e = addField(d, ENUM, { newTheme: 0 });
  assert.deepEqual(e.pillars[0].themes.map((t) => t.weight), [75, 25]);
  assert.deepEqual(e.pillars[0].themes.map((t) => t.id), ["T1", "T3"]);
  assert.ok(sumsOk(e));
});

test("moving a card to another theme leaves the old one without it; an emptied theme and pillar disappear with their weight given away", () => {
  const d = three();
  const moved = moveMetric(d, [1, 0, 0], T11);
  assert.deepEqual(moved.pillars.length, 1);
  assert.deepEqual(moved.pillars[0].themes[0].metrics.map((m) => m.field_id), ["f_pct", "f_bool", "f_num"]);
  assert.equal(moved.pillars[0].weight, 100);
  const split = moveMetric(three(), [0, 0, 1], { newTheme: 0 });
  assert.deepEqual(split.pillars[0].themes.map((t) => t.metrics.map((m) => m.field_id)), [["f_pct"], ["f_bool"]]);
  assert.deepEqual(split.pillars[0].themes.map((t) => t.weight), [75, 25]);
  const elsewhere = moveMetric(three(), [0, 0, 0], { newPillar: true });
  assert.deepEqual(elsewhere.pillars.map((p) => p.themes[0].metrics.map((m) => m.field_id)), [["f_bool"], ["f_num"], ["f_pct"]]);
  assert.ok(sumsOk(elsewhere));
});

test("moving by theme position survives the source's removal", () => {
  let d = addField(newDraft(), PCT, T11);
  d = addField(d, BOOL, { newTheme: 0 });
  // T2 is the second theme; moving T1's only card into it removes T1, so T2 is now the first
  const moved = moveMetric(d, [0, 0, 0], { theme: [0, 1] });
  assert.deepEqual(moved.pillars[0].themes.map((t) => t.metrics.map((m) => m.field_id)), [["f_bool", "f_pct"]]);
  assert.equal(moved.pillars[0].themes[0].weight, 100);
});

test("removing the last metric leaves a draft with no pillar; the next field starts one", () => {
  const d = removeMetric(addField(newDraft(), PCT, T11), [0, 0, 0]);
  assert.equal(d.pillars.length, 0);
  assert.ok(sumsOk({ ...d, pillars: [] }) === false);
  const again = addField(d, BOOL, { newPillar: true });
  assert.equal(again.pillars[0].weight, 100);
  assert.equal(again.pillars[0].id, "P1");
});

test("the Move to menu lists every theme, a new theme per pillar and a new pillar", () => {
  const labels = moveTargets(three()).map((t) => t.label);
  assert.deepEqual(labels, ["Pillar 1 › Theme 1", "Pillar 2 › Theme 2", "New theme in Pillar 1", "New theme in Pillar 2", "New pillar"]);
});

test("a divider moves whole-number weight between its two neighbours only", () => {
  const items = [{ weight: 50 }, { weight: 30 }, { weight: 20 }];
  setSplit(items, 0, 60);
  assert.deepEqual(items.map((x) => x.weight), [60, 20, 20]);
  setSplit(items, 1, 99);
  assert.deepEqual(items.map((x) => x.weight), [60, 40, 0]);
  setSplit(items, 0, -5);
  assert.deepEqual(items.map((x) => x.weight), [0, 100, 0]);
  assert.equal(weightSum(items), 100);
});

test("thresholds: points count up from 1 for the weakest, the list stays best first, a duplicate value is ignored", () => {
  let b = addThreshold([], 50);
  assert.deepEqual(b, [{ op: ">=", value: 50, score: 1 }]);
  b = addThreshold(b, 30);
  assert.deepEqual(b.map((x) => [x.value, x.score]), [[50, 2], [30, 1]]);
  b = addThreshold(b, 10);
  assert.deepEqual(b.map((x) => [x.value, x.score]), [[50, 3], [30, 2], [10, 1]]);
  assert.equal(addThreshold(b, 30), b);
  const low = addThreshold(addThreshold([], 10, "lower"), 20, "lower");
  assert.deepEqual(low.map((x) => [x.op, x.value, x.score]), [["<=", 10, 2], ["<=", 20, 1]]);
});

test("a threshold added next to points the analyst set keeps those points", () => {
  const set = [{ op: ">=" as const, value: 50, score: 5 }, { op: ">=" as const, value: 30, score: 2 }];
  const b = addThreshold(set, 10);
  assert.deepEqual(b.map((x) => x.score), [5, 2, 1]);
});

test("moving a threshold and flipping the direction keep the list in order", () => {
  const b = addThreshold(addThreshold([], 50), 30);
  assert.deepEqual(moveThreshold(b, 1, 31).map((x) => x.value), [50, 31]);
  assert.deepEqual(moveThreshold(b, 1, 60).map((x) => x.value), [60, 50]);
  const flipped = flipBetter(b, "lower");
  assert.deepEqual(flipped.map((x) => [x.op, x.value]), [["<=", 30], ["<=", 50]]);
  assert.deepEqual(flipBetter([{ op: ">", value: 5, score: 1 }], "lower")[0].op, "<");
  assert.deepEqual(flipBetter([{ op: "<", value: 5, score: 1 }], "higher")[0].op, ">");
});

test("the step is 1 up to a span of 50, 5 up to 500, else 10; snapping rounds to it", () => {
  assert.equal(stepFor([0, 40]), 1);
  assert.equal(stepFor([0, 50]), 1);
  assert.equal(stepFor([0, 51]), 5);
  assert.equal(stepFor([0, 500]), 5);
  assert.equal(stepFor([0, 501]), 10);
  assert.equal(stepFor([]), 1);
  assert.equal(snapTo(37, 5), 35);
  assert.equal(snapTo(38, 5), 40);
});

test("a numeric metric with no threshold blocks saving and is previewed with a threshold nobody reaches", () => {
  const d = addField(newDraft(), PCT, T11);
  assert.equal(awaitingThresholds(d).length, 1);
  assert.equal(blocker(d), "A numeric metric still needs a threshold.");
  const body = previewBody(d)!;
  assert.equal(body.pillars[0].themes[0].metrics[0].rule.type, "scale");
  assert.deepEqual((body.pillars[0].themes[0].metrics[0].rule as { bands: { score: number }[] }).bands.map((x) => x.score), [0]);
  assert.deepEqual(d.pillars[0].themes[0].metrics[0].rule, { type: "scale", bands: [] }); // the draft itself is untouched
});

test("a saved draft sends the named scale, or a custom one once a boundary moved", () => {
  const d = mapMetric(addField(newDraft(), BOOL, T11), [0, 0, 0], (m) => m);
  assert.equal(toApi(d).rating_scale, "7_band");
  assert.deepEqual(Object.keys(toApi(d)), ["pillars", "rules", "rating_scale", "provisional_below"]);
  const moved = structuredClone(d);
  moved.scale.bands[0].min = 90;
  const custom = toApi(moved).rating_scale as { bands: { min: number | null }[] };
  assert.equal(custom.bands[0].min, 90);
  assert.equal(blocker(d), null);
});

test("a stored definition comes back as the draft it was saved from", () => {
  const d = three();
  d.rules.push({ ...newRule("cap"), ...withField(newRule("cap"), BOOL), value: false });
  const api = toApi(d);
  const back = fromApi(api as never);
  assert.deepEqual(toApi(back), api);
  assert.equal(fromApi({ ...api, rating_scale: "5_band" } as never).scale.bands.length, 5);
  assert.equal(fromApi({ pillars: d.pillars, rating_scale: SCALES["7_band"], provisional_below: 50 } as never).rules.length, 0);
});

test("a rule block: the field sets the operator and value a type implies; a number waits for its value", () => {
  assert.deepEqual([withField(newRule("cap"), BOOL).op, withField(newRule("cap"), BOOL).value], ["=", false]);
  assert.equal(withField(newRule("notch"), ENUM).value, "high");
  assert.equal(withField(newRule("cap"), field("e", "enum")).value, null);
  const n = withField(newRule("cap"), NUM);
  assert.deepEqual([n.op, n.value], ["<", null]);
  assert.equal(ruleComplete(n), false);
  assert.equal(ruleComplete({ ...n, value: 15 }), true);
  assert.equal(ruleComplete(newRule("cap")), false);
  assert.equal(ruleComplete({ ...n, value: NaN }), false);
  assert.equal(ruleComplete({ ...withField(newRule("cap"), BOOL), value: false }), true);
  assert.equal(withField({ ...n, op: "=" }, NUM).op, "<");
  assert.equal(newRule("cap").at_most, "BB");
  assert.equal(newRule("notch").bands, 1);
});

test("a half-built rule blocks saving but is left out of the preview", () => {
  const d = addField(newDraft(), BOOL, T11);
  d.rules.push(newRule("cap"));
  assert.equal(blocker(d), "A rule still needs its field and value.");
  assert.deepEqual(previewBody(d)!.rules, []);
  d.rules[0] = { ...withField(newRule("cap"), BOOL), at_most: "A" };
  assert.deepEqual(previewBody(d)!.rules, [{ type: "cap", field_id: "f_bool", op: "=", value: false, at_most: "A" }]);
  d.rules[0].type = "notch";
  assert.equal(toApi(d).rules[0].type, "notch");
});

test("weights that do not sum to 100 block saving", () => {
  const d = addField(newDraft(), BOOL, T11);
  d.pillars[0].weight = 90;
  assert.equal(blocker(d), "Weights at one level do not add up to 100.");
});

test("findMetric and mapMetric address a metric by its field", () => {
  const d = three();
  assert.deepEqual(findMetric(d, "f_num"), [1, 0, 0]);
  assert.equal(findMetric(d, "nope"), null);
  const e = mapMetric(d, [0, 0, 1], (m) => ({ ...m, weight: 4 }));
  assert.equal(e.pillars[0].themes[0].metrics[1].weight, 4);
  assert.equal(d.pillars[0].themes[0].metrics[1].weight, 1);
});

const result = (rows: [string, string | null][]): PreviewResult => ({
  companies: rows.map(([c, letter]) => ({ issuer_ref: c, company: c, score: 1, letter, calc_letter: letter, coverage_pct: 100, provisional: false, pillars: {}, indicators: {},
    rules_applied: c === "Y" ? [{ rule: 2, type: "cap", from: "AA", to: "BB" }] : [] })),
});

test("who moved between two results, with the direction on the scale", () => {
  const scale = SCALES["7_band"];
  const before = result([["X", "AA"], ["Y", "BB"], ["Z", "CCC"], ["W", null]]);
  const after = result([["X", "A"], ["Y", "A"], ["Z", "CCC"], ["W", "B"], ["N", "AAA"]]);
  assert.deepEqual(movedBetween(scale, before, after), [
    { issuer_ref: "X", company: "X", from: "AA", to: "A", up: false },
    { issuer_ref: "Y", company: "Y", from: "BB", to: "A", up: true },
    { issuer_ref: "W", company: "W", from: "–", to: "B", up: true },
  ]);
  assert.equal(movedBetween(scale, null, after), null);
  assert.equal(movedBetween(scale, before, null), null);
  assert.deepEqual(movedBetween(scale, before, before), []);
  assert.deepEqual(movedBetween(scale, result([["X", "A"]]), result([["X", null]])), [{ issuer_ref: "X", company: "X", from: "A", to: "–", up: false }]);
});

test("a rule's hits are the companies whose letter it changed", () => {
  const r = result([["X", "AA"], ["Y", "BB"]]);
  assert.equal(hitsOf(r, 1), 1);
  assert.equal(hitsOf(r, 0), 0);
  assert.equal(hitsOf(null, 0), 0);
});

test("every letter of the scale has its own colour, from green at the top to red at the bottom", () => {
  const s = SCALES["7_band"];
  const fills = s.bands.map((b) => letterFill(s, b.letter));
  assert.equal(new Set(fills).size, 7);
  assert.match(fills[0]!, /var\(--high-fill\) 100%/);
  assert.match(fills[3]!, /var\(--high-fill\) 0%/);
  assert.match(fills[6]!, /var\(--mid-fill\) 0%/);
  assert.equal(letterFill(s, "x"), undefined);
  assert.equal(letterFill(s, null), undefined);
  assert.match(letterFill({ bands: [{ letter: "Only", min: null, stewardiq_grade: "A" }] }, "Only")!, /100%/);
});

test("a rule's number among the complete rules skips the ones the preview never gets", () => {
  const rule = (field_id: string, value: RuleBlock["value"]): RuleBlock => ({ type: "cap", field_id, op: "=", value, at_most: "BB", bands: 1 });
  const rules = [rule("a", false), rule("", null), rule("b", true)];
  assert.deepEqual([0, 1, 2].map((i) => completeIndex(rules, i)), [0, null, 1]);
});

test("the name typed on New rating stays until the board is saved", () => {
  setPendingRatingName("Climate");
  assert.equal(pendingRatingName(), "Climate");
  assert.equal(pendingRatingName(), "Climate");
  setPendingRatingName("");
  assert.equal(pendingRatingName(), "Untitled rating");
});
