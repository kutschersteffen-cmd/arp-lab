// The analyst agent's lab page (spec analyst-agent-lab, slice H). Types mirror backend/arp/analyst/models.py.

type ThemeStatus = "ratified" | "draft" | "missing";
export type Role = "pure_play" | "significant" | "minor";
type Verdict = "supported" | "unsupported" | "no_evidence";

type Evidence = { doc_id: string; page: number; quote: string };
export type AnalystBrief = {
  brief_id: string;
  question: string;
  language: string;
  theme: { catalog_id: string | null; name: string | null; taxonomy_id: string | null; taxonomy_version: number | null; status: ThemeStatus };
  include: string[];
  exclude: string[];
  base_universe: string;
  rating_questions: string[];
  confirmed: boolean;
};
export type UniverseMember = { company_id: string; name: string; role: Role; reason: string; evidence: Evidence[] };
type ClaimVerdict = { claim_id: string; verdict: Verdict; reason: string };
export type TraceStep = { name: string; status: string; seconds: number; model_calls: number; cost_usd: number };
export type AnalystPackage = {
  run_id: string;
  brief: AnalystBrief;
  universe: UniverseMember[];
  rating: { scorecard_id: string; bands: Record<string, string>; drivers: Record<string, string[]> } | null;
  claims: { claim_id: string; text: string }[];
  verdicts: ClaimVerdict[];
  report_id: string | null;
  open_points: string[];
  trace: { steps: TraceStep[]; seconds: number; cost_usd: number };
  /** The backend sets one of PackageStatus when the run ends; any other value (or none) means it is still running. */
  status: string;
  partial_reason: string | null;
};

/** The six steps of a run, in the order the backend runs them (spec AC-9). */
const STEPS: [name: string, label: string][] = [
  ["theme_resolve", "Find the theme"],
  ["universe", "Build the universe"],
  ["fill_gaps", "Fill evidence gaps"],
  ["rating", "Rate the companies"],
  ["check", "Check the claims"],
  ["deck", "Write the deck"],
];

const FINAL = new Set<string>(["complete", "partial", "failed"]);
export const isFinal = (status: string | undefined): boolean => FINAL.has(status ?? "");

export const ROLE_LABEL: Record<Role, string> = { pure_play: "Pure play", significant: "Significant", minor: "Minor" };

const PARTIAL_REASON: Record<string, string> = {
  time_budget: "The time budget ran out.",
  cost_budget: "The cost budget ran out.",
  cold_theme: "The theme is not ready (not in the catalog, still a draft, or without a theme run), so this is a preview.",
  not_wired: "A step of this lab build is not connected yet.",
  stale: "The run stopped without a sign of life (more than twice its time budget).",
};
/** The reasons the run slice writes: a fixed few, and `error:<step>` for a step that raised. */
export function partialReason(reason: string | null): string {
  if (!reason) return "";
  if (reason.startsWith("error:")) {
    const name = reason.slice("error:".length);
    return `The step "${STEPS.find(([n]) => n === name)?.[1] ?? name}" failed.`;
  }
  return PARTIAL_REASON[reason] ?? reason;
}

type StepState = "done" | "running" | "failed" | "skipped" | "stopped" | "waiting" | "not_run";
export type StepRow = { name: string; label: string; state: StepState; seconds: number | null };

/** A traced step's state from its status. The run slice writes "done"; "skipped" (the step is not wired); "error";
 * and, for the step that ended the run early, "time_budget", "cost_budget" or "cold_theme" (any other reason too). */
function traced(status: string): StepState {
  if (status === "done" || status === "skipped" || status === "running") return status;
  return status === "error" || status === "failed" ? "failed" : "stopped";
}

/** One row per planned step: what the trace says about it; while the run lasts the first step without a trace is running and
 * the rest wait, afterwards they were not run. */
export function stepRows(steps: TraceStep[], running: boolean): StepRow[] {
  const first = STEPS.findIndex(([name]) => !steps.some((s) => s.name === name));
  return STEPS.map(([name, label], i) => {
    const t = steps.find((s) => s.name === name);
    if (t) return { name, label, state: traced(t.status), seconds: t.seconds };
    return { name, label, state: !running ? "not_run" : i === first ? "running" : "waiting", seconds: null };
  });
}

/** One line per input: the text box shows a list, the API takes one. */
export const splitLines = (text: string): string[] => text.split("\n").map((l) => l.trim()).filter(Boolean);

/** The deck is a Present thread on the Agent screen. */
export const deckHref = (reportId: string): string => `#/agent/presentation/${encodeURIComponent(reportId)}`;

/** Roles order the table: pure plays first. Within a role the backend's order stays. */
export function sortedUniverse(universe: UniverseMember[]): UniverseMember[] {
  const rank: Record<Role, number> = { pure_play: 0, significant: 1, minor: 2 };
  return [...universe].sort((a, b) => rank[a.role] - rank[b.role]);
}
