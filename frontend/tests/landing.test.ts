import test from "node:test";
import assert from "node:assert/strict";
import { entryTab } from "../src/lib/nav.ts";
import { pillText } from "../src/lib/landing.ts";
import { hexRgb, landingGround, orbGlow } from "../src/lib/orbMotion.ts";

// Night Desk release 5 (docs/superpowers/specs/2026-11-09-night-desk-landing-design.md).
test("r5_ac1", () => { for (const h of ["", "#", "#/", "#/welcome"]) assert.equal(entryTab(h), "welcome", h); });
test("r5_ac2", () => { for (const h of ["#/home", "#/review/extraction/r1", "#/argus", "#/nonsense"]) assert.equal(entryTab(h), null, h); });
// Final-review fixes.
const read = async (p: string) => (await import("node:fs")).readFileSync(new URL(p, import.meta.url), "utf8");
test("phones_can_scroll_the_landing_page", async () => {
  const css = await read("../src/index.css");
  const m = css.slice(css.lastIndexOf("@media (max-width: 700px)"));
  assert.match(m, /\.landing \{[^}]*overflow-y: auto/);
});
// Landing brand refresh (docs/superpowers/specs/2026-11-14-landing-brand-refresh-design.md).
// Its see-through intro, serif headline and canvas tests went with the dot animation (expressive-ui-orb, Supersedes).
const css = async () => read("../src/index.css");
const rule = (src: string, sel: string) => {
  const i = src.indexOf(sel + " {");
  assert.ok(i >= 0, sel);
  return src.slice(i, src.indexOf("}", i));
};
const rootBlock = (src: string) => src.slice(src.indexOf(":root {"), src.indexOf("}", src.indexOf(":root {")));
const landingRules = (src: string) => src.match(/\.landing[^{]*\{[^}]*\}/g) ?? [];
// expressive-ui-orb: one token block, brand orange #ff6a2b.
test("ac4_brand_apex", async () => assert.match(rootBlock(await css()), /--brand-apex: #ff6a2b;/));
test("ac5_orb_token", async () => assert.match(rootBlock(await css()), /--orb: #ff6a2b;/));
test("ac6_no_signal_on_landing", async () => {
  for (const r of landingRules(await css())) assert.doesNotMatch(r, /--hi|--await-edge/, r);
});
test("ac7_no_colour_literals_in_landing_css", async () => {
  for (const r of landingRules(await css())) assert.doesNotMatch(r, /#[0-9a-fA-F]{3,8}\b|rgba?\(|oklch\(/, r);
});
const landingTsx = async () => read("../src/pages/Landing.tsx");
test("ac3_lockup_svg", async () => {
  const src = await landingTsx();
  assert.ok(src.includes('role="img"') && src.includes('aria-label="ARP"') && src.includes("var(--brand-apex)"));
  assert.doesNotMatch(src, /<\/svg>\s*ARP\b/);
});
test("ac14_copy", async () => {
  const src = await landingTsx();
  assert.ok(src.includes("Company research and stewardship at scale."));
  assert.ok(src.includes("Leveraging expert judgement through Agents."));
  assert.ok(!src.includes("Agents propose."));
});
test("ac7_no_colour_literals_in_landing_tsx", async () => assert.doesNotMatch(await landingTsx(), /#[0-9a-fA-F]{3,8}\b|rgba?\(|oklch\(/));
test("ac6_no_signal_in_landing_tsx", async () => assert.doesNotMatch(await landingTsx(), /--hi\b|--hi-ink|--await-edge/));

// Landing in the Linear layout (docs/superpowers/specs/2026-12-06-landing-linear.md).
test("landing_ac3_pill_text", () => {
  assert.equal(pillText(2, 267), "2 agents at work · 267 items need you");
  assert.equal(pillText(1, 1), "1 agent at work · 1 item needs you");
  assert.equal(pillText(0, 5), "No agents at work · 5 items need you");
  assert.equal(pillText(3, 0), "3 agents at work · Nothing needs you");
  assert.equal(pillText(null, 267), "267 items need you");
  assert.equal(pillText(2, null), "2 agents at work");
  assert.equal(pillText(null, null), null);
});
test("landing_ac12c_orb_glow", () => {
  assert.deepEqual(orbGlow(false), { gain: 1, radius: 0.62, sprite: 3.2 });
  assert.deepEqual(orbGlow(true), { gain: 0.65, radius: 0.5, sprite: 2.5 });
});
test("landing_hex_rgb", () => {
  assert.deepEqual(hexRgb(" #FFFFFF "), [1, 1, 1]);
  assert.deepEqual(hexRgb("#000000"), [0, 0, 0]);
  assert.deepEqual(hexRgb("#fff"), [1, 1, 1]); // a minified build writes #FFFFFF as #fff
  assert.deepEqual(hexRgb("#0b0e14"), [11 / 255, 14 / 255, 20 / 255]);
  assert.equal(hexRgb("#ffff"), null);
  assert.equal(hexRgb("rgb(0, 0, 0)"), null);
  assert.equal(hexRgb(""), null);
});
const ARP_TOKENS: Record<string, [string, string]> = {
  ground: ["#0B0E14", "#FFFFFF"], rail: ["#11151D", "#F2F2F4"], wash: ["#07090D", "#F6F6F8"], band: ["#131824", "#F7FAFC"],
  hover: ["#171D2A", "#F1F6FA"], sel: ["#1C2A46", "#E4EEFB"], line: ["#222A38", "#D5DFE6"], ink: ["#EAF1F7", "#071426"],
  ink2: ["#A8B0BD", "#455B6E"], ink3: ["#8B94A7", "#526577"], btn: ["#A9D8E2", "#071426"], onBtn: ["#071426", "#FFFFFF"],
  ghost: ["#131824", "#FFFFFF"], ghostEdge: ["#323C50", "#C1D1DE"], card: ["#131824", "#F7FAFC"], cardEdge: ["#2A3345", "#C1D1DE"],
  teal: ["#73C4CA", "#1C5E63"], fill: ["#73C4CA", "#226B70"], amber: ["#F0A06E", "#9A5218"], amberDot: ["#EC844A", "#D2731F"],
  red: ["#F06A7D", "#C8281E"], green: ["#6FD08C", "#1B7F31"], run: ["#B3A1EC", "#6B55C2"], navy: ["#A9C3EE", "#1F3A8A"],
  segEdge: ["#465266", "#B5C6D4"], segLine: ["#606E87", "#7D8FA1"], chip: ["#1C2A46", "#EDF4F9"],
  shadow: ["0 1px 2px rgba(0,0,0,.35), 0 6px 18px rgba(0,0,0,.28)", "0 1px 2px rgba(7,20,38,.05), 0 4px 14px rgba(7,20,38,.06)"],
};
const block = (src: string, head: string) => src.slice(src.indexOf(head), src.indexOf("\n}\n", src.indexOf(head)));
test("landing_ac1_ac2_arp_tokens", async () => {
  const src = await css();
  const dark = block(src, ":root {");
  const light = block(src, ':root[data-theme="light"] {');
  for (const [k, [d, l]] of Object.entries(ARP_TOKENS)) {
    assert.ok(dark.toLowerCase().includes(`--arp-${k}: ${d};`.toLowerCase()), `dark ${k}`);
    assert.ok(light.toLowerCase().includes(`--arp-${k}: ${l};`.toLowerCase()), `light ${k}`);
  }
  assert.equal(Object.keys(ARP_TOKENS).length, 28);
});
// app-layout-linear item 1.1: two Schneeweiß values darken, and both blocks gain --arp-tint and --arp-scrim.
test("shell_ac1_ac3_tint_and_scrim", async () => {
  const src = await css();
  const dark = block(src, ":root {");
  const light = block(src, ':root[data-theme="light"] {');
  assert.ok(dark.includes("--arp-tint: #131824;") && dark.includes("--arp-scrim: rgba(0, 0, 0, 0.55);"));
  assert.ok(light.includes("--arp-tint: #F3F6F9;") && light.includes("--arp-scrim: rgba(7, 20, 38, 0.32);"));
});
test("landing_ac12_no_colour_literals_in_orb_tsx", async () => assert.doesNotMatch(await read("../src/components/Orb.tsx"), /#[0-9a-fA-F]{3,8}\b|rgba?\(|oklch\(/));
test("landing_ac23_hub_data_moved", async () => {
  assert.doesNotMatch(await landingTsx(), /from "\.\/ProcessHub"/);
  const hub = await read("../src/lib/hubData.ts");
  assert.match(hub, /export function useRuns/);
  assert.match(hub, /export function useWaitingTotal/);
  assert.doesNotMatch(await read("../src/pages/ProcessHub.tsx"), /export function (useRuns|useWaitingTotal)/);
});
test("landing_ground_from_token", () => {
  assert.deepEqual(landingGround(" #fff", true), { rgb: [1, 1, 1], light: true });
  assert.deepEqual(landingGround("#0B0E14", false), { rgb: [11 / 255, 14 / 255, 20 / 255], light: false });
  assert.equal(landingGround("", false), undefined);
});
test("landing_headline_wraps_not_balances", async () => assert.match(rule(await css(), ".landing-copy h1"), /text-wrap: wrap;/));
