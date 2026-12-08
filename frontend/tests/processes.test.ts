import { test } from "node:test";
import assert from "node:assert/strict";
import { DECISION_STAGES, PROCESSES, WORKSPACES, stepHref, workspaceOfProcess } from "../src/lib/processes.ts";

test("five workspaces, each with at least one process, and process ids unique", () => {
  assert.deepEqual(WORKSPACES.map((w) => w.id), ["stewardiq", "argus", "transitionIntel", "rdLab", "dataHub"]);
  assert.ok(WORKSPACES.every((w) => w.processes.length > 0));
  assert.equal(new Set(PROCESSES.map((p) => p.id)).size, PROCESSES.length);
});

test("a process finds its workspace; old Processes-screen ids still resolve", () => {
  for (const id of ["onboard", "climate", "engage", "client", "thematic"]) assert.ok(workspaceOfProcess(id), id);
  assert.equal(workspaceOfProcess("extract")?.id, "argus");
  assert.equal(workspaceOfProcess("nope"), undefined);
});

test("stewardship decisions are counted once per stage, never for the ballot stage", () => {
  assert.equal(new Set(DECISION_STAGES).size, DECISION_STAGES.length);
  assert.ok(!DECISION_STAGES.includes("voting"), "ballots are counted on the Proxy Voting runs");
  assert.ok(DECISION_STAGES.includes("drafting"));
});

test("a step links to its screen and sub-screen", () => {
  assert.equal(stepHref({ tab: "portfolio-monitoring", sub: "holdings", label: "", does: "" }), "#/portfolio-monitoring/holdings");
  assert.equal(stepHref({ tab: "review", label: "", does: "" }), "#/review");
});

test("Argus starts with the company step of a new flow and tracks xbrl_fetch runs", () => {
  const argus = WORKSPACES.find((w) => w.id === "argus")!;
  assert.deepEqual(argus.processes.map((p) => p.id), ["extract"]);
  assert.equal(stepHref(argus.processes[0].steps[0]), "#/argus/new");
  assert.ok(argus.runTypes.includes("xbrl_fetch"));
  assert.equal(WORKSPACES.find((w) => w.runTypes.includes("xbrl_fetch"))?.id, "argus");
  const links = argus.screens.map(([href]) => href);
  assert.ok(links.includes("#/argus/new") && !links.includes("#/xbrl"));
});

test("R&D Lab keeps its screens and processes", () => {
  const rdLab = WORKSPACES.find((w) => w.id === "rdLab")!;
  const kept: [string, string][] = [
    ["#/emergingThemes", "Theme Radar"],
    ["#/taxonomy", "Taxonomies"],
    ["#/theme", "Theme Builder"],
    ["#/argus/desk", "Research Desk"],
  ];
  for (const pair of kept) assert.ok(rdLab.screens.some(([h, l]) => h === pair[0] && l === pair[1]), pair[0]);
  const ids = rdLab.processes.map((p) => p.id);
  for (const id of ["thematic", "theme"]) assert.ok(ids.includes(id), id);
});

test("R&D Lab lists the Value Chain Explorer right after Taxonomies", () => {
  const screens = WORKSPACES.find((w) => w.id === "rdLab")!.screens;
  const at = screens.findIndex(([h]) => h === "#/valueChain");
  assert.deepEqual(screens[at], ["#/valueChain", "Value Chain Explorer"]);
  assert.deepEqual(screens[at - 1], ["#/taxonomy", "Taxonomies"]);
});

test("StewardIQ links RFP Answers, which no other page links", () => {
  const stewardiq = WORKSPACES.find((w) => w.id === "stewardiq")!;
  assert.ok(stewardiq.screens.some(([h, l]) => h === "#/rfp" && l === "RFP Answers"));
});
