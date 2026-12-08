// Theme Radar helpers (spec theme-radar-screen): filters, words and chart layout.
import { test } from "node:test";
import assert from "node:assert/strict";
import { filterThemes, flagLine, layoutMomentumMap, layoutRadar, niceScale, sourceMixText, statusGroup, statusLabel, topThemes, type StatusGroup } from "../src/lib/radar.ts";
import type { RadarFlag, RadarTheme } from "../src/types.ts";

const theme = (id: string, over: Partial<RadarTheme>): RadarTheme => ({
  radar_id: id, label: `Theme ${id}`, flag: "steady", burst: 0, share: 0.1, baseline_share: 0.1, first_period: "p1", last_period: "p2", status: "none",
  candidate: null, source_mix: {}, company_count: 3, labels: [], history: [{ period: "p1", mention_count: 5, share: 0.1, burst: 0 }, { period: "p2", mention_count: 6, share: 0.1, burst: 0 }], ...over,
});

test("candidate and under_review both read To review", () => {
  assert.equal(statusGroup("candidate"), "review");
  assert.equal(statusGroup("under_review"), "review");
  assert.equal(statusLabel("under_review"), "To review");
  assert.equal(statusLabel("promoted"), "Already a theme");
});

test("filters combine with OR inside a group and AND across groups", () => {
  const all = [theme("a", { flag: "rising", status: "candidate" }), theme("b", { flag: "cooling", status: "rejected" }), theme("c", { flag: "rising", status: "rejected" })];
  const ids = (f: RadarFlag[], s: StatusGroup[]) => filterThemes(all, new Set(f), new Set(s)).map((t) => t.radar_id);
  assert.deepEqual(ids([], []), ["a", "b", "c"]);
  assert.deepEqual(ids(["rising", "cooling"], []), ["a", "b", "c"]);
  assert.deepEqual(ids(["rising"], ["rejected"]), ["c"]);
  assert.deepEqual(ids(["rising"], ["review", "rejected"]), ["a", "c"]);
});

test("source mix lists the non-zero counts in key order", () => {
  assert.equal(sourceMixText({ jobs: 0, regulators: 4, news: 10, filings: 6, research: 0 }), "news 10 · filings 6 · regulators 4");
});

test("the flag line names the burst and the shares; a new theme says it has no growth rate yet", () => {
  assert.equal(flagLine(theme("a", { flag: "accelerating", burst: 73.6362, share: 0.2, baseline_share: 0.05 })), "Accelerating · burst 73.6 · share 20.0% vs 5.0% baseline");
  assert.equal(flagLine(theme("a", { flag: "new" })), "New this scan: no growth rate until its second scan.");
});

test("axis maxima round up to 1, 2 or 5 times a power of ten", () => {
  assert.deepEqual(niceScale(73.6), { max: 80, step: 20 });
  assert.deepEqual(niceScale(10), { max: 10, step: 2 });
  assert.deepEqual(niceScale(210), { max: 250, step: 50 });
});

test("no two labels overlap and every dot stays inside the plot", () => {
  const crowd = Array.from({ length: 12 }, (_, i) => theme(`t${i}`, {
    label: `A fairly long theme name ${i}`, burst: (i % 4) * 2.5, history: [{ period: "p1", mention_count: 20 + (i % 3) * 3, share: 0.1, burst: 0 }, { period: "p2", mention_count: 20 + (i % 3) * 3, share: 0.1, burst: (i % 4) * 2.5 }],
  }));
  const layout = layoutRadar(crowd, 250);
  const boxes = layout.dots.filter((d) => d.text).map((d) => {
    const w = d.label.length * 6.3;
    const x0 = d.text!.anchor === "start" ? d.text!.x : d.text!.anchor === "end" ? d.text!.x - w : d.text!.x - w / 2;
    return { x0, x1: x0 + w, y0: d.text!.y - 11, y1: d.text!.y + 2 };
  });
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const a = boxes[i], b = boxes[j];
    assert.ok(a.x1 <= b.x0 || b.x1 <= a.x0 || a.y1 <= b.y0 || b.y1 <= a.y0, `labels ${i} and ${j} overlap`);
  }
  for (const d of layout.dots) assert.ok(d.x >= layout.plot.left && d.x <= layout.plot.right && d.y >= layout.plot.top && d.y <= layout.plot.bottom);
});

