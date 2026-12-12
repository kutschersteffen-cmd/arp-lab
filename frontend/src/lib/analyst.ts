// The analyst agent's thread on the Agent screen (spec analyst-agent-lab, slice H, D7). Types mirror backend/arp/analyst/models.py.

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
  created_at: string;
};
/** `company_id` is null for a company outside the ledger (`in_ledger` false): it has no company page, but the rating files a band under `bandKey`. */
export type UniverseMember = {
  company_id: string | null; name: string; role: Role; reason: string; evidence: Evidence[];
  in_ledger: boolean; index: "world" | "em" | "other"; isin: string | null; ticker: string | null; country: string | null;
};
/** Where the rating files a member: its ledger id, else `offledger:<name>` (same rule as the backend's `band_key`). */
export const bandKey = (m: UniverseMember): string => m.company_id ?? `offledger:${m.name}`;
type ClaimVerdict = { claim_id: string; verdict: Verdict; reason: string };
export type TraceStep = { name: string; status: string; seconds: number; model_calls: number; cost_usd: number };
export type AnalystPackage = {
  run_id: string;
  brief_id?: string; // the list and get endpoints add it
  brief: AnalystBrief;
  universe: UniverseMember[];
  rating: { scorecard_id: string; bands: Record<string, string>; drivers: Record<string, string[]>; ranks?: Record<string, number> } | null;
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

export const BASE_UNIVERSE_LABEL: Record<string, string> = { global: "Global listed companies incl. small caps", msci_world: "MSCI World companies in the ledger" };
const INDEX_LABEL = { world: "MSCI World", em: "MSCI EM", other: "Other index" } as const;

/** What the Company cell says about a company outside the ledger: "Off ledger · MSCI EM · AAA · DE"; nothing for one in it. */
export const offLedgerLine = (m: UniverseMember): string | null =>
  m.in_ledger ? null : ["Off ledger", INDEX_LABEL[m.index], m.ticker, m.country].filter(Boolean).join(" · ");

export const ROLE_LABEL: Record<Role, string> = { pure_play: "Pure play", significant: "Significant", minor: "Minor" };

const PARTIAL_REASON: Record<string, string> = {
  time_budget: "The time budget ran out.",
  cost_budget: "The cost budget ran out.",
  cold_theme: "The theme is not ready (not in the catalog, still a draft, or without a theme run), so this is a preview.",
  empty_universe: "No company is left in the universe: the theme run, the proposals and the role check gave none.",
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

/** The rating's places order the table (best first, a member without a place last); a package without places orders by role:
 *  pure plays first. Within equal places or roles the backend's order stays. */
const LAST = Number.MAX_SAFE_INTEGER;
export function sortedUniverse(universe: UniverseMember[], ranks: Record<string, number> = {}): UniverseMember[] {
  if (Object.keys(ranks).length > 0) return [...universe].sort((a, b) => (ranks[bandKey(a)] ?? LAST) - (ranks[bandKey(b)] ?? LAST));
  const rank: Record<Role, number> = { pure_play: 0, significant: 1, minor: 2 };
  return [...universe].sort((a, b) => rank[a.role] - rank[b.role]);
}

// The analyst's threads in the Agent rail. The API has no list of briefs yet, so each browser remembers the briefs it opened
// and the run started for them (the thread's address holds only the brief id).

export type AnalystMemo = { brief_id: string; title: string; run_id: string | null; status: string; created_at: string };

const MEMO_KEY = "arp.analyst.threads";
export const MEMO_EVENT = "arp:analyst-threads";

export function loadMemos(): AnalystMemo[] {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(MEMO_KEY) ?? "[]");
    return Array.isArray(stored) ? (stored as AnalystMemo[]) : [];
  } catch {
    return [];
  }
}

/** Adds or replaces the memo of one brief (a new one keeps its first `created_at`). */
export function saveMemo(memo: Omit<AnalystMemo, "created_at">): void {
  const all = loadMemos();
  const old = all.find((m) => m.brief_id === memo.brief_id);
  const next = { ...memo, created_at: old?.created_at ?? new Date().toISOString() };
  if (old && old.run_id === next.run_id && old.status === next.status && old.title === next.title) return;
  try {
    localStorage.setItem(MEMO_KEY, JSON.stringify([next, ...all.filter((m) => m.brief_id !== memo.brief_id)].slice(0, 50)));
    window.dispatchEvent(new Event(MEMO_EVENT));
  } catch {
    // storage blocked: the thread still works until the page is left
  }
}

/** The rail's chip for a thread: the brief waiting for its confirmation, the run going, or how the run ended. */
export function threadStatus(runId: string | null, pkg: { status: string } | null): string {
  if (runId === null) return "draft";
  if (pkg === null || !isFinal(pkg.status)) return "running";
  return pkg.status === "complete" ? "done" : pkg.status;
}
