import type { ExtractionRecord, ReviewableRunKind, RunManifest } from "../types";

// Shared by the Dashboard and the start page, so a run reads the same in both.
export const ACTIVE_STATUSES = new Set(["running", "pending"]);

// Run types whose flagged items go to the Review Queue.
export const REVIEWABLE_RUN_TYPES: ReadonlySet<string> = new Set<ReviewableRunKind>(["theme", "extraction", "identity", "transition_plan", "transition_barrier_derivation", "discovery"]);

// Run types the backend can resume, and the statuses a resume applies to.
export const RESUMABLE_RUN_TYPES: ReadonlySet<string> = new Set([
  "theme",
  "extraction",
  "identity",
  "discovery",
  "xbrl_fetch",
]);
/** The kind Decision Studio and the process map file a run under: a transition-plan preset run is an extraction run on the preset schema. */
export const decisionRunType = (r: RunManifest): string =>
  r.run_type === "extraction" && r.params?.schema_id === "transition_plan_indicators" ? "transition_plan" : r.run_type;

const RESUMABLE_STATUSES = new Set(["failed", "partially_completed", "cancelled"]);

export const NEEDS_ATTENTION_DAYS = 14;

export const canResumeRun = (runType: string, status: string): boolean =>
  RESUMABLE_RUN_TYPES.has(runType) && RESUMABLE_STATUSES.has(status);

/** Resumable runs that failed or stopped part-way within the last 14 days, in input order. A future updated_at counts as recent. */
export function needsAttentionRuns(runs: RunManifest[], now: Date): RunManifest[] {
  const maxAge = NEEDS_ATTENTION_DAYS * 24 * 3600 * 1000;
  return runs.filter((r) => {
    if (!RESUMABLE_RUN_TYPES.has(r.run_type) || (r.status !== "failed" && r.status !== "partially_completed")) return false;
    const age = now.getTime() - Date.parse(r.updated_at);
    return !Number.isNaN(age) && age <= maxAge;
  });
}

/** Statuses whose Run History row opens a failure-details panel. */
export const hasFailureDetails = (status: string): boolean => status === "failed" || status === "partially_completed";

/** Failed or partially completed runs the backend can resume, in input order. */
export const resumableFailedRuns = (runs: RunManifest[]): RunManifest[] =>
  runs.filter((r) => hasFailureDetails(r.status) && canResumeRun(r.run_type, r.status));

/** The line shown after a "Resume all failed" pass. */
export const resumeSummary = (total: number, refused: { runId: string; message: string }[]): string =>
  `Resumed ${total - refused.length} of ${total}.` +
  (refused.length ? ` Refused: ${refused.map((f) => `${f.runId}: ${f.message}`).join("; ")}` : "");

/** Company errors a failure-details panel lists before it says "and N more". */
export const COMPANY_ERRORS_SHOWN = 50;

/** Oldest first; an undated row goes after every dated one. */
export const compareSince = (a: string | null, b: string | null): number =>
  a === null || b === null ? Number(a === null) - Number(b === null) : a.localeCompare(b);

export const RUN_TYPE_LABEL: Record<string, string> = {
  theme: "Thematic universe",
  extraction: "Data extraction",
  discovery: "Document discovery",
  transition_plan: "Transition plan assessment",
  transition_barrier_refresh: "Transition barrier source refresh",
  transition_barrier_derivation: "Transition barrier derivation",
  taxonomy_research: "Taxonomy Researcher",
  calibration: "Calibration Agent",
  identity: "Identity resolution",
  emerging_themes: "Emerging themes",
};

/** A run's timestamp as tables show it: date and minute, no seconds. */
// Fixed, not toLocaleDateString: en-GB writes "Sept" in current ICU, and the default locale writes 11/29/2026.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The one date format on screen, in local time: "29 Nov 2026". An unreadable value comes back as given. */
export function dateText(iso: string | number | Date): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso) : `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
}

/** Day and month, in local time: "29 Nov". An unreadable value comes back as given. */
export function dayMonth(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : `${d.getDate()} ${MONTHS[d.getMonth()]}`;
}

/** A date and a 24-hour time, in local time: "29 Nov 2026, 21:59". */
export function when(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : `${dateText(d)}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** An extraction run started on draft schema fields (manifest params.trial): its results are not final. */
export const isTrialRun = (r: Pick<RunManifest, "params"> | null | undefined): boolean => r?.params?.trial === true;

export const TRIAL_TITLE = "Trial run: the schema had draft fields, so these results are not final.";

export function runTypeLabel(runType: string): string {
  return RUN_TYPE_LABEL[runType] ?? runType.replace(/_/g, " ");
}

/** Items in this run that wait on a person: flagged figures. Other run types have no queue, so they count zero. */
export function waitingCount(r: RunManifest): number {
  return REVIEWABLE_RUN_TYPES.has(r.run_type) ? r.review_count : 0;
}

/** The wait line for a run parked on an Anthropic message batch. */
export function batchWaitText(wait: NonNullable<RunManifest["batch_wait"]>): string {
  const t = new Date(wait.submitted_at);
  const hhmm = `${String(t.getHours()).padStart(2, "0")}:${String(t.getMinutes()).padStart(2, "0")}`;
  return `Waiting on batch · ${wait.request_count.toLocaleString("en-US")} requests · submitted ${hhmm} · Anthropic usually finishes within an hour`;
}

/** "5 min ago", "3 h ago", "2 days ago". */
export function ago(iso: string, now: Date = new Date()): string {
  const min = Math.round((now.getTime() - new Date(iso).getTime()) / 60000);
  if (min < 60) return `${Math.max(min, 1)} min ago`;
  if (min < 48 * 60) return `${Math.round(min / 60)} h ago`;
  return `${Math.round(min / 1440)} days ago`;
}

const NOT_FOUND_LABELS = { no_passage: "no passage", passages_silent: "passages silent", held: "held" } as const;

/** "Not found: 3 no passage · 2 passages silent", reasons with no rows left out; null when there are none. */
export function notFoundLine(records: ExtractionRecord[]): string | null {
  const rows = records.flatMap((r) => r.fields);
  const parts = Object.entries(NOT_FOUND_LABELS)
    .map(([reason, label]) => [rows.filter((f) => f.not_found_reason === reason).length, label] as const)
    .filter(([n]) => n > 0)
    .map(([n, label]) => `${n} ${label}`);
  return parts.length ? `Not found: ${parts.join(" · ")}` : null;
}

/** A poll answered 404: the run no longer exists, so polling stops. */
export const runGone = (message: string) => message.startsWith("404:");

/** What a run's progress counts: an emerging-themes scan counts mentions, every other run companies. */
export const progressUnit = (runType: string): string => (runType === "emerging_themes" ? "mentions" : "companies");

/** A finished run that spent no tokens shows this line in place of cost and tokens. */
export const NO_MODEL_CALLS = "No new model calls (answers reused or nothing to read)";

export const spentNothing = (m: Pick<RunManifest, "status" | "input_tokens" | "output_tokens">): boolean =>
  m.status === "completed" && m.input_tokens === 0 && m.output_tokens === 0;
