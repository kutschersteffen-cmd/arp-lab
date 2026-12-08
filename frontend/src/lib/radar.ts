// Theme Radar helpers (spec theme-radar-screen): the words, the filters and the chart geometry. Pure, so tests can reach them.
import type { RadarFlag, RadarStatus, RadarTheme } from "../types";

export const FLAGS: { id: RadarFlag; label: string }[] = [
  { id: "accelerating", label: "Accelerating" },
  { id: "rising", label: "Rising" },
  { id: "new", label: "New this scan" },
  { id: "steady", label: "Steady" },
  { id: "cooling", label: "Cooling" },
];

/** The status filter folds candidate and under_review into "To review". */
export type StatusGroup = "review" | "promoted" | "rejected" | "disconfirmed" | "none";
export const STATUSES: { id: StatusGroup; label: string }[] = [
  { id: "review", label: "To review" },
  { id: "promoted", label: "Already a theme" },
  { id: "rejected", label: "Rejected" },
  { id: "disconfirmed", label: "Disconfirmed" },
  { id: "none", label: "Not a candidate" },
];

export const flagLabel = (f: RadarFlag): string => FLAGS.find((x) => x.id === f)!.label;
export const statusGroup = (s: RadarStatus): StatusGroup => (s === "candidate" || s === "under_review" ? "review" : s);
export const statusLabel = (s: RadarStatus): string => STATUSES.find((x) => x.id === statusGroup(s))!.label;

/** Pressed buttons of one group combine with OR, the two groups with AND; a group with nothing pressed does not filter. */
export function filterThemes(themes: RadarTheme[], flags: Set<RadarFlag>, statuses: Set<StatusGroup>): RadarTheme[] {
  return themes.filter((t) => (flags.size === 0 || flags.has(t.flag)) && (statuses.size === 0 || statuses.has(statusGroup(t.status))));
}

export function countBy<K extends string>(themes: RadarTheme[], key: (t: RadarTheme) => K): Record<K, number> {
  const counts = {} as Record<K, number>;
  for (const t of themes) counts[key(t)] = (counts[key(t)] ?? 0) + 1;
  return counts;
}

const SOURCE_ORDER = ["news", "filings", "regulators", "research", "jobs"];
/** "news 10 · filings 6": the non-zero source counts in the API's key order. */
export const sourceMixText = (mix: Record<string, number>): string =>
  SOURCE_ORDER.filter((k) => (mix[k] ?? 0) > 0).map((k) => `${k} ${mix[k]}`).join(" · ");

export const historyText = (t: RadarTheme): string => t.history.map((h) => h.mention_count).join(" · ");
export const one = (n: number): string => n.toFixed(1);
export const percent = (share: number): string => `${(share * 100).toFixed(1)}%`;

/** The flag line of the side panel. */
export function flagLine(t: RadarTheme): string {
  if (t.flag === "new") return "New this scan: no growth rate until its second scan.";
  return `${flagLabel(t.flag)} · burst ${one(t.burst)} · share ${percent(t.share)} vs ${percent(t.baseline_share)} baseline`;
}

// --- chart geometry ---

const CHART_W = 860;
const M = { left: 54, right: 28, top: 14, bottom: 38 };
const PAD = 22; // inside the axes, so a dot at 0 does not sit on a line
const THRESHOLDS = [
  { id: "accelerating", at: 8 },
  { id: "rising", at: 3 },
] as const;

/** A rounded-up axis maximum and the step between ticks: 1, 2 or 5 times a power of ten. */
export function niceScale(max: number, ticks = 5): { max: number; step: number } {
  const raw = Math.max(max, 1) / ticks;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = ([1, 2, 5, 10].find((m) => m * pow >= raw) ?? 10) * pow;
  return { max: Math.ceil(max / step) * step, step };
}

interface Dot {
  id: string;
  label: string;
  flag: RadarFlag;
  x: number;
  y: number;
  r: number;
  tail: string | null;
  text: { x: number; y: number; anchor: "start" | "end" | "middle" } | null;
}

export interface Layout {
  width: number;
  height: number;
  dots: Dot[];
  xTicks: { v: number; x: number }[];
  yTicks: { v: number; y: number }[];
  lines: { id: string; y: number }[];
  plot: { left: number; right: number; top: number; bottom: number };
}

interface Box { x0: number; y0: number; x1: number; y1: number }
const overlap = (a: Box, b: Box) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
const LABEL_PX = 6.3; // the 11.5px label font, per character
const LABEL_H = 13;

/** Positions every dot, its tail and (where one fits without touching another label or dot) its label.
 */
