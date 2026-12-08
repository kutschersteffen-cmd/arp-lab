import test from "node:test";
import assert from "node:assert/strict";
import { composerRequest, presentChip, threadRows } from "../src/lib/agent.ts";
import {
  attachKind, datasetLine, defaultPresentTab, findingGroups, findingSlide, fixPrompt, imageName, presentTurnKind, tokensLine,
} from "../src/lib/present.ts";
import type { Finding, PresentationRow } from "../src/types.ts";

test("a Present thread's chip names its report's status as a person reads it (AC-1, AC-2)", () => {
  assert.equal(presentChip("pending"), "gathering");
  assert.equal(presentChip("planning"), "gathering");
  assert.equal(presentChip("storyline_ready"), "storyline_ready"); // the Chip shows `storyline ready`
  assert.equal(presentChip("rendering"), "building");
  assert.equal(presentChip("completed"), "ready");
  assert.equal(presentChip("failed"), "failed");
});

test("Present threads join the rail, newest first by updated_at", () => {
  const row = (id: string, at: string, status: string) => ({ report_id: id, title: `T ${id}`, status, updated_at: at }) as PresentationRow;
  const rows = threadRows([], [], [], [], [row("r1", "2026-11-29T01:00:00Z", "completed"), row("r2", "2026-11-29T02:00:00Z", "pending")]);
  assert.deepEqual(rows.map((r) => [r.kind, r.id, r.title, r.status]), [
    ["presentation", "r2", "T r2", "gathering"], ["presentation", "r1", "T r1", "ready"],
  ]);
});

test("Present mode sends the brief as the prompt", () => {
  assert.deepEqual(composerRequest("Present", "Q3 climate update", null), { path: "/api/agent/presentations", body: { prompt: "Q3 climate update" } });
});

test("the thread header reads input plus output tokens with thousands separators (AC-24b)", () => {
  assert.equal(tokensLine({ input_tokens: 1100, output_tokens: 220 }), "1,320 tokens");
  assert.equal(tokensLine({ input_tokens: 0, output_tokens: 0 }), "0 tokens");
});

test("a chat turn goes to the storyline while it waits for review, to the deck once built", () => {
  assert.equal(presentTurnKind({ status: "storyline_ready", has_deck: false }), "storyline");
  assert.equal(presentTurnKind({ status: "completed", has_deck: true }), "deck");
  assert.equal(presentTurnKind({ status: "planning", has_deck: false }), null);
  assert.equal(defaultPresentTab({ has_deck: false }), "storyline");
  assert.equal(defaultPresentTab({ has_deck: true }), "deck");
  assert.equal(defaultPresentTab(null), "storyline");
});

test("findings group by stage and count slides from 1 (AC-22, AC-23)", () => {
  const f = (stage: Finding["stage"], slide: number): Finding => ({ stage, slide, rule: "exclamation", message: "No exclamation marks" });
  const groups = findingGroups([f("qa", 0), f("lint", 1), f("data", 2), f("lint", 3)]);
  assert.deepEqual(groups.map((g) => [g.stage, g.items.length]), [["data", 1], ["lint", 2], ["qa", 1]]);
  assert.equal(findingSlide(f("lint", 1)), "Slide 2");
  assert.equal(fixPrompt(f("lint", 1)), "Fix slide 2: No exclamation marks");
});

test("Sources lines and attachments", () => {
  assert.equal(datasetLine({ name: "d1", rows: 2 }), "d1 (2 rows)");
  assert.equal(attachKind("Q3.CSV"), "dataset");
  assert.equal(attachKind("book.xlsx"), "dataset");
  assert.equal(attachKind("logo.jpeg"), "image");
  assert.equal(attachKind("notes.txt"), null);
  assert.equal(imageName("My Logo (v2).PNG"), "my-logo-v2-");
  assert.equal(imageName("__.png"), "image");
  assert.equal(imageName(`${"a".repeat(40)}.png`).length, 32);
});
