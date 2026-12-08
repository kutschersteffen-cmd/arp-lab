// Theme Builder, result first (spec rd-lab-target-state D5, D7): the step bar's states and the counts the chips filter by.

export type StepState = "done" | "active" | "open";
type Verdict = "include" | "exclude" | "uncertain";
export type ChipKey = "needs" | "exposed" | "excluded" | "no_evidence" | "all";

export const THEME_STEPS = ["Spot", "Define", "Match", "Review", "Report"] as const;

interface StateInput {
  taxonomyActivities: number;
  runId: string | null;
  manifestStatus: string | null;
  results: { verdict: string; flagged_for_review: boolean; evidence_status?: string | null }[];
}

/** The five steps' states, from the page state alone: Spot, Define, Match, Review, Report. */
export function stepStates({ taxonomyActivities, runId, manifestStatus, results }: StateInput): StepState[] {
  const defined: StepState = taxonomyActivities > 0 ? "done" : "open";
  const running = manifestStatus === "pending" || manifestStatus === "running";
  const matched = manifestStatus === "completed" || manifestStatus === "partially_completed";
  const match: StepState = !runId ? "open" : matched ? "done" : running ? "active" : "open";
  const waiting = results.some(needsReview);
  const review: StepState = results.length === 0 ? "open" : waiting ? "active" : "done";
  return [defined, defined, match, review, "open"];
}

/** The step marked `aria-current`: the first active one, else the first open one, else the last. */
export function currentStep(states: StepState[]): number {
  const active = states.indexOf("active");
  if (active >= 0) return active;
  const open = states.indexOf("open");
  return open >= 0 ? open : states.length - 1;
}

type Row = { company_id: string; verdict: string; flagged_for_review: boolean; evidence_status?: string | null };
const RANK: Record<string, number> = { include: 3, uncertain: 2, exclude: 1 };

/** A company's strongest verdict over its rows: include, then uncertain, then exclude. */
function strongest(results: Row[]): Map<string, Verdict> {
  const best = new Map<string, Verdict>();
  for (const r of results) {
    const have = best.get(r.company_id);
    if (!have || (RANK[r.verdict] ?? 0) > (RANK[have] ?? 0)) best.set(r.company_id, r.verdict as Verdict);
  }
  return best;
}

/** "29 screened · 9 exposed · 17 excluded · 3 uncertain · 2 no evidence": every company counts once, by its strongest verdict. */
export function resultCounts(results: Row[]) {
  const counts = { screened: 0, exposed: 0, excluded: 0, uncertain: 0, no_evidence: 0 };
  const nothingToRead = noEvidence(results);
  for (const [company, verdict] of strongest(results)) {
    counts.screened += 1;
    if (verdict === "include") counts.exposed += 1;
    else if (verdict === "exclude") counts.excluded += 1;
    else if (nothingToRead.has(company)) counts.no_evidence += 1;
    else counts.uncertain += 1;
  }
  return counts;
}

/** An uncertain row with nothing to read (no documents, or no passage matched): the run found no evidence, it did not doubt. */
const noEvidenceRow = (r: Omit<Row, "company_id">) =>
  r.verdict === "uncertain" && (r.evidence_status === "no_documents" || r.evidence_status === "no_matching_chunks");

/** A row that waits for a person: flagged, or uncertain with evidence behind it. */
function needsReview(r: Omit<Row, "company_id">): boolean {
  return r.flagged_for_review || (r.verdict === "uncertain" && !noEvidenceRow(r));
}

function needsMe(results: Row[]): Set<string> {
  return new Set(results.filter(needsReview).map((r) => r.company_id));
}

/** Companies whose rows hold no evidence and nothing else that waits for a person or counts as a result. */
function noEvidence(results: Row[]): Set<string> {
  const needed = needsMe(results);
  const best = strongest(results);
  return new Set(
    results.filter((r) => noEvidenceRow(r) && !needed.has(r.company_id) && best.get(r.company_id) === "uncertain").map((r) => r.company_id),
  );
}

/** The rows a chip shows: all rows of the companies it counts. `All` is every row. */
export function chipRows<T extends Row>(results: T[], chip: ChipKey): T[] {
  if (chip === "all") return results;
  if (chip === "needs" || chip === "no_evidence") {
    const picked = chip === "needs" ? needsMe(results) : noEvidence(results);
    return results.filter((r) => picked.has(r.company_id));
  }
  const best = strongest(results);
  const want: Verdict = chip === "exposed" ? "include" : "exclude";
  return results.filter((r) => best.get(r.company_id) === want);
}

/** The number on a chip: companies for the first four, rows for `All`. */
export function chipCount(results: Row[], chip: ChipKey): number {
  if (chip === "all") return results.length;
  if (chip === "needs") return needsMe(results).size;
  if (chip === "no_evidence") return noEvidence(results).size;
  const counts = resultCounts(results);
  return chip === "exposed" ? counts.exposed : counts.excluded;
}