export function layoutRadar(themes: RadarTheme[], height: number): Layout {
  const plot = { left: M.left, right: CHART_W - M.right, top: M.top, bottom: height - M.bottom };
  const last = (t: RadarTheme) => t.history[t.history.length - 1];
  const points = themes.flatMap((t) => t.history.map((h) => [h.mention_count, h.burst] as const));
  const xs = niceScale(Math.max(10, ...points.map((p) => p[0])));
  const ys = niceScale(Math.max(10, ...points.map((p) => p[1])));
  const px = (v: number) => plot.left + PAD + (v / xs.max) * (plot.right - plot.left - 2 * PAD);
  const py = (v: number) => plot.bottom - PAD - (v / ys.max) * (plot.bottom - plot.top - 2 * PAD);

  const dots: Dot[] = themes.map((t) => {
    const live = t.history.filter((h) => h.mention_count > 0);
    return {
      id: t.radar_id, label: t.label, flag: t.flag,
      x: px(last(t)?.mention_count ?? 0), y: py(t.burst), r: 6 + Math.min(Math.sqrt(t.company_count) * 2.6, 10),
      tail: live.length >= 2 ? live.map((h) => `${px(h.mention_count).toFixed(1)},${py(h.burst).toFixed(1)}`).join(" ") : null,
      text: null,
    };
  });

  // Labels, biggest dot first: right of the dot, else left, above, below; none when every spot is taken.
  const taken: Box[] = dots.map((d) => ({ x0: d.x - d.r, y0: d.y - d.r, x1: d.x + d.r, y1: d.y + d.r }));
  const order = dots.map((_, i) => i).sort((a, b) => dots[b].r - dots[a].r);
  for (const i of order) {
    const d = dots[i];
    const w = d.label.length * LABEL_PX;
    const tries: { box: Box; text: NonNullable<Dot["text"]> }[] = [
      { box: { x0: d.x + d.r + 4, y0: d.y - LABEL_H / 2, x1: d.x + d.r + 4 + w, y1: d.y + LABEL_H / 2 }, text: { x: d.x + d.r + 4, y: d.y + 4, anchor: "start" } },
      { box: { x0: d.x - d.r - 4 - w, y0: d.y - LABEL_H / 2, x1: d.x - d.r - 4, y1: d.y + LABEL_H / 2 }, text: { x: d.x - d.r - 4, y: d.y + 4, anchor: "end" } },
      { box: { x0: d.x - w / 2, y0: d.y - d.r - 4 - LABEL_H, x1: d.x + w / 2, y1: d.y - d.r - 4 }, text: { x: d.x, y: d.y - d.r - 7, anchor: "middle" } },
      { box: { x0: d.x - w / 2, y0: d.y + d.r + 4, x1: d.x + w / 2, y1: d.y + d.r + 4 + LABEL_H }, text: { x: d.x, y: d.y + d.r + 14, anchor: "middle" } },
    ];
    const fit = tries.find(({ box }) =>
      box.x0 >= plot.left && box.x1 <= plot.right + M.right - 4 && box.y0 >= plot.top - 6 && box.y1 <= plot.bottom + 4 &&
      taken.every((t) => !overlap(box, t)));
    if (fit) {
      d.text = fit.text;
      taken.push(fit.box);
    }
  }

  const ticks = (scale: { max: number; step: number }) => Array.from({ length: Math.round(scale.max / scale.step) + 1 }, (_, i) => i * scale.step);
  return {
    width: CHART_W, height, dots, plot,
    xTicks: ticks(xs).map((v) => ({ v, x: px(v) })),
    yTicks: ticks(ys).map((v) => ({ v, y: py(v) })),
    lines: THRESHOLDS.filter((t) => t.at <= ys.max).map((t) => ({ id: t.id, y: py(t.at) })),
  };
}

// --- R&D Lab Overview ---

/** The newest finished company-matching ("theme") run, for the Overview's screened and exposed counts. */
export function latestThemeRun<R extends { run_type: string; status: string; created_at: string; params?: Record<string, unknown> }>(runs: R[] | null): R | null {
  const done = (runs ?? []).filter((r) => r.run_type === "theme" && (r.status === "completed" || r.status === "partially_completed") && r.params?.trial !== true);
  return done.sort((a, b) => b.created_at.localeCompare(a.created_at))[0] ?? null;
}

/** Companies screened, exposed (any tier but "out") and still to check, from a theme run's exposure rows. */
export function exposureCounts(rows: { tier: string; needs_check: boolean }[]): { screened: number; exposed: number; needsCheck: number } {
  return { screened: rows.length, exposed: rows.filter((r) => r.tier !== "out").length, needsCheck: rows.filter((r) => r.needs_check).length };
}

/** The Universe card's numbers (spec rd-lab-target-state D13): the exposure rows split into exposed and excluded, plus the unclear ones. */
export function universeCounts(rows: { tier: string; needs_check: boolean }[]): { screened: number; exposed: number; excluded: number; unclear: number } {
  const { screened, exposed, needsCheck } = exposureCounts(rows);
  return { screened, exposed, excluded: screened - exposed, unclear: needsCheck };
}

// --- R&D Lab Overview: the momentum map (zones) and the top-10 list ---

/** The strongest themes: highest burst first, then most mentions in the latest scan. */
export function topThemes(themes: RadarTheme[], n = 10): RadarTheme[] {
  const latest = (t: RadarTheme) => t.history[t.history.length - 1]?.mention_count ?? 0;
  return [...themes].sort((a, b) => b.burst - a.burst || latest(b) - latest(a) || a.radar_id.localeCompare(b.radar_id)).slice(0, n);
}

