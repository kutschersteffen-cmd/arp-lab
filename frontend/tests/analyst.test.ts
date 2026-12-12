import test from "node:test";
import assert from "node:assert/strict";
import { bandKey, deckHref, isFinal, partialReason, sortedUniverse, splitLines, stepRows, type UniverseMember } from "../src/lib/analyst.ts";

// analyst-agent-lab, slice H: the pure parts of the lab page (AC-17).
const step = (name: string, status = "done") => ({ name, status, seconds: 1.5, model_calls: 2, cost_usd: 0.01 });

test("while running, the first step without a trace is running and the rest wait", () => {
  const rows = stepRows([step("theme_resolve"), step("universe")], true);
  assert.deepEqual(rows.map((r) => r.state), ["done", "done", "running", "waiting", "waiting", "waiting"]);
  assert.equal(rows[0].seconds, 1.5);
  assert.equal(rows[2].seconds, null);
});

test("with no trace yet, the first step runs", () => {
  assert.deepEqual(stepRows([], true).map((r) => r.state), ["running", "waiting", "waiting", "waiting", "waiting", "waiting"]);
});

test("a finished run shows no running step, its untraced steps were not run, and a failed step stays failed", () => {
  const rows = stepRows([step("theme_resolve"), step("universe", "failed")], false);
  assert.deepEqual(rows.map((r) => r.state), ["done", "failed", "not_run", "not_run", "not_run", "not_run"]);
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

test("with places from the rating the table follows them, a member without a place comes last", () => {
  const m = (name: string, role: UniverseMember["role"]): UniverseMember => ({ company_id: name, name, role, reason: "", evidence: [] });
  const universe = [m("a", "pure_play"), m("b", "minor"), m("c", "significant"), m("d", "pure_play")];
  assert.deepEqual(sortedUniverse(universe, { b: 1, c: 2, a: 3 }).map((x) => x.name), ["b", "c", "a", "d"]);
  assert.deepEqual(sortedUniverse(universe, {}).map((x) => x.name), ["a", "d", "c", "b"]);
});

test("step statuses are read the way the run slice writes them (done, skipped, error, time_budget, cost_budget, cold_theme)", () => {
  const states = (status: string) => stepRows([step("theme_resolve", status)], false)[0].state;
  assert.equal(states("done"), "done");
  assert.equal(states("skipped"), "skipped");
  assert.equal(states("error"), "failed");
  for (const s of ["time_budget", "cost_budget", "cold_theme"]) assert.equal(states(s), "stopped");
});

test("the run slice's partial reasons all read as sentences", () => {
  assert.match(partialReason("not_wired"), /not connected/);
  assert.match(partialReason("stale"), /without a sign of life/);
  assert.equal(partialReason("error:rating"), 'The step "Rate the companies" failed.');
  assert.equal(partialReason("error:odd"), 'The step "odd" failed.');
  assert.match(partialReason("cold_theme"), /still a draft/);
});

test("a member off the ledger is filed under its name, a ledger member under its id", () => {
  const base = { role: "pure_play", reason: "-", evidence: [], in_ledger: true, index: "world", isin: null, ticker: null, country: null } as const;
  assert.equal(bandKey({ ...base, company_id: "u1", name: "A" }), "u1");
  assert.equal(bandKey({ ...base, company_id: null, in_ledger: false, name: "Fluence Energy" }), "offledger:Fluence Energy");
});
