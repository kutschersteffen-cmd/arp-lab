import { flowHref } from "./argusFlow.ts";
import { valueLabel } from "./fieldValue.ts";
import type { ArgusDraft, ReviewItem, RunManifest } from "../types";

// The Argus start page (#/argus), derived from /api/runs and /api/review/items.

export type ArgusStatus = "Draft" | "Running" | "Needs you" | "Stopped" | "Failed" | "Finished";
export type ArgusStep = 1 | 2 | 3 | 4 | 5;

export interface ArgusRow {
  runId: string;
  label: string;
  companies: number;
  step: ArgusStep;
  status: ArgusStatus;
  startedBy: string | null;
  starterName: string | null;
  createdAt: string;
  openHref: string;
  /** The flow this row belongs to, when it has one. */
  flowId?: string | undefined;
  /** How the flow got its first companies: Saved universe, Upload, Research Desk or Typed. */
  startedFrom: string;
  /** The settings profile the run was started with; "Standard" when none is recorded. */
  settings: string;
  /** A draft's first companies, since every draft is labelled "New extraction". */
  names?: string;
}

/** The first two names and how many more: "Apple, Microsoft +13". */
export const companiesSummary = (names: string[]) => names.slice(0, 2).join(", ") + (names.length > 2 ? ` +${names.length - 2}` : "");

/** The line above the Runs table while a Process tile is pressed. */
export const filterLine = (step: number | null) => (step === null ? null : `Showing step ${step} ${STEPS[step - 1]} only.`);

export const ARGUS_RUN_TYPES = ["extraction", "transition_plan"];
export const STEPS = ["Companies", "Documents", "Fields and settings", "Extract", "Review"];

const LABELS: Record<string, string> = { transition_plan: "Transition Plan" };

/** A run's name: the schema and version of an extraction, "Transition Plan", else the start of its id. */
export function label(r: Pick<RunManifest, "run_id" | "run_type" | "params">): string {
  if (r.run_type !== "extraction") return LABELS[r.run_type] ?? r.run_id.slice(0, 8);
  const name = typeof r.params?.schema_name === "string" ? r.params.schema_name : "Extraction";
  const version = /:v(\d+)$/.exec(String(r.params?.schema_version ?? ""))?.[1];
  return version ? `${name} v${version}` : name;
}

function stepAndStatus(r: RunManifest, open: Set<string>): [ArgusStep, ArgusStatus] {
  if (r.status === "completed" || r.status === "partially_completed") return [5, open.has(r.run_id) ? "Needs you" : "Finished"];
  if (r.status === "cancelled") return [4, "Stopped"];
  if (r.status === "failed") return [4, "Failed"];
  return [4, "Running"];
}

/** Argus runs and draft flows, newest first. A finished run needs you while any of its review items is still open. */
export function argusRows(runs: RunManifest[], items: ReviewItem[], flows: ArgusDraft[] = []): ArgusRow[] {
  const open = new Set(items.map((i) => i.run_id));
  const flowOf = new Map(flows.filter((f) => f.run_id).map((f) => [f.run_id as string, f.flow_id]));
  const startedOf = new Map(flows.filter((f) => f.run_id).map((f) => [f.run_id as string, f.started_from]));
  // a draft is listed once it has a company: "Start new extraction" and old links store a flow on every click or visit
  const drafts: ArgusRow[] = flows.filter((f) => !f.run_id && f.companies.length > 0).map((f) => ({
    runId: f.flow_id,
    label: "New extraction",
    companies: f.companies.length,
    step: f.step as ArgusStep,
    status: "Draft",
    startedBy: f.started_by,
    starterName: f.started_by_name,
    createdAt: f.created_at,
    openHref: flowHref(f.flow_id, f.step),
    flowId: f.flow_id,
    startedFrom: f.started_from,
    settings: "Standard",
    names: companiesSummary(f.companies.map((c) => c.name)),
  }));
  return runs
    .filter((r) => ARGUS_RUN_TYPES.includes(r.run_type))
    .map((r): ArgusRow => {
      const [step, status] = stepAndStatus(r, open);
      const starter = typeof r.params?.started_by === "string" ? r.params.started_by : null;
      return {
        runId: r.run_id,
        label: label(r),
        companies: r.company_count,
        step,
        status,
        startedBy: starter,
        starterName: typeof r.params?.started_by_name === "string" ? r.params.started_by_name : starter,
        createdAt: r.created_at,
        flowId: flowOf.get(r.run_id),
        startedFrom: startedOf.get(r.run_id) ?? "Typed",
        settings: typeof r.params?.settings_profile === "string" ? r.params.settings_profile : "Standard",
        // a run started outside Argus flows has no flow page: its review, else its Run History row
        openHref: flowOf.has(r.run_id)
          ? flowHref(flowOf.get(r.run_id)!, step)
          : step === 5 ? `#/review/${r.run_type}/${encodeURIComponent(r.run_id)}` : `#/history/${encodeURIComponent(r.run_id)}`,
      };
    })
    .concat(drafts)
    .sort((a, b) => b.createdAt.localeCompare(a.createdAt));
}