export interface MapDot { id: string; label: string; flag: RadarFlag; mentions: number; burst: number; rank: number | null; x: number; y: number }
interface Zone { id: "hot" | "sharp" | "established" | "noise"; label: string; x: number; y: number; w: number; h: number; anchor: "start" | "end" }
export interface MomentumMap {
  width: number; height: number; plot: { left: number; right: number; top: number; bottom: number };
  /** Dots to draw, strongest last so they lie on top. */
  dots: MapDot[];
  xTicks: { v: number; x: number }[]; yTicks: { v: number; y: number }[];
  zones: Zone[];
  /** Where the zones split: burst at the accelerating threshold, mentions at the median of all themes. */
  split: { burst: number; mentions: number };
}

const MAP_W = 760, MAP_H = 400;
const MAP_M = { left: 44, right: 18, top: 14, bottom: 42 };
const MAP_PAD = 16;

const RANKED_R = 9.5;
/** Moves numbered dots that would cover each other a few pixels apart (themes with identical values share one spot). */
function spreadRanked(dots: MapDot[], plot: { left: number; right: number; top: number; bottom: number }): void {
  const ranked = dots.filter((d) => d.rank !== null);
  for (let pass = 0; pass < 40; pass++) {
    let moved = false;
    for (let i = 0; i < ranked.length; i++) {
      for (let j = i + 1; j < ranked.length; j++) {
        const a = ranked[i], b = ranked[j];
        let dx = b.x - a.x, dy = b.y - a.y;
        let d = Math.hypot(dx, dy);
        if (d >= 2 * RANKED_R) continue;
        if (d < 0.01) { dx = 1; dy = 0; d = 1; }
        const push = (2 * RANKED_R - d) / 2 + 0.25;
        a.x -= (dx / d) * push; a.y -= (dy / d) * push;
        b.x += (dx / d) * push; b.y += (dy / d) * push;
        moved = true;
      }
    }
    for (const d of ranked) {
      d.x = Math.min(plot.right - RANKED_R, Math.max(plot.left + RANKED_R, d.x));
      d.y = Math.min(plot.bottom - RANKED_R, Math.max(plot.top + RANKED_R, d.y));
    }
    if (!moved) break;
  }
}

/** The momentum map: mentions in the latest scan against burst, in four named zones, the ten strongest themes numbered. */
export function layoutMomentumMap(themes: RadarTheme[], n = 10): MomentumMap {
  const mentionsOf = (t: RadarTheme) => t.history[t.history.length - 1]?.mention_count ?? 0;
  const top = topThemes(themes, n);
  const xs = niceScale(Math.max(10, ...themes.map(mentionsOf)) + 1);
  const ys = niceScale(Math.max(10, ...themes.map((t) => t.burst)) + 1);
  const plot = { left: MAP_M.left, right: MAP_W - MAP_M.right, top: MAP_M.top, bottom: MAP_H - MAP_M.bottom };
  const px = (v: number) => plot.left + MAP_PAD + (v / xs.max) * (plot.right - plot.left - 2 * MAP_PAD);
  const py = (v: number) => plot.bottom - MAP_PAD - (v / ys.max) * (plot.bottom - plot.top - 2 * MAP_PAD);
  const sorted = themes.map(mentionsOf).sort((a, b) => a - b);
  const mid = sorted.length ? sorted[Math.floor(sorted.length / 2)] : 0;
  const split = { burst: THRESHOLDS[0].at, mentions: mid };
  const sx = px(split.mentions), sy = py(split.burst);
  const ticks = (scale: { max: number; step: number }) => Array.from({ length: Math.round(scale.max / scale.step) + 1 }, (_, i) => i * scale.step);
  const dots = themes.map((t): MapDot => ({
    id: t.radar_id, label: t.label, flag: t.flag, mentions: mentionsOf(t), burst: t.burst,
    rank: top.findIndex((x) => x.radar_id === t.radar_id) + 1 || null, x: px(mentionsOf(t)), y: py(t.burst),
  })).sort((a, b) => (b.rank ?? 99) - (a.rank ?? 99));
  spreadRanked(dots, plot);
  return {
    width: MAP_W, height: MAP_H, plot, dots, split,
    xTicks: ticks(xs).map((v) => ({ v, x: px(v) })), yTicks: ticks(ys).map((v) => ({ v, y: py(v) })),
    zones: [
      { id: "sharp", label: "Sharp but small", x: plot.left, y: plot.top, w: sx - plot.left, h: sy - plot.top, anchor: "start" },
      { id: "hot", label: "Breaking out", x: sx, y: plot.top, w: plot.right - sx, h: sy - plot.top, anchor: "end" },
      { id: "noise", label: "Background noise", x: plot.left, y: sy, w: sx - plot.left, h: plot.bottom - sy, anchor: "start" },
      { id: "established", label: "Established", x: sx, y: sy, w: plot.right - sx, h: plot.bottom - sy, anchor: "end" },
    ],
  };
}
