import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// The top bar became the sidebar (docs/superpowers/specs/2026-12-06-app-layout-linear.md, slice 1): what these rows
// guarded about the bar now holds for AppSidebar. Rows about the bar's menus went with the bar.
const read = (p: string) => readFileSync(new URL(p, import.meta.url), "utf8");
const bar = () => read("../src/components/AppSidebar.tsx");

test("sp_ac3b_search_is_named_with_its_shortcut", () => {
  assert.ok(bar().includes('aria-label="Search or ask (Ctrl K)"'));
});
test("sp_ac5_same_badge_source", () => {
  // One count: the sidebar's, fed by /api/waiting through App.
  assert.ok(read("../src/App.tsx").includes("getWaiting("), "App");
  assert.match(read("../src/App.tsx"), /<AppSidebar\b[^>]*needsYou=\{waiting\?\.total/);
});
test("wc_badge_not_from_review_count", () => {
  assert.ok(!read("../src/App.tsx").includes("review_count"));
});
test("sp_kbd_hints_hidden_from_names", () => {
  const kbds = bar().match(/<kbd[^>]*>/g) ?? [];
  assert.equal(kbds.length, 1);
  for (const k of kbds) assert.ok(k.includes('aria-hidden="true"'), k);
});
test("pr1_sidebar_replaces_top_bar_and_workspace_row", () => {
  const app = read("../src/App.tsx");
  assert.match(app, /<AppSidebar\b/);
  for (const gone of ["AppTopbar", "WorkspaceRow", "app-shell-start"]) assert.ok(!app.includes(gone), gone);
});
test("pr1_drawer_closes_on_hashchange", () => assert.ok(bar().includes('addEventListener("hashchange"')));

// Sticky page parts sit below the phone bar (52 px, 640 px and less) instead of sliding under it; the sidebar needs no offset.
test("pr1_sticky_parts_clear_the_phone_bar", () => {
  const css = read("../src/index.css");
  const shell = read("../src/styles/appShell.css");
  assert.match(css, /--topbar-h: 0px;/);
  assert.match(css, /\.ballot-bar \{ position: sticky; top: var\(--topbar-h\);/);
  assert.match(css, /\.source-panel \{[^}]*top: calc\(var\(--topbar-h\) \+ 12px\);/);
  assert.match(shell, /@media \(max-width: 640px\) \{\s*:root \{ --topbar-h: 52px; \}/);
});

// Review fix: no message sends people to the sidebar, which is gone.
test("pr1_messages_point_at_the_sidebar_account", () => {
  for (const f of ["../src/lib/reviewer.ts", "../src/pages/StewardWorkflow.tsx"]) assert.ok(!/in the sidebar/.test(read(f)), f);
  assert.match(read("../src/lib/reviewer.ts"), /SIGN_IN_REQUIRED = "[^"]*bottom of the sidebar/);
});
