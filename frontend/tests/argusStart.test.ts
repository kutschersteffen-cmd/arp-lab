import { test } from "node:test";
import assert from "node:assert/strict";
import { agoText, argusRows, deskLine, extractCard, filterRows, needsYouList, tiles, waiting } from "../src/lib/argusStart.ts";
import { argusTab } from "../src/lib/argusNav.ts";
import type { ReviewItem, RunManifest } from "../src/types.ts";

const run = (r: Partial<RunManifest>): RunManifest =>
  ({ run_id: "x", run_type: "extraction", status: "running", created_at: "2026-10-01", updated_at: "2026-10-01", params: {}, company_count: 3,
    completed_count: 0, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0, ...r }) as RunManifest;
const item = (run_id: string, kind = "value"): ReviewItem => ({ run_id, kind, item_key: `${run_id}:${Math.random()}` }) as unknown as ReviewItem;

const R1 = run({ run_id: "r1", status: "running", created_at: "2026-10-01", params: { schema_name: "Green capex", schema_version: "s1:v2", started_by: "alice" } });
const R2 = run({ run_id: "r2", run_type: "extraction", status: "completed", review_count: 2, created_at: "2026-10-02", params: { schema_name: "Scope 1", schema_version: "s2:v1", started_by: "bob" } });

test("rows are Argus runs only, newest first, labelled and stepped", () => {
  const rows = argusRows([R1, R2, run({ run_id: "t", run_type: "theme", status: "completed", created_at: "2026-10-03" })], [item("r2")]);
  assert.deepEqual(rows.map((r) => [r.runId, r.label, r.step, r.status, r.startedBy, r.companies]), [
    ["r2", "Scope 1 v1", 5, "Needs you", "bob", 3],
    ["r1", "Green capex v2", 4, "Running", "alice", 3],
  ]);
  assert.deepEqual(rows.map((r) => r.openHref), ["#/review/extraction/r2", "#/history/r1"]);
});

test("cancelled is Stopped, failed is Failed, finished without review is Finished; old transition_plan runs list", () => {
  const rows = argusRows([
    run({ run_id: "a", status: "cancelled", created_at: "1" }),
    run({ run_id: "b", status: "failed", created_at: "2" }),
    run({ run_id: "c", run_type: "extraction", status: "partially_completed", created_at: "3" }),
    run({ run_id: "d", run_type: "transition_plan", status: "completed", created_at: "4" }),
    run({ run_id: "e", status: "pending", created_at: "5" }),
  ], []);
  assert.deepEqual(rows.map((r) => [r.runId, r.label, r.step, r.status]), [
    ["e", "Extraction", 4, "Running"],
    ["d", "Transition Plan", 5, "Finished"],
    ["c", "Extraction", 5, "Finished"],
    ["b", "Extraction", 4, "Failed"],
    ["a", "Extraction", 4, "Stopped"],
  ]);
});

test("a run without started_by shows null and is hidden by Only mine", () => {
  const rows = argusRows([run({ run_id: "old" }), R1], []);
  assert.equal(rows.find((r) => r.runId === "old")!.startedBy, null);
  assert.deepEqual(filterRows(rows, { step: null, mineOf: "alice" }).map((r) => r.runId), ["r1"]);
});

test("filterRows by step and by mine", () => {
  const rows = argusRows([R1, R2], []);
  assert.deepEqual(filterRows(rows, { step: null, mineOf: null }).map((r) => r.runId), ["r2", "r1"]);
  assert.deepEqual(filterRows(rows, { step: 4, mineOf: null }).map((r) => r.runId), ["r1"]);
  assert.deepEqual(filterRows(rows, { step: null, mineOf: "bob" }).map((r) => r.runId), ["r2"]);
  assert.deepEqual(filterRows(rows, { step: 4, mineOf: "bob" }), []);
});

