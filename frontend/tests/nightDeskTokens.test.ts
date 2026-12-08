import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { execSync } from "node:child_process";

// Night Desk release 1 (docs/superpowers/specs/2026-11-08-night-desk-colours-design.md).
// DOM-less: the token block is parsed straight from index.css. Since expressive-ui-orb
// (docs/superpowers/specs/2026-11-22-expressive-ui-orb.md, Supersedes) there is one block: black.
const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8");

function blockAfter(src: string, from: number): string {
  const open = src.indexOf("{", from);
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    if (src[i] === "{") depth++;
    else if (src[i] === "}" && --depth === 0) return src.slice(open + 1, i);
  }
  throw new Error("unclosed block");
}
function vars(body: string): Map<string, string> {
  const m = new Map<string, string>();
  for (const [, k, v] of body.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) {
    assert.ok(!m.has(k), `${k} is declared twice in one block`);
    m.set(k, v.trim().toLowerCase());
  }
  return m;
}
const root = vars(blockAfter(css, css.indexOf(":root {")));
// A legacy variable now points at a palette token (app-layout-linear, item 1.2): follow `var(--x)` to its value.
const lookup = (t: Map<string, string>, k: string): string => {
  let v = t.get(k)!;
  for (let m = /^var\((--[\w-]+)\)$/.exec(v); m; m = /^var\((--[\w-]+)\)$/.exec(v)) v = t.get(m[1])!;
  return v;
};

// expressive-ui-orb, the look recoloured to the Petrol palette (owner, 2026-11-29), then to graphite (owner, 2026-11-30): the token table.
const BLACK: Record<string, string> = {
  "--bg": "var(--arp-ground)", "--panel": "var(--arp-card)", "--panel-2": "var(--arp-card)", "--panel-border": "var(--arp-cardedge)",
  "--panel-border-strong": "var(--arp-ghostedge)", "--field-border": "var(--arp-segline)", "--well": "var(--arp-band)",
  "--text": "var(--arp-ink)", "--muted": "var(--arp-ink2)", "--accent": "var(--arp-teal)", "--accent-tint": "rgb(86 174 177 / 0.14)",
  "--sidebar-bg": "var(--arp-rail)", "--on-accent": "var(--arp-ground)", "--await": "rgb(236 132 74 / 0.14)",
  "--await-edge": "var(--arp-amber)", "--hi": "var(--arp-amber)", "--hi-ink": "var(--arp-amber)", "--on-hi": "var(--arp-ground)",
  "--high": "var(--arp-green)", "--low": "var(--arp-red)", "--brand-apex": "#ff6a2b", "--orb": "#ff6a2b",
  "--mid": "#e8c64d", "--neutral": "#939494", "--accent-ink": "var(--arp-teal)",
  "--font-pixel": '"geist pixel square", "geist mono", ui-monospace, monospace',
};
const eqAll = (got: Map<string, string>, want: Record<string, string>) =>
  assert.deepEqual(Object.fromEntries(Object.keys(want).map((k) => [k, got.get(k)])), want);

