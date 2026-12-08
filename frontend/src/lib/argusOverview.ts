import { settingsHref } from "./argusFlow.ts";
import { companiesSummary, label } from "./argusStart.ts";
import type { ArgusDraft, ReviewItem } from "../types";

// The Argus Overview's run list (spec app-layout-linear, slice 3): the rows of `GET /api/argus/runs`, the drafts of
// `GET /api/argus/flows` and the schedules of `GET /api/argus/schedules`, in five groups.

export type ListStatus = "open" | "running" | "interrupted" | "review" | "completed";

/** One entry of `GET /api/argus/runs`: a run, or a batch with its sub-runs as `children`. */
export interface ListedRun {
  run_id?: string | null;
  batch_id?: string | null;
  status: string;
  created_at: string;
  schema_name: string | null;
  company_count: number;
  completed_count: number;
  failed_count: number;
  review_count: number;
  children?: ListedRun[];
}

export interface Schedule { schedule_id: string; name: string; schedule: string; enabled: boolean; next_run_at: string | null; last_run_id: string | null }

export type GroupId = "running" | "needs" | "drafts" | "planned" | "completed";
export const GROUPS: { id: GroupId; title: string; pill: string }[] = [
  { id: "running", title: "Running", pill: "Running" },
  { id: "needs", title: "Needs you", pill: "Needs you" },
  { id: "drafts", title: "Drafts", pill: "Drafts" },
  { id: "planned", title: "Planned", pill: "Planned" },
  { id: "completed", title: "Completed", pill: "Completed" },
];

type RowAction =
  | { kind: "resume"; runIds: string[] }
  | { kind: "review"; count: number; href: string }
  | { kind: "setup"; href: string }
  | { kind: "date"; text: string };

export interface OverviewRow {
  key: string;
  group: GroupId;
  /** The run, batch, flow or schedule id, in mono. */
  id: string;
  line: string;
  /** Percent done, or null where a row has no bar (drafts and planned runs). */
  percent: number | null;
  running: boolean;
  action: RowAction;
  /** Lower-case text the Filter box searches. */
  search: string;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "6 Dec". */
export const shortDate = (iso: string): string => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : `${d.getDate()} ${MONTHS[d.getMonth()]}`;
};

/** A row's status as the list names it; a value that is already mapped passes through. */
export function listStatus(status: string, reviewCount: number): ListStatus {
  if (status === "pending") return "open";
  if (status === "failed" || status === "cancelled" || status === "partially_completed") return "interrupted";
  if (status === "completed") return reviewCount > 0 ? "review" : "completed";
  return status as ListStatus;
}

const GROUP_OF: Record<ListStatus, GroupId> = { open: "running", running: "running", interrupted: "needs", review: "needs", completed: "completed" };

export const percentOf = (done: number, failed: number, companies: number) => (companies > 0 ? Math.floor((100 * (done + failed)) / companies) : 0);

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function runRow(r: ListedRun): OverviewRow {
  const status = listStatus(r.status, r.review_count);
  const batch = r.children !== undefined;
  const id = (batch ? r.batch_id : r.run_id) ?? "";
  const name = batch
    ? plural(r.children?.length ?? 0, "run", "runs")
    : `${label({ run_id: id, run_type: "extraction", params: { schema_name: r.schema_name } })} · ${plural(r.company_count, "company", "companies")}`;
  const interrupted = (batch ? r.children ?? [] : [r]).filter((c) => listStatus(c.status, c.review_count) === "interrupted");
  const action: RowAction =
    status === "interrupted" ? { kind: "resume", runIds: interrupted.map((c) => c.run_id ?? "") }
    // a batch is no run of its own: its values are reviewed in the whole queue
    : status === "review" ? { kind: "review", count: r.review_count, href: batch ? "#/argus/review" : `#/argus/review/${encodeURIComponent(id)}` }
    : { kind: "date", text: shortDate(r.created_at) };
  return {
    key: id, group: GROUP_OF[status], id, line: name, percent: percentOf(r.completed_count, r.failed_count, r.company_count),
    running: status === "running" || status === "open", action,
    search: [id, name, ...(r.children ?? []).map((c) => c.run_id ?? "")].join(" ").toLowerCase(),
  };
}

function draftRow(f: ArgusDraft): OverviewRow {
  const names = companiesSummary(f.companies.map((c) => c.name));
  return {
    key: f.flow_id, group: "drafts", id: f.flow_id, line: names, percent: null, running: false,
    action: { kind: "setup", href: settingsHref(f.flow_id) }, search: `${f.flow_id} ${names} new extraction`.toLowerCase(),
  };
}

function plannedRow(s: Schedule): OverviewRow {
  const next = s.enabled && s.next_run_at ? `next ${shortDate(s.next_run_at)}` : "off";
  return {
    key: s.schedule_id, group: "planned", id: s.schedule_id, line: `${s.name} · ${s.schedule} · ${next}`, percent: null, running: false,
    action: { kind: "date", text: s.next_run_at ? shortDate(s.next_run_at) : "—" }, search: `${s.schedule_id} ${s.name}`.toLowerCase(),
  };
}

/** Every row of the Overview, in the order the groups list them: runs and batches newest first, drafts newest first, schedules by next run. */
export function overviewRows(runs: ListedRun[], flows: ArgusDraft[], schedules: Schedule[]): OverviewRow[] {
  const byNewest = <T extends { created_at: string }>(xs: T[]) => [...xs].sort((a, b) => b.created_at.localeCompare(a.created_at));
  const drafts = byNewest(flows.filter((f) => !f.run_id && f.companies.length > 0));
  const planned = [...schedules].sort((a, b) => (a.next_run_at ?? "￿").localeCompare(b.next_run_at ?? "￿"));
  return [...runs.map(runRow), ...drafts.map(draftRow), ...planned.map(plannedRow)];
}

/** The rows of one group (or all), those matching the Filter text. */
export const visibleRows = (rows: OverviewRow[], group: GroupId | null, filter: string): OverviewRow[] => {
  const q = filter.trim().toLowerCase();
  return rows.filter((r) => (group === null || r.group === group) && (!q || r.search.includes(q)));
};

/** The head pill: `<a> runs active · <b> values need you · <c> stopped`; parts that are zero are left out, null when nothing is left. */
export function headPill(active: number, needYou: number, stopped: number): string | null {
  const parts = [active && `${active} runs active`, needYou && `${needYou} values need you`, stopped && `${stopped} stopped`].filter(Boolean);
  return parts.length ? parts.join(" · ") : null;
}

/** The oldest open Argus item: oldest run first (a run unknown to the list last), then `item_key`. */
export function oldestItem(items: ReviewItem[], runTypes: readonly string[], createdAt: Map<string, string>): ReviewItem | null {
  const own = items.filter((i) => runTypes.includes(i.run_type));
  const at = (i: ReviewItem) => createdAt.get(i.run_id) ?? "￿";
  return own.sort((a, b) => at(a).localeCompare(at(b)) || a.item_key.localeCompare(b.item_key))[0] ?? null;
}
