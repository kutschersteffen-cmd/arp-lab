import test from "node:test";
import assert from "node:assert/strict";
import { WORKSPACES, stepHref } from "../src/lib/processes.ts";
import { ARGUS_GROUPS, SIDEBAR_ORDER, currentHref, sidebarGroups, sidebarGroupsFor, sidebarWorkspace } from "../src/lib/sidebar.ts";

// app-layout-linear, slice 1: AC-11, AC-12, AC-13, AC-14 (the pure parts of the sidebar).
const ws = (id: string) => WORKSPACES.find((w) => w.id === id)!;

// The rule of item 1.7, written out once more from the data.
function expected(id: string) {
  const w = ws(id);
  const taken = new Set<string>();
  const groups = [{ title: w.short ?? w.name, links: [[`#/${w.id}`, "Overview"]] }] as { title: string; links: string[][] }[];
  for (const p of w.processes) {
    const links: string[][] = [];
    for (const s of p.steps.filter((x) => !x.planned)) {
      const to = stepHref(s);
      for (const sc of w.screens) if (!taken.has(sc[0]) && (to === sc[0] || to.startsWith(sc[0] + "/"))) (taken.add(sc[0]), links.push(sc));
    }
    if (links.length) groups.push({ title: p.title, links });
  }
  const more = w.screens.filter(([h]) => !taken.has(h));
  if (more.length) groups.push({ title: "More", links: more });
  return groups;
}

test("sidebar_ac11_groups_follow_the_rule", () => {
  for (const id of ["stewardiq", "transitionIntel", "rdLab", "dataHub"]) assert.deepEqual(sidebarGroups(ws(id)), expected(id), id);
});
test("sidebar_ac12_no_empty_group_every_screen_once", () => {
  for (const w of WORKSPACES.filter((x) => x.id !== "argus")) {
    const groups = sidebarGroups(w);
    assert.ok(groups.every((g) => g.links.length > 0), w.id);
    const hrefs = groups.flatMap((g) => g.links.map(([h]) => h)).filter((h) => h !== `#/${w.id}`);
    assert.deepEqual([...hrefs].sort(), w.screens.map(([h]) => h).sort(), w.id);
  }
});
test("sidebar_rdlab_groups_are_the_process_names", () => {
  assert.deepEqual(sidebarGroups(ws("rdLab")).map((g) => g.title), ["R&D Lab", "Build a thematic universe", "Research a theme", "More"]);
});
test("sidebar_argus_is_fixed_and_others_use_the_rule", () => {
  assert.equal(sidebarGroupsFor(ws("argus")), ARGUS_GROUPS);
  assert.deepEqual(ARGUS_GROUPS.flatMap((g) => g.links.map(([, l]) => l)), ["Overview", "New extraction", "Monitor", "Review", "Inspector", "Research Desk", "Company ledger", "Ratings"]);
  assert.deepEqual(sidebarGroupsFor(ws("dataHub")), sidebarGroups(ws("dataHub")));
});
test("sidebar_order_lists_every_workspace_once", () => assert.deepEqual([...SIDEBAR_ORDER].sort(), WORKSPACES.map((w) => w.id).sort()));

test("sidebar_workspace_of_a_route", () => {
  for (const [hash, id] of [["#/home", "argus"], ["#/review", "argus"], ["#/argus/desk", "argus"], ["#/argus/new/transition_plan", "argus"], ["#/theme", "rdLab"], ["#/rdLab", "rdLab"],
    ["#/transition/company/iss_1", "transitionIntel"], ["#/companies/abc", "argus"], ["#/history", "argus"]]) assert.equal(sidebarWorkspace(hash).id, id, hash);
});

const ARGUS = ARGUS_GROUPS.flatMap((g) => g.links.map(([h]) => h));
test("sidebar_ac13_current_link_is_the_longest_match", () => {
  assert.equal(currentHref("#/argus/new", ARGUS), "#/argus/new");
  assert.equal(currentHref("#/argus/new/transition_plan", ARGUS), "#/argus/new");
  assert.equal(currentHref("#/argus/desk/7", ARGUS), "#/argus/desk");
  assert.equal(currentHref("#/argus", ARGUS), "#/argus");
  assert.equal(currentHref("#/argus/ledger/RWE", ARGUS), "#/argus/ledger");
  assert.equal(currentHref("#/theme", ["#/rdLab", "#/theme", "#/themes"]), "#/theme");
  assert.equal(currentHref("#/history", ARGUS), null);
});
test("sidebar_ac14_a_flows_screens_are_new_extraction", () => {
  for (const hash of ["#/argus/F", "#/argus/F/2", "#/argus/F/settings", "#/argus/F/5/k1/source"]) assert.equal(currentHref(hash, ARGUS), "#/argus/new", hash);
});
