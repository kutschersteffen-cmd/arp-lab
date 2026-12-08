// Tech-look quick fixes F1-F13 (design review, 2026-11-29): the pure parts and the stylesheet's new rules.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { titleWithoutCategory } from "../src/lib/triageTitle.ts";
import { stewardActivityWord } from "../src/lib/workspaceCard.ts";
import { dateText, when } from "../src/lib/runs.ts";
import { docTypeLabel } from "../src/lib/argusFlow.ts";

const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8");

test("F4: the title loses the category the chip already shows", () => {
  assert.equal(titleWithoutCategory("VOICE L3 validation: RWE named 2030", "VOICE L3+ validation"), "RWE named 2030");
  assert.equal(titleWithoutCategory("Advocacy outreach: Draft letter", "E6 advocacy outreach"), "Draft letter");
  assert.equal(titleWithoutCategory("Broken commitment: Disclose baseline", "Broken commitment"), "Disclose baseline");
  assert.equal(titleWithoutCategory("RWE: coal exit", "Broken commitment"), "RWE: coal exit"); // a prefix that is not the category stays
  assert.equal(titleWithoutCategory("Broken commitment:", "Broken commitment"), "Broken commitment:"); // nothing left: keep it whole
});

test("F9: StewardIQ's status counts its triage items and engagements", () => {
  assert.equal(stewardActivityWord(4, 3), "4 items to ratify · 3 engagements");
  assert.equal(stewardActivityWord(1, 1), "1 item to ratify · 1 engagement");
  assert.equal(stewardActivityWord(0, 2), "2 engagements");
  assert.equal(stewardActivityWord(null, null), null);
  assert.equal(stewardActivityWord(0, 0), null);
});

test("F11: one date format", () => {
  assert.equal(dateText(new Date(2026, 10, 29, 21, 59)), "29 Nov 2026");
  assert.equal(when(new Date(2026, 10, 29, 9, 5).toISOString()), "29 Nov 2026, 09:05");
  assert.equal(dateText("not a date"), "not a date");
});

test("F12: a 10-K code reads as an annual report", () => assert.equal(docTypeLabel("10-K"), "Annual report"));

test("F6: the panel border is lighter than the ground (graphite, 2026-11-30)", () => assert.match(css, /--panel-border: var\(--arp-cardEdge\);/));

test("F7: a press dips the control, and hover lifts wait for a pointer that hovers", () => {
  assert.match(css, /button:active:not\(:disabled\), a\.button-link:active \{ scale: 0\.97; \}/);
  assert.match(css, /@media \(hover: hover\) and \(pointer: fine\) \{ \.hub-card:hover \{ transform: translateY\(-3px\); \} \}/);
  assert.match(css, /transform var\(--dur\) var\(--ease-out\)/);
  assert.match(css, /@media \(prefers-reduced-motion: reduce\) \{ button, a\.button-link \{ transition-property: background, border-color, color; \}/);
});

test("F2: no amber wash on a waiting Argus row", () => assert.doesNotMatch(css, /\.argus-row-await > \*/));

test("F5: the start page's orb is capped at 320px", () => assert.match(css, /min\(100cqw, 100cqh, 320px\)/));

test("F2/F13: the new status dots are square markers, as the design system says", () => {
  for (const sel of [".review-controls .proposed-tag::before", ".status-dot::before"]) {
    const i = css.indexOf(`${sel} {`);
    assert.ok(i >= 0, sel);
    assert.doesNotMatch(css.slice(i, css.indexOf("}", i)), /border-radius/);
  }
});

test("F3: a flow that fades at an edge draws its focus ring inside the box", () =>
  assert.match(css, /\.hub-flow:is\(\[data-more-start\], \[data-more-end\]\):focus-visible \{ outline-offset: -2px; \}/));
