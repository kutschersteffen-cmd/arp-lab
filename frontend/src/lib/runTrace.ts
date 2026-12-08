import type { RunManifest } from "../types";

// The run trace as the Monitor and the Inspector read it (spec argus-run-backend, slice 1): hand-typed here, like the other
// `request<T>()` bodies; src/api/contract.ts holds the line that fails `tsc -b` when the backend's models drift.

/** One model role of an extraction run (`GET /api/argus/model-roles`, argus-run-backend slice 3). */
export interface ModelRole {
  role: string;
  stage: string;
  setting: string;
  default: string;
  inputs: string;
  independent_of: string[];
  note: string;
}

export const STAGES = ["read", "find", "extract", "check", "combine"] as const;
export type Stage = (typeof STAGES)[number];
export const STAGE_LABEL: Record<Stage, string> = { read: "Read", find: "Find", extract: "Extract", check: "Check", combine: "Combine" };

export type StageStatus = "done" | "running" | "failed" | "skipped" | "not_reached";

export interface StageProgress {
  status: StageStatus;
  done_fields: number;
  total_fields: number | null;
  started_at: string | null;
  ended_at: string | null;
  error: string | null;
}
export interface CompanyProgress {
  company_id: string;
  name: string;
  stages: Record<Stage, StageProgress>;
  percent: number | null;
}
export interface RunProgress {
  companies: CompanyProgress[];
}
export interface Attempt {
  attempt_no: number;
  status: string;
  started_at: string;
  ended_at: string | null;
  resumed_from: number | null;
  principal: string | null;
}
interface CallChunk {
  chunk_id: string;
  rank: number;
  sent: boolean;
}
export interface CallSummary {
  call_id: number;
  attempt_no: number;
  company_id: string;
  field_id: string | null;
  field_ids: string[];
  stage: Stage;
  role: string;
  provider: string;
  model: string;
  prompt_version: string;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
  cost_usd: number | null;
  seconds: number;
  error: string | null;
  fallback_from: string | null;
  retry_no: number;
  created_at: string;
  chunks: CallChunk[];
}
export interface CallDetail extends CallSummary {
  system: string | null;
  prompt: string | null;
  answer: unknown;
  redacted: boolean;
}

export const STATUS_WORD: Record<StageStatus, string> = { done: "Completed", running: "Running", failed: "Failed", skipped: "Skipped", not_reached: "Pending" };
// One glyph per stage status; the colour comes from the status class.
export const GLYPH: Record<StageStatus, string> = { done: "✓", running: "●", failed: "✕", skipped: "–", not_reached: "□" };

const isArgus = (r: RunManifest) => r.run_type === "extraction";
const newestFirst = (a: RunManifest, b: RunManifest) => (a.created_at < b.created_at ? 1 : a.created_at > b.created_at ? -1 : 0);

/** The run Monitor and Inspector open without an id: the newest extraction run that is running or pending, else the newest one. */
export function pickRun(runs: RunManifest[]): RunManifest | null {
  const extraction = runs.filter(isArgus).sort(newestFirst);
  return extraction.find((r) => r.status === "running" || r.status === "pending") ?? extraction[0] ?? null;
}

export const isActive = (r: RunManifest | undefined): boolean => r?.status === "running" || r?.status === "pending";

/** The share of a run's companies that are finished, as a whole percent. */
export const runPercent = (r: RunManifest): number => (r.company_count ? Math.floor((100 * (r.completed_count + r.failed_count)) / r.company_count) : 0);

/** Tokens as a number below a million, else millions with two decimals. */
export const tokenText = (n: number): string => (n >= 1_000_000 ? `${(n / 1_000_000).toFixed(2)}M` : String(n));

/** `m:ss` between two instants (an open end counts up to `now`). */
export function clock(from: string | null, to: string | null, now: number): string {
  if (!from) return "–";
  return secondsText(((to ? Date.parse(to) : now) - Date.parse(from)) / 1000);
}

/** `m:ss` for a number of seconds. */
export function secondsText(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** A company's word in the Monitor table: failed, running, completed, or queued while no stage has started. */
export function companyStatus(c: CompanyProgress): string {
  const s = STAGES.map((k) => c.stages[k]?.status ?? "not_reached");
  if (s.includes("failed")) return "failed";
  if (s[4] === "done") return "completed";
  if (s.every((x) => x === "not_reached")) return "queued";
  return "running";
}

/** The one line under a stage card. */
export function stageLine(stage: Stage, p: StageProgress): string {
  if (p.status === "failed") return p.error || "Failed";
  if (p.status === "not_reached") return stage === "read" ? "Waits to start" : `Waits for ${STAGE_LABEL[STAGES[STAGES.indexOf(stage) - 1]]}`;
  if (p.status === "skipped") return "Skipped";
  return p.total_fields ? `${p.done_fields} of ${p.total_fields} fields` : p.status === "done" ? "Done" : "Working";
}

// --- The Inspector: the calls of one value, as an action log and as events ---

/** `HH:MM:SS` in local time. */
export function timeText(iso: string): string {
  const d = new Date(iso);
  const two = (n: number) => String(n).padStart(2, "0");
  return Number.isNaN(d.getTime()) ? iso : `${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}`;
}

const CALL_TITLE: Record<Stage, string> = { read: "Text read", find: "Passages sent", extract: "Value extracted", check: "Verifier", combine: "Combined" };

/** One entry of the action log: a title, a one-line result, and whether the call failed. */
export function actionEntry(c: CallSummary): { title: string; line: string; failed: boolean } {
  if (c.error) return { title: `Attempt ${c.attempt_no} failed`, line: c.error, failed: true };
  const sent = c.chunks.filter((k) => k.sent).length;
  const passages = c.chunks.length ? `${sent} of ${c.chunks.length} passages · ` : "";
  return { title: CALL_TITLE[c.stage] ?? c.stage, line: `${passages}${c.model} · ${c.input_tokens} in · ${c.output_tokens} out`, failed: false };
}

export interface InspectorEvent { at: string; text: string; failed: boolean }

/** The calls of a value plus each attempt's start and end, oldest first. */
export function inspectorEvents(calls: CallSummary[], attempts: Attempt[]): InspectorEvent[] {
  const out: InspectorEvent[] = calls.map((c) => ({ at: c.created_at, text: `${STAGE_LABEL[c.stage] ?? c.stage} · ${actionEntry(c).line}`, failed: !!c.error }));
  for (const a of attempts) {
    out.push({ at: a.started_at, text: `Attempt ${a.attempt_no} started`, failed: false });
    if (a.ended_at) out.push({ at: a.ended_at, text: `Attempt ${a.attempt_no} ${a.status}`, failed: a.status === "failed" });
  }
  return out.sort((x, y) => (x.at < y.at ? -1 : x.at > y.at ? 1 : 0));
}

/** The first stage tab (Read to Combine) that has a call, else Read. */
export const firstStageWithCalls = (counts: Record<Stage, number>): Stage => STAGES.find((s) => counts[s] > 0) ?? "read";