test("a tail needs two scans with mentions and ends at its dot", () => {
  const one = layoutRadar([theme("a", { history: [{ period: "p1", mention_count: 0, share: 0, burst: 0 }, { period: "p2", mention_count: 5, share: 0.1, burst: 2 }] })], 250);
  assert.equal(one.dots[0].tail, null);
  const two = layoutRadar([theme("a", { burst: 2, history: [{ period: "p1", mention_count: 4, share: 0.1, burst: 0 }, { period: "p2", mention_count: 6, share: 0.1, burst: 2 }] })], 250);
  const last = two.dots[0].tail!.split(" ").pop()!.split(",").map(Number);
  assert.deepEqual([Math.round(last[0]), Math.round(last[1])], [Math.round(two.dots[0].x), Math.round(two.dots[0].y)]);
});

test("the Overview picks the newest finished theme run", async () => {
  const { latestThemeRun, exposureCounts } = await import("../src/lib/radar.ts");
  const r = (run_id: string, over: object = {}) => ({ run_id, run_type: "theme", status: "completed", created_at: `2026-11-0${run_id}T00:00:00Z`, params: {}, ...over });
  assert.equal(latestThemeRun([r("1"), r("3", { status: "running" }), r("2"), r("4", { params: { trial: true } }), r("5", { run_type: "extraction" })])!.run_id, "2");
  assert.equal(latestThemeRun(null), null);
  assert.deepEqual(exposureCounts([{ tier: "out", needs_check: true }, { tier: "pure_play", needs_check: false }]), { screened: 2, exposed: 1, needsCheck: 1 });
});

const withMentions = (id: string, burst: number, mentions: number) => theme(id, { burst, history: [{ period: "p1", mention_count: 0, share: 0, burst: 0 }, { period: "p2", mention_count: mentions, share: 0.1, burst }] });

test("topThemes ranks by burst, then by mentions in the latest scan, then by id", () => {
  const all = [withMentions("low", 1, 40), withMentions("b", 9, 5), withMentions("a", 9, 5), withMentions("many", 9, 30), withMentions("top", 12, 1)];
  assert.deepEqual(topThemes(all, 4).map((t) => t.radar_id), ["top", "many", "a", "b"]);
  assert.equal(topThemes(all).length, 5);
});

test("the momentum map numbers the ten strongest, draws them last and splits its zones at burst 8 and the median mentions", () => {
  const all = Array.from({ length: 12 }, (_, i) => withMentions(`t${i}`, i + 1, 5 + i));
  const map = layoutMomentumMap(all);
  assert.deepEqual(map.dots.filter((d) => d.rank).map((d) => d.rank), [10, 9, 8, 7, 6, 5, 4, 3, 2, 1]);
  assert.equal(map.dots.filter((d) => d.rank === null).length, 2);
  assert.equal(map.dots[map.dots.length - 1].id, "t11");
  assert.deepEqual(map.split, { burst: 8, mentions: 11 });
  const [sharp, hot, noise, established] = map.zones;
  assert.equal(hot.x, sharp.x + sharp.w);
  assert.equal(noise.y, sharp.y + sharp.h);
  assert.equal(established.label, "Established");
  for (const d of map.dots) assert.ok(d.x >= map.plot.left && d.x <= map.plot.right && d.y >= map.plot.top && d.y <= map.plot.bottom);
  assert.deepEqual(layoutMomentumMap([]).dots, []);
});

test("numbered dots with identical values do not cover each other, and stay inside the plot", () => {
  const same = Array.from({ length: 5 }, (_, i) => withMentions(`s${i}`, 7.6, 10));
  const edge = [withMentions("hi", 40, 30), withMentions("hi2", 40, 30)];
  for (const themes of [same, edge, [...same, ...edge]]) {
    const map = layoutMomentumMap(themes);
    const ranked = map.dots.filter((d) => d.rank);
    for (let i = 0; i < ranked.length; i++) {
      for (let j = i + 1; j < ranked.length; j++) assert.ok(Math.hypot(ranked[i].x - ranked[j].x, ranked[i].y - ranked[j].y) >= 18, `dots ${i} and ${j} overlap`);
    }
    for (const d of ranked) assert.ok(d.x >= map.plot.left && d.x <= map.plot.right && d.y >= map.plot.top && d.y <= map.plot.bottom);
  }
});
