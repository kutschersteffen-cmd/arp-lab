/** Selection Workbench API calls (spec stewardiq-selection-workbench-design). */
import { typedApi, unwrap } from "../../api/typedClient";
import type { components } from "../../api/schema.gen";

type S = components["schemas"];
export type Candidate = S["SelCandidate"];
export type Dossier = S["SelDossier"];
export type DossierProgramme = S["SelDossierProgramme"];
export type LifecycleEvent = S["SelEvent"];
export type Action = S["SelAction"];
export type ActionKind = Action["action"];
export type AssessmentStatus = S["SelAssessmentRequest"]["status"];
export type Queue = "all" | "inclusion" | "continuation" | "staged";

export const QUEUES: [Queue, string][] = [
  ["all", "All"],
  ["inclusion", "Inclusion"],
  ["continuation", "Continuation"],
  ["staged", "Staged"],
];
export const EXIT_REASON_CODES = [
  "below_threshold_divested",
  "consolidated",
  "exclusion_referral",
  "objectives_met",
  "unresponsive_exhausted",
] as const;
export const ASSESSMENT_STATUSES: AssessmentStatus[] = ["Met", "Partial", "Gap", "Broken", "No Data"];
export const ACTION_LABELS: Record<ActionKind, string> = {
  INCLUDE: "Include",
  CONTINUE: "Continue",
  TERMINATE: "Terminate",
  DECLINE_MONITOR: "Decline (monitor only)",
};

/** The actions D5 allows for a programme in its current state. */
export function allowedActions(active: boolean): ActionKind[] {
  return active ? ["CONTINUE", "TERMINATE"] : ["INCLUDE", "DECLINE_MONITOR"];
}

/** `EUR 55.0 m`: exposure in millions, one decimal. */
export function formatExposure(eur: number): string {
  return `EUR ${(eur / 1e6).toFixed(1)} m`;
}

/** `2026-11-29 · Climate · INCLUDE · ana · validated by bo` (UTC date). */
export function historyLine(e: LifecycleEvent, labels: Record<string, string>): string {
  const date = e.effective_at ? new Date(e.effective_at).toISOString().slice(0, 10) : "";
  const parts = [date, labels[e.programme_id] ?? e.programme_id, e.action, e.actor_id];
  return parts.join(" · ") + (e.validator_id ? ` · validated by ${e.validator_id}` : "");
}

/** The API's `detail`, without the `403: ` prefix `unwrap` adds. */
export function errorDetail(err: unknown): string {
  const msg = err instanceof Error ? err.message : String(err);
  return msg.replace(/^\d{3}: /, "");
}

/** The review type the decisions describe: all terminations, all continuations, else an inclusion review. */
export function reviewType(actions: Action[]) {
  if (actions.every((a) => a.action === "TERMINATE")) return "termination_review" as const;
  if (actions.every((a) => a.action === "CONTINUE")) return "periodic_continuation" as const;
  return "initial_inclusion" as const;
}

const path = (company_uuid: string) => ({ params: { path: { company_uuid } } });

export const selection = {
  candidates: (queue: Queue, search: string) =>
    typedApi.GET("/api/stewardship/lifecycle/candidates", { params: { query: { queue, search } } }).then(unwrap),
  dossier: (id: string) => typedApi.GET("/api/stewardship/lifecycle/{company_uuid}/dossier", path(id)).then(unwrap),
  stage: (id: string, actions: Action[], rationale_memo: string) =>
    typedApi.PUT("/api/stewardship/lifecycle/{company_uuid}/stage", { ...path(id), body: { actions, rationale_memo, review_type: reviewType(actions), interaction_class: "Engagement", coalition_role: "N/A (Individual)" } }).then(unwrap),
  withdraw: (id: string) => typedApi.DELETE("/api/stewardship/lifecycle/{company_uuid}/stage", path(id)).then(unwrap),
  ratify: (id: string) => typedApi.POST("/api/stewardship/lifecycle/{company_uuid}/ratify", path(id)).then(unwrap),
  assess: (id: string, expectation_id: string, status: AssessmentStatus) =>
    typedApi.POST("/api/stewardship/lifecycle/{company_uuid}/assessments", { ...path(id), body: { expectation_id, status } }).then(unwrap),
};