test("waiting counts only items of Argus rows and leaves empty groups out", () => {
  const rows = argusRows([R1, R2], []);
  assert.deepEqual(waiting(rows, [item("r2"), item("r2"), item("stewardiq_run")]), { total: 2, groups: [{ label: "Values to review", count: 2 }] });
  assert.deepEqual(waiting(filterRows(rows, { step: null, mineOf: "alice" }), [item("r2"), item("r2")]), { total: 0, groups: [] });
});

test("waiting groups documents and errors", () => {
  const rows = argusRows([R2, run({ run_id: "f", status: "failed" })], []);
  assert.deepEqual(waiting(rows, [item("r2"), item("r2", "quarantined_document")]), {
    total: 3,
    groups: [{ label: "Values to review", count: 1 }, { label: "Documents to check", count: 1 }, { label: "Errors", count: 1 }],
  });
});

test("tiles: five steps, step 5 reads '2 values need you', others null; empty input gives five zeros", () => {
  const t = tiles(argusRows([R1, R2], []), [item("r2"), item("r2"), item("other")]);
  assert.deepEqual(t.map((x) => [x.step, x.label, x.count, x.needs]), [
    [1, "Companies", 0, null], [2, "Documents", 0, null], [3, "Fields and settings", 0, null], [4, "Extract", 1, null], [5, "Review", 1, "2 values need you"],
  ]);
  assert.deepEqual(tiles([], []).map((x) => [x.count, x.needs]), [[0, null], [0, null], [0, null], [0, null], [0, null]]);
  assert.equal(tiles(argusRows([run({ status: "failed" })], []), [])[3].needs, "1 failed");
});

test("a running run with review items stays Running at step 4 and its items still count", () => {
  const rows = argusRows([run({ run_id: "r", status: "running", review_count: 1 })], [item("r")]);
  assert.deepEqual([rows[0].step, rows[0].status], [4, "Running"]);
  assert.equal(waiting(rows, [item("r")]).total, 1);
  assert.equal(tiles(rows, [item("r")])[4].needs, null);
});

test("a finished run leaves Needs you once none of its items is open, whatever review_count says", () => {
  const done = run({ run_id: "d", status: "completed", review_count: 4 });
  assert.equal(argusRows([done], [])[0].status, "Finished");
  assert.equal(argusRows([done], [item("d")])[0].status, "Needs you");
});

test("rows show the starter's name and filter on the starter's id; old runs fall back to the id", () => {
  const rows = argusRows([run({ run_id: "n", params: { started_by: "u-1", started_by_name: "Alice Smith" } }), run({ run_id: "o", params: { started_by: "bob" } })], []);
  assert.deepEqual(rows.map((r) => [r.runId, r.starterName]), [["n", "Alice Smith"], ["o", "bob"]]);
  assert.deepEqual(filterRows(rows, { step: null, mineOf: "u-1" }).map((r) => r.runId), ["n"]);
});

test("a run started from a flow opens that flow's step; the flow is no longer a draft row", () => {
  const f = { flow_id: "f1", run_id: "r1", step: 4, companies: [], created_at: "2026-10-01", started_by: "alice", started_by_name: "Alice" };
  const rows = argusRows([R1, R2], [], [f as never]);
  assert.deepEqual(rows.map((r) => [r.runId, r.openHref]), [["r2", "#/review/extraction/r2"], ["r1", "#/argus/f1/4"]]);
  const done = argusRows([run({ run_id: "r1", status: "completed" })], [], [f as never]);
  assert.equal(done[0].openHref, "#/argus/f1/5");
});

// UI polish 1, F7: a failed note is not amber.
test("pol_ac7_tile_tone", () => {
  const failed = tiles(argusRows([run({ run_id: "f1", status: "failed" }), run({ run_id: "f2", status: "failed" })], []), []);
  assert.deepEqual([failed[3].tone, failed[3].needs], ["failed", "2 failed"]);
  const values = tiles(argusRows([R2], []), [item("r2"), item("r2"), item("r2")]);
  assert.equal(values[4].tone, "await");
  assert.ok(tiles([], []).every((t) => t.tone === null));
});