/** `mineOf` is the signed-in user's id when Only mine is on; runs with no recorded starter are then hidden. */
export function filterRows(rows: ArgusRow[], f: { step: number | null; mineOf: string | null }): ArgusRow[] {
  return rows.filter((r) => (f.step === null || r.step === f.step) && (f.mineOf === null || r.startedBy === f.mineOf));
}

const ownItems = (rows: ArgusRow[], items: ReviewItem[]) => {
  const ids = new Set(rows.map((r) => r.runId));
  return items.filter((i) => ids.has(i.run_id));
};

/** Open items of these rows only (other workspaces' items are never counted); empty groups are left out. */
export function waiting(rows: ArgusRow[], items: ReviewItem[]): { total: number; groups: { label: string; count: number }[] } {
  const own = ownItems(rows, items);
  const docs = own.filter((i) => i.kind === "quarantined_document").length;
  const conflicts = own.filter((i) => i.kind === "conflict").length;
  const groups = [
    { label: "Conflicts", count: conflicts },
    { label: "Values to review", count: own.length - docs - conflicts },
    { label: "Documents to check", count: docs },
    { label: "Errors", count: rows.filter((r) => r.status === "Failed").length },
  ].filter((g) => g.count > 0);
  return { total: groups.reduce((n, g) => n + g.count, 0), groups };
}

/** The five Process tiles: runs per step, and what waits there. */
export function tiles(rows: ArgusRow[], items: ReviewItem[]): { step: number; label: string; count: number; needs: string | null; tone: "await" | "failed" | null }[] {
  return STEPS.map((name, i) => {
    const step = i + 1;
    const here = rows.filter((r) => r.step === step);
    const values = step === 5 ? ownItems(here, items).length : 0;
    const failed = step === 4 ? here.filter((r) => r.status === "Failed").length : 0;
    const needs = values ? `${values} values need you` : failed ? `${failed} failed` : null;
    // Values wait on a person (amber); failures are status, shown in the failed colour.
    return { step, label: name, count: here.length, needs, tone: values ? "await" : failed ? "failed" : null };
  });
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** How long ago: "12 min ago" under an hour, "3 h ago" under a day, else "29 Nov". */
export function agoText(iso: string, now: Date): string {
  const then = new Date(iso);
  const minutes = Math.max(0, Math.floor((now.getTime() - then.getTime()) / 60000));
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`;
  return `${then.getDate()} ${MONTHS[then.getMonth()]}`;
}

/** The Research Desk card's last line, from the chat list (any order). */
export function deskLine(chats: { title: string; updated_at: string }[], now: Date): string {
  const last = [...chats].sort((a, b) => b.updated_at.localeCompare(a.updated_at))[0];
  return last ? `Last question: ${last.title} · ${agoText(last.updated_at, now)}` : "No questions yet.";
}

/** The "Extract and score" card: the newest finished run (step 5) and what waits in it; null when none finished. */
export function extractCard(rows: ArgusRow[], items: ReviewItem[]): { label: string; line: string; waiting: number; href: string } | null {
  const run = rows.filter((r) => r.step === 5).sort((a, b) => b.createdAt.localeCompare(a.createdAt))[0];
  if (!run) return null;
  const waiting = items.filter((i) => i.run_id === run.runId).length;
  const base = `${run.label} · ${run.companies} ${run.companies === 1 ? "company" : "companies"}`;
  return { label: run.label, line: waiting ? `${base} · ${waiting} values wait for you` : base, waiting, href: run.openHref };
}

/** The reason an open item waits, in the words of the overview list. */
export const reasonLabel = (kind: string) => (kind === "conflict" ? "Conflict" : kind === "quarantined_document" ? "Document check" : "Awaiting review");

export interface NeedsYouRow { key: string; field: string; company: string; value: string; reason: string; href: string }

/** The first `limit` open items of these runs, in the server's order, and how many there are in all. */
export function needsYouList(rows: ArgusRow[], items: ReviewItem[], limit = 4): { shown: NeedsYouRow[]; total: number } {
  const flowOf = new Map(rows.map((r) => [r.runId, r.flowId]));
  const own = ownItems(rows, items);
  const shown = own.slice(0, limit).map((i): NeedsYouRow => {
    const p = i.payload as { name?: string; field?: { field_name?: string; value?: unknown; value_state?: string; unit?: string | null } };
    const f = p.field;
    const flow = flowOf.get(i.run_id);
    return {
      key: `${i.run_id}/${i.item_key}`,
      field: f?.field_name ?? i.item_key,
      company: p.name ?? "",
      value: f && f.value != null ? valueLabel({ value: f.value as never, value_state: f.value_state as never, unit: f.unit ?? null }) : "—",
      reason: reasonLabel(i.kind),
      href: flow ? `#/argus/${flow}/5/${encodeURIComponent(i.item_key)}` : `#/review/${i.run_type}/${encodeURIComponent(i.run_id)}`,
    };
  });
  return { shown, total: own.length };
}
