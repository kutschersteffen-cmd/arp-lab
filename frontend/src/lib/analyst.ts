// The analyst agent's lab page (spec analyst-agent-lab, slice H). Types mirror backend/arp/analyst/models.py.

type ThemeStatus = "ratified" | "draft" | "missing";
export type Role = "pure_play" | "significant" | "minor";
export type Verdict = "supported" | "unsupported" | "no_evidence";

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
export type ClaimVerdict = { claim_id: string; verdict: Verdict; reason: string };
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
export const STEPS: [name: string, label: string][] = [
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
  cold_theme: "The theme is not in the catalog yet, so this is a preview.",
};
export const partialReason = (reason: string | null): string => (reason ? (PARTIAL_REASON[reason] ?? reason) : "");

export type StepRow = { name: string; label: string; state: "done" | "running" | "failed" | "waiting"; seconds: number | null; cost_usd: number | null };

/** One row per planned step: what the trace says about it, the first step without a trace as running while the run lasts. */
export function stepRows(steps: TraceStep[], running: boolean): StepRow[] {
  let next = running;
  return STEPS.map(([name, label]) => {
    const t = steps.find((s) => s.name === name);
    if (t) return { name, label, state: t.status === "failed" ? "failed" : t.status === "running" ? "running" : "done", seconds: t.seconds, cost_usd: t.cost_usd };
    const state = next ? "running" : "waiting";
    next = false;
    return { name, label, state, seconds: null, cost_usd: null };
  });
}

/** "12.3 s" under a minute, else "2 min 5 s". */
export function secondsLabel(s: number): string {
  if (s < 60) return `${s.toFixed(1)} s`;
  const m = Math.floor(s / 60);
  return `${m} min ${Math.round(s - m * 60)} s`;
}

export const costLabel = (usd: number): string => `$${usd.toFixed(2)}`;

/** One line per input: the text box shows a list, the API takes one. */
export const splitLines = (text: string): string[] => text.split("\n").map((l) => l.trim()).filter(Boolean);

/** The deck is a Present thread on the Agent screen. */
export const deckHref = (reportId: string): string => `#/agent/presentation/${encodeURIComponent(reportId)}`;

/** Roles order the table: pure plays first. Within a role the backend's order stays. */
export function sortedUniverse(universe: UniverseMember[]): UniverseMember[] {
  const rank: Record<Role, number> = { pure_play: 0, significant: 1, minor: 2 };
  return [...universe].sort((a, b) => rank[a.role] - rank[b.role]);
}

export function verdictCounts(verdicts: ClaimVerdict[]): Record<Verdict, number> {
  const counts: Record<Verdict, number> = { supported: 0, unsupported: 0, no_evidence: 0 };
  for (const v of verdicts) counts[v.verdict] += 1;
  return counts;
}
