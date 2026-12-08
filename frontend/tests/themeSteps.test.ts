// Theme Builder result first (spec rd-lab-target-state AC-19 to AC-26): the step states and the chips.
import { test } from "node:test";
import assert from "node:assert/strict";
import { chipCount, chipRows, currentStep, resultCounts, stepStates } from "../src/lib/themeSteps.ts";

const row = (company_id: string, verdict: string, flagged_for_review = false, evidence_status?: string) => ({
  company_id, verdict, flagged_for_review, evidence_status,
});
const many = (n: number, uncertain: number) => Array.from({ length: n }, (_, i) => row(`c${i}`, i < uncertain ? "uncertain" : "include"));
const states = (o: Partial<Parameters<typeof stepStates>[0]>) =>
  stepStates({ taxonomyActivities: 1, runId: "r", manifestStatus: "completed", results: [], ...o });

test("AC-19: a finished run with three uncertain results waits on Review", () => {
  const s = states({ results: many(29, 3) });
  assert.deepEqual(s, ["done", "done", "done", "active", "open"]);
  assert.equal(currentStep(s), 3);
});

test("AC-20: nothing flagged and nothing uncertain finishes Review", () => {
  assert.equal(states({ results: many(5, 0) })[3], "done");
});

test("AC-21: no run and no theme leaves all five open, the first one current", () => {
  const s = states({ taxonomyActivities: 0, runId: null, manifestStatus: null });
  assert.deepEqual(s, ["open", "open", "open", "open", "open"]);
  assert.equal(currentStep(s), 0);
});

test("AC-22: a running run is on Match", () => {
  assert.deepEqual(states({ manifestStatus: "running" }), ["done", "done", "active", "open", "open"]);
});

test("a flagged include row waits for review", () => {
  assert.deepEqual(states({ manifestStatus: "partially_completed", results: [row("a", "include", true)] }).slice(2, 4), ["done", "active"]);
});

test("an opened stored run with no theme reads Spot and Define open", () => {
  const s = states({ taxonomyActivities: 0, results: many(2, 0) });
  assert.deepEqual(s, ["open", "open", "done", "done", "open"]);
  assert.equal(currentStep(s), 0);
});

test("Report is current once everything before it is done", () => {
  assert.equal(currentStep(["done", "done", "done", "done", "open"]), 4);
  assert.equal(currentStep(["done", "done", "done", "done", "done"]), 4);
});

// A include, B include and exclude (two activities), C uncertain, D exclude
const results = [row("A", "include"), row("B", "include"), row("B", "exclude"), row("C", "uncertain"), row("D", "exclude")];
const ids = (chip: "needs" | "exposed" | "excluded" | "no_evidence" | "all") => chipRows(results, chip).map((r) => `${r.company_id}:${r.verdict}`);

test("AC-25: every company counts once, by its strongest verdict", () => {
  assert.deepEqual(resultCounts(results), { screened: 4, exposed: 2, excluded: 1, uncertain: 1, no_evidence: 0 });
});

test("AC-26: a chip shows all rows of the companies it counts", () => {
  assert.deepEqual(ids("exposed"), ["A:include", "B:include", "B:exclude"]);
  assert.deepEqual(ids("excluded"), ["D:exclude"]);
  assert.deepEqual(ids("needs"), ["C:uncertain"]);
  assert.equal(ids("all").length, 5);
});

test("chip numbers are companies for the first three and rows for All", () => {
  assert.deepEqual([chipCount(results, "needs"), chipCount(results, "exposed"), chipCount(results, "excluded"), chipCount(results, "all")], [1, 2, 1, 5]);
});

test("Needs me takes every row of a company with a flagged row", () => {
  const flagged = [row("A", "include", true), row("A", "exclude"), row("B", "include")];
  assert.equal(chipRows(flagged, "needs").length, 2);
  assert.equal(chipCount(flagged, "needs"), 1);
});

// Central evidence pipeline AC-55, AC-56: a company with nothing to read has its own chip and does not need a person.
test("AC-55: no-evidence companies have their own chip and stay out of Needs me", () => {
  const rows = [
    row("A", "uncertain", false, "no_matching_chunks"), row("B", "uncertain", false, "no_documents"),
    row("C", "uncertain", false, "selected"), row("D", "uncertain", true, "no_matching_chunks"),
  ];
  assert.equal(chipCount(rows, "no_evidence"), 2);
  assert.equal(chipCount(rows, "needs"), 2);
  assert.deepEqual(chipRows(rows, "no_evidence").map((r) => r.company_id), ["A", "B"]);
  assert.deepEqual(chipRows(rows, "needs").map((r) => r.company_id), ["C", "D"]);
});

test("AC-56: only no-evidence rows left uncertain finishes Review", () => {
  const rows = [row("A", "uncertain", false, "no_matching_chunks"), row("B", "include")];
  assert.equal(states({ results: rows })[3], "done");
});

test("a not-assessed pair still waits for a person, and a company with a result is no 'no evidence' company", () => {
  assert.equal(chipCount([row("A", "uncertain", false, "not_assessed")], "needs"), 1);
  const mixed = [row("A", "uncertain", false, "no_matching_chunks"), row("A", "include")];
  assert.equal(chipCount(mixed, "no_evidence"), 0);
});

test("the summary counts no-evidence companies apart from uncertain ones", () => {
  const rows = [row("A", "uncertain", false, "no_matching_chunks"), row("B", "uncertain", false, "no_documents"),
    row("C", "uncertain", false, "selected"), row("D", "uncertain", true, "no_matching_chunks"), row("E", "include")];
  assert.deepEqual(resultCounts(rows), { screened: 5, exposed: 1, excluded: 0, uncertain: 2, no_evidence: 2 });
});
