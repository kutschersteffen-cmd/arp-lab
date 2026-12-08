import test from "node:test";
import assert from "node:assert/strict";
import { WORKSPACES, rowLinks, workspaceOfRoute } from "../src/lib/processes.ts";

// App-wide top bar, PR 1 (docs/superpowers/specs/2026-11-15-app-wide-top-bar-design.md).
test("pr1_ac10_workspace_of_route", () => {
  const cases: [string, string | null][] = [
    ["#/argus", "argus"], ["#/argus/abc123", "argus"], ["#/argus/new", "argus"],
    ["#/argus/new/transition_plan", "transitionIntel"], ["#/engagement", "stewardiq"], ["#/library", "dataHub"],
    ["#/review", null], ["#/reporting", null], ["#/home", null], ["#/nosuch", null],
    ["#/review/extraction/x", null],
  ];
  for (const [h, want] of cases) assert.equal(workspaceOfRoute(h), want, h);
});
test("pr1_row_links", () => {
  const argus = WORKSPACES.find((w) => w.id === "argus")!;
  const links = rowLinks(argus);
  assert.deepEqual(links[0], ["#/argus", "Argus"]);
  assert.deepEqual(links.slice(1), [["#/argus/new", "New extraction"]]); // ui-trim-workspaces: the row, not every screen
  const ti = WORKSPACES.find((w) => w.id === "transitionIntel")!;
  assert.deepEqual(rowLinks(ti)[0], ["#/transitionIntel", "Transition Intel"]);
});

test("the Research Desk (#/argus/desk) belongs to R&D Lab, not Argus", () => {
  assert.equal(workspaceOfRoute("#/argus/desk"), "rdLab");
  assert.equal(workspaceOfRoute("#/argus/desk/chat1"), "rdLab");
  assert.equal(workspaceOfRoute("#/argus/new"), "argus");
});