test("orb_ac5_black_tokens", () => eqAll(root, BLACK));
test("orb_one_theme_block", () => {
  assert.equal(css.match(/(^|\n):root\s*\{/g)?.length, 1, "one :root block");
  // Superseded by light-theme-e: light is a second block under data-theme, set by the user's toggle, never by the OS.
  assert.doesNotMatch(css, /prefers-color-scheme/);
  assert.equal(css.match(/(^|\n):root\[data-theme="light"\]\s*\{/g)?.length, 1, "one light token block");
  assert.match(blockAfter(css, css.indexOf(":root {")), /color-scheme: dark;/);
});
test("ac4_fonts", () => {
  assert.ok(root.get("--font-display")!.startsWith('"geist"'));
  assert.ok(root.get("--font-mono")!.startsWith('"geist mono"'));
});
// The old light brand orange #ea4c14 is gone with the light theme; #ff6a2b is the brand orange and is never the signal. Lime stays banned.
test("ac5_no_old_signal_colours", () => {
  assert.doesNotMatch(css, /c6ff3d/i);
  assert.doesNotMatch(css, /ea4c14/i);
});
test("ac5_brand_orange_is_not_the_signal", () => {
  for (const k of ["--hi", "--hi-ink", "--await-edge", "--on-hi"]) assert.doesNotMatch(root.get(k) ?? "", /ea4c14|ff6a2b/i, k);
});

type RGB = [number, number, number];
const hex = (h: string): RGB => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as RGB;
const rgb = (v: string, under: RGB): RGB => {
  if (v.startsWith("#")) return hex(v);
  const [r, g, b, a] = v.match(/[\d.]+/g)!.map(Number);
  return [r, g, b].map((c, i) => c * a + under[i] * (1 - a)) as RGB;
};
const lum = (c: RGB) => {
  const [r, g, b] = c.map((x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a: RGB, b: RGB) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const pairs = (t: Map<string, string>, list: [string, string][], min: number) => {
  const panel = hex(lookup(t, "--panel"));
  for (const [f, g] of list) {
    const c = contrast(rgb(lookup(t, f), panel), rgb(lookup(t, g), panel));
    assert.ok(c >= min, `${f} on ${g} = ${c.toFixed(2)} < ${min}`);
  }
};
const both = [root];
test("ac6_text_contrast", () => both.forEach((t) =>
  pairs(t, ["--text", "--muted", "--hi-ink"].flatMap((f) => ["--bg", "--panel", "--well"].map((g) => [f, g] as [string, string])), 4.5)));
test("ac6b_fill_contrast", () => both.forEach((t) =>
  pairs(t, [["--on-accent", "--accent"], ["--on-hi", "--hi"], ["--hi-ink", "--await"]], 4.5)));
test("ac6c_status_contrast", () => both.forEach((t) => pairs(t, [["--high", "--panel"], ["--low", "--panel"]], 3)));

test("ac7_radii", () =>
  assert.deepEqual(["--r-xs", "--r-sm", "--r-md", "--r-lg", "--r-pill"].map((k) => root.get(k)), ["2px", "4px", "4px", "6px", "4px"]));

test("ac8_nav_count_uses_signal_token", () => {
  const rule = blockAfter(css, css.indexOf("\n.nav-count {"));
  assert.match(rule, /background:\s*var\(--hi\)/);
});

test("ac9_mid_vs_hi_delta", () => {
  const lab = (c: RGB) => {
    const [r, g, b] = c.map((x) => { x /= 255; return x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; });
    const f = (t: number) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
    const X = f((r * 0.4124 + g * 0.3576 + b * 0.1805) / 0.95047), Y = f(r * 0.2126 + g * 0.7152 + b * 0.0722),
      Z = f((r * 0.0193 + g * 0.1192 + b * 0.9505) / 1.08883);
    return [116 * Y - 16, 500 * (X - Y), 200 * (Y - Z)];
  };
  const [a, b] = [lab(hex(lookup(root, "--mid"))), lab(hex(lookup(root, "--hi")))];
  assert.ok(Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) >= 10);
});

test("ac12a_chart_slots", () => {
  const cats = (t: Map<string, string>) => [1, 2, 3, 4].map((i) => t.get(`--cat-${i}`));
  assert.deepEqual(cats(root), ["#56aeb1", "#d34f8e", "#c7c7c5", "#755bba"]);
});

test("ac14_untouched_tokens", (t) => {
  let main: string;
  try { main = execSync("git show origin/main:frontend/src/index.css", { encoding: "utf8" }); }
  catch { t.skip("origin/main not fetched"); return; }
  // Compared with origin/main's root block, or, while main still has the dark blocks, with its dark values over its root block.
  const mainRoot = vars(blockAfter(main, main.indexOf(":root {")));
  const darkAt = main.indexOf(':root[data-theme="dark"]');
  const before = new Map([...mainRoot, ...(darkAt >= 0 ? vars(blockAfter(main, darkAt)) : [])]);
  const keep = (m: Map<string, string>) => [...m].filter(([k]) =>
    /^--(text-(xs|sm|base|md|lg|xl)|s-[\w]+|shadow-(md|lg)|ease|dur)$/.test(k)).sort();
  assert.deepEqual(keep(root), keep(before));
});

// Amber is the "waiting on a person" colour only: its literals live in the token blocks, nowhere else.
test("amber_literals_only_in_token_blocks", () => {
  const outside = css.replace(/:root\s*\{[\s\S]*?\n\}/, "");
  assert.doesNotMatch(outside, /#e0b25a|#d4a650|#85601a|224 178 90|212 166 80/i);
});

function onMain(t: { skip: (m: string) => void }, cmd: string): string | null {
  try { return execSync(cmd, { encoding: "utf8", cwd: new URL("..", import.meta.url).pathname }); }
  catch { t.skip("origin/main not fetched"); return null; }
}
test("ac12b_palette_untouched", (t) => {
  const out = onMain(t, "git diff origin/main -- src/lib/palette.ts");
  if (out !== null) assert.equal(out, "");
});
test("ac13_amber_usage_unchanged", (t) => {
  // Amber may only be added by the rules that release 2 and 3 approved; everything else must match main.
  // The ARP logo's highlight square (sidebar and landing page) is the brand mark, not a status.
  // UI polish 2 L9: the Argus phone card's "Needs you" status dot is a waiting state.
  // Deferred polish minors: a waiting Argus document row tints its whole phone card (the cells' amber, moved to the card).
  // Expressive UI Orb, slice 2: the rail's wait segment, the waiting glow of a start card and its figure area, the
  // drawing's status part, and the hero's "n items need you" link, which the spec sets in the signal colour.
  // Slice 3: the waiting glow of a workspace's figure area and of a process panel.
  // Theme graph view (spec theme-graph-view, owner-approved mockup 2026-12-06): a proposed node, edge or status waits for
  // an approver, so it is amber: the dashed edge, the dashed card border, the status chip and the empty dot.
  // Final layouts (owner, 2026-11-30): warnings are amber; --warn is the one alias, the warning rules read --warn.
  // Rating Builder 2 Boards (spec rating-builder-2, slice 3): the spec draws what still waits for the analyst in the
  // awaiting colour: a draft pill, a metric with no threshold (card, its note and strip), an incomplete rule and its value box.
  const allowed = /\.rb-await \{|\.rb-pill\[data-state="draft"\] \{|\.rb-mcard\[data-waiting\] \{|\.rb-strip\[data-waiting\] \{|\.rb-rule\[data-incomplete\] \{|\.rb-rule-value\[data-waiting\] \{|--warn: var\(--hi\);|\.hub-ws-fig\[data-tone="wait"\] \{|\.hub-process\[data-state="wait"\] \{|\.hub-rail \[data-seg="wait"\] \{|@keyframes rail-breathe \{|\.hub-card-await \.hub-card-fig \{|\.ws-drawing \.ws-lit-wait \{|\.hub-hero-lead a \{|\.source-excerpt-page mark|\.hub-status-wait|\.hub-mark-wait|\.ws-accent-wait|\.hub-card-await \{|td\[data-status="needs-you"\]::before|tr\.argus-row-await \{|\.tg-edge\[data-proposed\] \{|\.tg-card\[data-proposed\] \{|\.tg-status\[data-status="proposed"\] \{|\.tg-dot\[data-proposed\] \{|\.tg-link-status\[data-status="proposed"\] \{|<rect x="26" y="2" width="10" height="10" fill="var\(--hi\)" \/>/;
  const cmd = (ref: string) => `git grep -h -E "var\\(--(hi|hi-ink|await|await-edge)\\)" ${ref} -- src`;
  const main = onMain(t, cmd("origin/main"));
  const head = onMain(t, cmd("HEAD"));
  if (main === null || head === null) return;
  const others = (out: string) => out.split("\n").filter((l) => l && !allowed.test(l));
  // Removing amber (with the code that used it) is fine; adding a use main doesn't have is not.
  const mainLines = new Set(others(main));
  assert.deepEqual(others(head).filter((l) => !mainLines.has(l)), []);
});

// Night Desk release 2 (docs/superpowers/specs/2026-11-08-night-desk-status-design.md).
// All top-level rules for a selector, joined (a selector may be split over several rules).
const rule = (sel: string) => {
  const bodies: string[] = [];
  for (let i = css.indexOf(`\n${sel} {`); i >= 0; i = css.indexOf(`\n${sel} {`, i + 1)) bodies.push(blockAfter(css, i));
  assert.ok(bodies.length, `${sel} rule missing`);
  return bodies.join("\n");
};
test("r2_ac1_run_token", () => {
  assert.equal(root.get("--run"), "var(--arp-run)");
  assert.equal(lookup(root, "--run"), "#b3a1ec");
});
test("r2_ac2_run_contrast", () => both.forEach((t) => pairs(t, [["--run", "--panel"]], 4.5)));
test("r2_ac14_hub_card_radius", () => assert.match(rule(".hub-card"), /border-radius:\s*var\(--r-lg\)/));
test("r2_ac15_tiles_rounded", () => {
  for (const sel of [".dashboard-grid .stat-tile", ".pipeline-pill"]) {
    const r = rule(sel);
    assert.match(r, /border-radius:\s*var\(--r-md\)/, sel);
    assert.doesNotMatch(r, /border-radius:\s*0\b/, sel);
  }
});
test("r2_ac15b_square_controls_unchanged", (t) => {
  const main = onMain(t, "git show origin/main:frontend/src/index.css");
  if (main === null) return;
  for (const sel of [".grl-dn", ".view-toggle button:last-child"]) {
    const line = (src: string) => src.split("\n").find((l) => l.startsWith(`${sel} {`));
    assert.equal(line(css), line(main), sel);
  }
});
test("r2_ac16b_status_colours", () => {
  const want: [string, string][] = [
    [".hub-step-status-now", "--run"], [".hub-step-status-failed", "--low"], [".hub-step-status-done", "--muted"],
    // .nav-dot-* went with the sidebar (2026-11-15-app-wide-top-bar spec).
    [".hub-step-status-idle", "--muted"],
  ];
  for (const [sel, tok] of want) {
    const r = rule(sel);
    assert.ok(r.includes(`var(${tok})`), `${sel} uses ${tok}`);
    assert.doesNotMatch(r, /var\(--(hi|hi-ink|await|await-edge)\)/, sel);
  }
});

// Night Desk release 3 (docs/superpowers/specs/2026-11-08-night-desk-excerpt-design.md).
test("r3_ac10_mark_uses_await", () => {
  const r = rule(".source-excerpt-page mark");
  assert.ok(r.includes("var(--await)") && r.includes("var(--await-edge)"));
});
test("r3_ac11_serif", () => assert.match(rule(".source-excerpt-page"), /font-family:\s*"Source Serif 4"/));
test("r3_ac11b_paper_tokens", () => {
  assert.equal(root.get("--paper"), "#f5f2ea");
  assert.equal(root.get("--ink"), "#1b1a17");
  const r = rule(".source-excerpt-page");
  assert.ok(r.includes("var(--paper)") && r.includes("var(--ink)"));
});
// The font used to load from Google Fonts via index.html; it is self-hosted now (no external request).
test("r3_ac12_font_loaded", () =>
  assert.match(css, /@font-face\s*\{\s*font-family:\s*"Source Serif 4";\s*src:\s*url\("\.\/assets\/fonts\/source-serif-4-latin-wght-normal\.woff2"\)/));
// The card is light paper on the black page, so its mark uses the paper's own amber.
test("r3_paper_mark_visible_in_dark", () => {
  const r = rule(".source-excerpt-page");
  assert.match(r, /--await:\s*var\(--paper-mark\)/);
  assert.match(r, /--await-edge:\s*var\(--paper-mark-edge\)/);
  assert.equal(root.get("--paper-mark"), "#f6ecd6");
  assert.equal(root.get("--paper-mark-edge"), "#85601a");
});

// Night Desk release 4 rows r4_ac10–r4_ac11c and r4_waiting_link_wraps (card icon box, footer, waiting
// link, stats) were retired by docs/superpowers/specs/2026-11-15-start-page-simplified-design.md (Supersedes).
