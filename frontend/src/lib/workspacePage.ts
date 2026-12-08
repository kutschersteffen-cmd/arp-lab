import { ARGUS_RUN_TYPES } from "./argusStart";
import { itemTitle } from "./itemTitle";
import { ITEM_KIND_LABEL } from "./reviewKeys";
import { ACTIVE_STATUSES, dayMonth, runTypeLabel } from "./runs";
import type { Workspace } from "./processes";
import { DONE } from "./workspaceCard";
import type { ReviewItem, ReviewItemKind, RunManifest } from "../types";

// What a workspace page (spec app-layout-linear, slice 4) counts and lists, from the runs and review items of its run types.

const runsOf = (w: Workspace, runs: RunManifest[]): RunManifest[] => runs.filter((r) => w.runTypes.includes(r.run_type));
export const itemsOf = (w: Workspace, items: ReviewItem[]): ReviewItem[] => items.filter((i) => w.runTypes.includes(i.run_type));

const newestFirst = (a: RunManifest, b: RunManifest) => (a.created_at < b.created_at ? 1 : -1);

/** Items oldest first: by the created date of their run, then by key. */
export function oldestFirst(items: ReviewItem[], runs: RunManifest[]): ReviewItem[] {
  const created = new Map(runs.map((r) => [r.run_id, r.created_at]));
  const at = (i: ReviewItem) => created.get(i.run_id) ?? "";
  return [...items].sort((a, b) => (at(a) < at(b) ? -1 : at(a) > at(b) ? 1 : a.item_key < b.item_key ? -1 : a.item_key > b.item_key ? 1 : 0));
}

/** Where an item is decided: its run's own Review for Argus, else the shared queue. */
const itemHref = (i: ReviewItem): string =>
  ARGUS_RUN_TYPES.includes(i.run_type) ? `#/argus/review/${encodeURIComponent(i.run_id)}/${encodeURIComponent(i.item_key)}` : "#/review";

/** The pills over a list of items: `All`, then one per item kind, most items first. */
export function kindPills(items: ReviewItem[]): { kind: ReviewItemKind | null; label: string; count: number }[] {
  const counts = new Map<ReviewItemKind, number>();
  for (const i of items) counts.set(i.kind, (counts.get(i.kind) ?? 0) + 1);
  const kinds = [...counts].sort((a, b) => b[1] - a[1]).map(([kind, count]) => ({ kind, label: ITEM_KIND_LABEL[kind], count }));
  return [{ kind: null, label: "All", count: items.length }, ...kinds];
}

export type KpiId = "needs" | "running" | "month" | "last";
export type KpiRow = { key: string; title: string; note: string; href: string };
export type Kpi = { id: KpiId; label: string; value: string; total: number; rows: KpiRow[]; all: string };

const runRow = (r: RunManifest): KpiRow => ({ key: r.run_id, title: runTypeLabel(r.run_type), note: `${r.status.replace(/_/g, " ")} · ${dayMonth(r.created_at)}`, href: `#/history/${encodeURIComponent(r.run_id)}` });

/** The four pills of a workspace page. `rows` is the three the pressed pill lists, `total` what "Showing 3 of n" counts. */
export function workspaceKpis(w: Workspace, runs: RunManifest[], items: ReviewItem[], now: Date): Kpi[] {
  const mine = runsOf(w, runs).sort(newestFirst);
  const open = oldestFirst(itemsOf(w, items), runs);
  const running = mine.filter((r) => ACTIVE_STATUSES.has(r.status));
  const month = now.toISOString().slice(0, 7);
  const thisMonth = mine.filter((r) => r.created_at.startsWith(month));
  const created = new Map(runs.map((r) => [r.run_id, r.created_at]));
  const itemRow = (i: ReviewItem): KpiRow => ({ key: `${i.run_id}/${i.item_key}`, title: itemTitle(i), note: `${ITEM_KIND_LABEL[i.kind]} · ${created.has(i.run_id) ? dayMonth(created.get(i.run_id)!) : "—"}`, href: itemHref(i) });
  return [
    { id: "needs", label: "Needs you", value: String(open.length), total: open.length, rows: open.slice(0, 3).map(itemRow), all: "#/review" },
    { id: "running", label: "Running", value: String(running.length), total: running.length, rows: running.slice(0, 3).map(runRow), all: "#/history" },
    { id: "month", label: "Runs this month", value: String(thisMonth.length), total: thisMonth.length, rows: thisMonth.slice(0, 3).map(runRow), all: "#/history" },
    { id: "last", label: "Last run", value: mine[0] ? dayMonth(mine[0].created_at) : "—", total: mine.length, rows: mine.slice(0, 3).map(runRow), all: "#/history" },
  ];
}

/** The right column's Activity: runs that are running, runs that failed, and the newest one that finished. */
export function workspaceActivity(w: Workspace, runs: RunManifest[]): { running: RunManifest[]; failed: RunManifest[]; finished: RunManifest | null } {
  const mine = runsOf(w, runs).sort(newestFirst);
  return {
    running: mine.filter((r) => ACTIVE_STATUSES.has(r.status)),
    failed: mine.filter((r) => r.status === "failed"),
    finished: mine.find((r) => DONE.has(r.status)) ?? null,
  };
}

/** How far a run is, in whole percent; null when it has no companies to count. */
export const percentDone = (r: RunManifest): number | null => (r.company_count > 0 ? Math.floor((100 * (r.completed_count + r.failed_count)) / r.company_count) : null);

/** The pill in the head: `4 items need you · 1 step running`. */
export function headPill(needs: number, stepsRunning: number): string {
  const items = `${needs} ${needs === 1 ? "item needs" : "items need"} you`;
  return stepsRunning > 0 ? `${items} · ${stepsRunning} ${stepsRunning === 1 ? "step" : "steps"} running` : items;
}