const NOW = new Date("2026-11-30T12:00:00");
const iso = (minutesAgo: number) => new Date(NOW.getTime() - minutesAgo * 60000).toISOString();

test("agoText: minutes under an hour, hours under a day, then the day and month", () => {
  assert.equal(agoText(iso(12), NOW), "12 min ago");
  assert.equal(agoText(iso(60), NOW), "1 h ago");
  assert.equal(agoText(iso(23 * 60 + 59), NOW), "23 h ago");
  assert.equal(agoText("2026-11-27T09:00:00", NOW), "27 Nov");
});

test("the Research Desk card names the chat updated last, or says there is none", () => {
  const chats = [{ title: "Old", updated_at: iso(3 * 24 * 60) }, { title: "Low-carbon capex, RWE vs E.ON", updated_at: iso(12) }];
  assert.equal(deskLine(chats, NOW), "Last question: Low-carbon capex, RWE vs E.ON · 12 min ago");
  assert.equal(deskLine([], NOW), "No questions yet.");
});

test("rows carry where the flow started and the settings profile, with Standard as the default", () => {
  const flows = [{ flow_id: "f1", run_id: "r1", started_from: "Saved universe" }, { flow_id: "f2", run_id: "r2", started_from: "Upload" }] as never;
  const rows = argusRows([run({ run_id: "r1", status: "completed", params: { settings_profile: "Quick" } }), run({ run_id: "r2", status: "completed", created_at: "2026-10-03" })], [], flows);
  assert.deepEqual(rows.map((r) => [r.runId, r.startedFrom, r.settings, r.flowId]), [["r2", "Upload", "Standard", "f2"], ["r1", "Saved universe", "Quick", "f1"]]);
});

test("the Extract and score card shows the newest finished run and its open values", () => {
  const rows = argusRows([run({ run_id: "old", status: "completed", created_at: "2026-11-28", company_count: 10 }),
    run({ run_id: "new", status: "completed", created_at: "2026-11-29", company_count: 10, params: { schema_name: "Transition capex" } })], [item("new"), item("new"), item("old")]);
  const card = extractCard(rows, [item("new"), item("new"), item("old")]);
  assert.equal(card?.line, "Transition capex · 10 companies · 2 values wait for you");
  assert.equal(extractCard([], []), null);
});

test("the needs-you list takes the first four open items in the server's order and labels their reasons", () => {
  const items = ["value", "conflict", "quarantined_document", "value", "value", "value"].map((kind, n) => ({
    run_id: "r1", run_type: "extraction", kind, item_key: `k${n}`, payload: { name: "RWE AG", field: { field_name: "Total capex", value: 11887, value_state: "found", unit: "€m" } },
  })) as unknown as ReviewItem[];
  const rows = argusRows([run({ run_id: "r1", status: "completed" })], items, [{ flow_id: "f1", run_id: "r1", started_from: "Typed" }] as never);
  const { shown, total } = needsYouList(rows, items);
  assert.equal(total, 6);
  assert.deepEqual(shown.map((n) => n.reason), ["Awaiting review", "Conflict", "Document check", "Awaiting review"]);
  assert.deepEqual([shown[0].field, shown[0].company, shown[0].value, shown[0].href], ["Total capex", "RWE AG", "11887 €m", "#/argus/f1/5/k0"]);
});

test("each Argus route marks one tab", () => {
  assert.equal(argusTab("argus", []), "overview");
  assert.equal(argusTab("argus", ["new"]), "new");
  assert.equal(argusTab("argus", ["f9", "3"]), "new");
  assert.equal(argusTab("argus", ["f9", "5", "k1"]), "new");
  assert.equal(argusTab("argus", ["desk", "7"]), "desk");
  assert.equal(argusTab("argus", ["ledger", "rwe"]), "ledger");
  assert.equal(argusTab("argus", ["settings"]), "settings");
  assert.equal(argusTab("argusWalkthrough", ["run", "r1"]), "walkthrough");
});
