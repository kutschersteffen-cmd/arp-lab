import test from "node:test";
import assert from "node:assert/strict";
import { STEPS, deckHref, isFinal, partialReason, secondsLabel, sortedUniverse, splitLines, stepRows, verdictCounts, type UniverseMember } from "../src/lib/analyst.ts";

// analyst-agent-lab, slice H: the pure parts of the lab page (AC-17).
const step = (name: string, status = "done") => ({ name, status, seconds: 1.5, model_calls: 2, cost_usd: 0.01 });

test("the six steps keep the backend's order (AC-9)", () => {
  assert.deepEqual(STEPS.map(([n]) => n), ["theme_resolve", "universe", "fill_gaps", "rating", "check", "deck"]);
});

test("while running, the first step without a trace is running and the rest wait", () => {
  const rows = stepRows([step("theme_resolve"), step("universe")], true);
  assert.deepEqual(rows.map((r) => r.state), ["done", "done", "running", "waiting", "waiting", "waiting"]);
  assert.equal(rows[0].seconds, 1.5);
  assert.equal(rows[2].seconds, null);
});

test("with no trace yet, the first step runs", () => {
  assert.deepEqual(stepRows([], true).map((r) => r.state), ["running", "waiting", "waiting", "waiting", "waiting", "waiting"]);
});

test("a finished partial run shows no running step; a failed step stays failed", () => {
  const rows = stepRows([step("theme_resolve"), step("universe", "failed")], false);
  assert.deepEqual(rows.map((r) => r.state), ["done", "failed", "waiting", "waiting", "waiting", "waiting"]);
});

test("a step the trace reports as running is running", () => {
  assert.equal(stepRows([step("theme_resolve", "running")], true)[0].state, "running");
});

test("a run is over once the status is complete, partial or failed", () => {
  for (const s of ["complete", "partial", "failed"]) assert.equal(isFinal(s), true);
  for (const s of ["running", "pending", "", undefined]) assert.equal(isFinal(s), false);
});

test("partial reasons read as sentences, an unknown one as it is", () => {
  assert.equal(partialReason("time_budget"), "The time budget ran out.");
  assert.equal(partialReason("cost_budget"), "The cost budget ran out.");
  assert.match(partialReason("cold_theme"), /not in the catalog/);
  assert.equal(partialReason("odd"), "odd");
  assert.equal(partialReason(null), "");
});

test("seconds read as s under a minute, else min and s", () => {
  assert.equal(secondsLabel(12.34), "12.3 s");
  assert.equal(secondsLabel(125), "2 min 5 s");
});

test("the text box lists one entry per non-empty line", () => {
  assert.deepEqual(splitLines(" Tesla \n\n  CATL\n"), ["Tesla", "CATL"]);
  assert.deepEqual(splitLines(""), []);
});

test("the deck opens as a Present thread", () => {
  assert.equal(deckHref("rep_1"), "#/agent/presentation/rep_1");
});

test("pure plays come first and equal roles keep their order", () => {
  const m = (name: string, role: UniverseMember["role"]): UniverseMember => ({ company_id: name, name, role, reason: "", evidence: [] });
  assert.deepEqual(sortedUniverse([m("a", "minor"), m("b", "pure_play"), m("c", "significant"), m("d", "pure_play")]).map((x) => x.name), ["b", "d", "c", "a"]);
});

test("verdicts are counted by kind", () => {
  const v = (verdict: "supported" | "unsupported" | "no_evidence") => ({ claim_id: "c", verdict, reason: "" });
  assert.deepEqual(verdictCounts([v("supported"), v("supported"), v("no_evidence")]), { supported: 2, unsupported: 0, no_evidence: 1 });
});
