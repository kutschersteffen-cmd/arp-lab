import { test } from "node:test";
import assert from "node:assert/strict";
import { cardLine, dataTypeLabel, decisionOptions, detailHref, fieldOf, neighbourKey, passageLine, questionFor, railCompanies } from "../src/lib/argusDetail.ts";
import type { ExtractedField, ExtractionRecord } from "../src/types.ts";

// Argus results/detail, PR 2: the pure parts of the detail page.

const row = (key: string, companyId: string, open: boolean, runId = "r1") => ({ key, companyId, company: companyId.toUpperCase(), runId, item: open ? {} : null });

test("the detail address carries the item key, encoded", () => {
  assert.equal(detailHref("flow1", "k1:capex:2025-12-31|a"), "#/argus/flow1/5/k1%3Acapex%3A2025-12-31%7Ca");
});

test("next and previous stay among the open values while the current one is open, else among all", () => {
  const rows = [row("a", "x", true), row("b", "x", false), row("c", "y", true), row("d", "y", true)];
  assert.equal(neighbourKey(rows, "a", 1), "c");
  assert.equal(neighbourKey(rows, "c", -1), "a");
  assert.equal(neighbourKey(rows, "a", -1), null);
  assert.equal(neighbourKey(rows, "d", 1), null);
  assert.equal(neighbourKey(rows, "b", 1), "c");
  assert.equal(neighbourKey(rows, "nope", 1), null);
});

test("the rail lists the companies in row order with the first open value to open and the ticker as label", () => {
  const rows = [row("a", "x", false), row("b", "x", true), row("c", "y", false), row("d", "x", true, "r0")];
  const rail = railCompanies(rows, [{ company_id: "x", ticker: "XX" }, { company_id: "y", ticker: null }]);
  assert.deepEqual(rail.map((c) => [c.id, c.label, c.open, c.total, c.firstKey]), [
    ["r1/x", "XX", 1, 2, "b"], ["r1/y", "Y", 0, 1, "c"], ["r0/x", "XX", 1, 1, "d"],
  ]);
});

const field = (id: string, over: Partial<ExtractedField> = {}): ExtractedField =>
  ({ field_id: id, field_name: id, value: 1, citations: [], confidence: 0.7, grounded: true, conflicting_sources: false, period_end: "2025-12-31", ...over });

test("a row's stored field is found by its run, company and key", () => {
  const rec = { company_id: "c1", issuer_key: "k1", run_id: "r1", name: "A", fields: [field("capex")] } as unknown as ExtractionRecord;
  assert.equal(fieldOf([rec], "r1", "c1", "k1:capex:2025-12-31")?.field.field_id, "capex");
  assert.equal(fieldOf([rec], "r2", "c1", "k1:capex:2025-12-31"), null);
  assert.equal(fieldOf([rec], "r1", "c1", "k1:other:2025-12-31"), null);
});

test("the dock's question reads per kind of row", () => {
  const base = { field: "Low-carbon capex share", value: "8.7 %", period: null, notFound: false };
  assert.equal(questionFor(base), "Is 8.7 % the low-carbon capex share?");
  assert.equal(questionFor({ ...base, period: "2025-12-31" }), "Is 8.7 % the low-carbon capex share for 2025-12-31?");
  assert.equal(questionFor({ ...base, notFound: true }), "Is low-carbon capex share really not disclosed?");
  assert.equal(questionFor({ ...base, accepted: "9 %" }), "Replace the accepted 9 % with 8.7 % for low-carbon capex share?");
  assert.equal(questionFor({ ...base, companyLevel: true, value: "Stopped" }), "Low-carbon capex share: Stopped");
});

test("decision buttons keep the list's words", () => {
  assert.deepEqual(decisionOptions({ notFound: false }).choices, ["approve", "correct", "reject"]);
  assert.equal(decisionOptions({ notFound: false }).labels?.correct, "Edit");
  assert.equal(decisionOptions({ notFound: true }).labels?.approve, "Confirm not disclosed");
  assert.deepEqual(decisionOptions({ notFound: false, accepted: "1" }).choices, ["reject", "approve"]);
  assert.deepEqual(decisionOptions({ notFound: false, companyLevel: true }), {});
});

test("card and passage lines say who looked and what is asked of the person", () => {
  assert.equal(cardLine({ confidence: 0.7 }, true, "x"), "conf 0.70 · needs you");
  assert.equal(cardLine({ confidence: 0.8 }, false, "approved"), "conf 0.80 · approved");
  assert.equal(passageLine({ extractor_confidence: 0.8, verifier_confidence: 0.9, grounded: true }, { grounded: true }), "extractor ✓ · verifier ✓");
  assert.equal(passageLine({ extractor_confidence: 0.8, verifier_confidence: null, grounded: false }, { grounded: false }), "extractor ✓ · quote not found");
  assert.equal(passageLine({ extractor_confidence: null, verifier_confidence: null, grounded: true }, { grounded: true }), "cited");
  assert.equal(passageLine({ extractor_confidence: null, verifier_confidence: null, grounded: true }, null), "no citation");
});

test("a schema data type reads as words", () => {
  assert.equal(dataTypeLabel("boolean"), "Boolean");
  assert.equal(dataTypeLabel("currency_amount"), "Currency amount");
});
