import { correctionLine } from "./corrections.ts";
import { noteSentence, reasonSentence } from "./routeReasons.ts";
import type { Citation, ItemContext } from "../types";

/** A check step's state: `open` is the one amber state, "a person must decide". */
type StepState = "pass" | "warn" | "block" | "open";
export type StepCategory =
  | "EXTRACT" | "GROUNDING" | "VERIFIER" | "ADJUDICATOR" | "FORMAT" | "EVIDENCE" | "RULE" | "HISTORY" | "SOURCES" | "CORRECTION" | "ROUTING" | "YOU";

export interface CheckStep {
  id: string;
  category: StepCategory;
  state: StepState;
  /** One sentence in words. */
  text: string;
  /** The check's own detail (the numbers behind the sentence), shown on hover. */
  detail?: string;
  /** The quote this step looked at; clicking the step shows it in the source panel. */
  citation?: Citation;
}

/** A passed check in words (check id to plain text); an id with no entry reads as the id with spaces. */
const PASSED: Record<string, string> = {
  "format.data_type": "The value has the field's type.",
  "format.allowed_values": "The value is one of the allowed values.",
  action_id: "The action id is known.",
  "numeric.in_span": "The number is in the quoted source text.",
  "numeric.caption_scale": "The table caption's scale matches.",
  "numeric.row_label": "The table row names this field.",
  "plausibility.range": "The value is inside the field's allowed range.",
  "plausibility.sign": "The sign is allowed for this field.",
  "plausibility.percentage": "The percentage is between 0 and 100.",
  "plausibility.part_of_whole": "The part is not larger than its total.",
  "plausibility.sum_identity": "The total equals the sum of its parts.",
  "plausibility.ratio": "The ratio is plausible.",
  round_trip: "The value reads back the same from its source text.",
  "prior.comparative_jump": "The value is in line with the previous period.",
  "prior.last_decided": "The value matches the one decided in an earlier run.",
  "prior.rejected": "No reviewer rejected this value before.",
  "consistency.entity": "The source document covers this company.",
  "consistency.period": "The source document reports this period.",
  cross_source: "More than one source gives the same value.",
};

const checkWords = (id: string): string => PASSED[id] ?? `Check ${id.replace(/^rule\./, "").replace(/[._]/g, " ")} passed.`;

/** The layer a check belongs to, by its id; rules of the schema's own editor are `rule.<id>`. */
export function checkCategory(id: string): StepCategory {
  if (id.startsWith("format.") || id === "action_id") return "FORMAT";
  if (id.startsWith("numeric.")) return "EVIDENCE";
  if (id.startsWith("prior.")) return "HISTORY";
  if (id === "cross_source" || id.startsWith("consistency.")) return "SOURCES";
  return "RULE";
}

const DECIDED = { approve: "Accepted", correct: "Corrected", edit: "Overridden", reject: "Rejected", escalate: "Escalated" } as const;
const CONF = (n: number | null | undefined) => (n == null ? "" : ` (${n.toFixed(2)})`);
const firstCitation = (cs: Citation[] | undefined): Citation | undefined => cs?.find((c) => c.grounded) ?? cs?.[0];
type CheckCtx = Pick<ItemContext, "value" | "failed_checks" | "route_reasons" | "corrections" | "conflict" | "confidence" | "state" | "decisions" | "field_names">;

/**
 * The checks that were applied to one value, in pipeline order. A step appears only when the pipeline has a result for it:
 * a check that came out `not_applicable`, and a rule the schema does not configure, are left out.
 * A value from before checks were stored lists only its failed checks.
 */
export function appliedChecks(ctx: CheckCtx, omit: StepCategory[] = []): CheckStep[] {
  const v = ctx.value;
  const steps: CheckStep[] = [];
  const failedWords = new Map(ctx.failed_checks.map((c) => [c.check_id, noteSentence(c.plain)]));
  const reasons = ctx.route_reasons.filter((r) => !r.startsWith("check:"));
  if (v && Array.isArray(v.checks)) {
    const cite = firstCitation(v.citations);
    steps.push({ id: "extract", category: "EXTRACT", state: "pass", text: `The extractor read ${v.value ?? "no value"}${CONF(v.extractor_confidence)}.`, citation: cite });
    if (v.citations.length > 0) {
      const g = cite?.grounded;
      const how = cite?.match_method;
      steps.push({
        id: "grounding", category: "GROUNDING", state: g ? "pass" : "block", citation: cite,
        text: g ? `The quote was found in the source${how ? ` (${how === "exact" ? "word for word" : how === "normalised" ? "after normalising" : "approximately"}${cite?.match_score != null ? `, match ${cite.match_score.toFixed(2)}` : ""})` : ""}.`
          : "The quote was not found in the source.",
      });
    }
    if (v.verifier_confidence != null || v.verifier_notes) {
      const disagrees = reasons.includes("verifier_disagrees");
      steps.push({
        id: "verifier", category: "VERIFIER", state: disagrees ? "warn" : "pass", citation: cite,
        text: disagrees ? reasonSentence("verifier_disagrees") : `The verifier agrees${CONF(v.verifier_confidence)}.`,
      });
    }
    if (reasons.includes("adjudicator_unresolved")) {
      steps.push({ id: "adjudicator", category: "ADJUDICATOR", state: "warn", text: reasonSentence("adjudicator_unresolved") });
    }
    for (const c of v.checks) {
      if (c.outcome === "not_applicable") continue;
      const failed = c.outcome === "fail";
      steps.push({
        id: c.check_id, category: checkCategory(c.check_id), citation: cite, detail: failed ? c.detail || undefined : undefined,
        state: !failed ? "pass" : c.severity === "block" ? "block" : "warn",
        text: failed ? failedWords.get(c.check_id) || noteSentence(c.detail) || `Check ${c.check_id.replace(/[._]/g, " ")} failed.` : checkWords(c.check_id),
      });
    }
    if (ctx.conflict?.alternatives.length) {
      const alt = ctx.conflict.alternatives[0];
      steps.push({ id: "conflict", category: "SOURCES", state: "warn", text: reasonSentence("conflict"), citation: firstCitation(alt.citations) });
    }
    for (const [i, c] of (ctx.corrections ?? []).entries()) {
      steps.push({ id: `correction.${i}`, category: "CORRECTION", state: "warn", text: correctionLine(c, (id) => ctx.field_names?.[id] ?? id) });
    }
    const routed = reasons.filter((r) => !["verifier_disagrees", "adjudicator_unresolved", "not_grounded", "check_failed", "conflict"].includes(r));
    if (v.route === "review" || v.route === "hold") {
      steps.push({ id: "routing", category: "ROUTING", state: "warn", text: routed.length ? routed.map(reasonSentence).join(" ") : "This value was routed for review." });
    } else if (v.route === "auto_accept" && ctx.confidence) {
      steps.push({ id: "routing", category: "ROUTING", state: "pass", text: `Confidence ${ctx.confidence.final.toFixed(2)} is above the auto-accept level; no review needed.` });
    }
  } else {
    for (const c of ctx.failed_checks) {
      steps.push({ id: c.check_id, category: checkCategory(c.check_id), state: c.severity === "block" ? "block" : "warn", text: noteSentence(c.plain), detail: c.detail || undefined });
    }
  }
  const mine = ctx.decisions[ctx.decisions.length - 1];
  steps.push({
    id: "you", category: "YOU", state: ctx.state === "final" || ctx.state === "second_done" ? "pass" : "open",
    text: mine ? `${DECIDED[mine.decision]}${mine.role ? ` by ${mine.role}` : ""}.` : ctx.state === "final" ? "No review needed." : "Waiting for your decision.",
  });
  return steps.filter((s) => !omit.includes(s.category));
}

/** The header line's counts: passed, warning and blocking steps, and all shown steps. */
export function stepCounts(steps: CheckStep[]): { pass: number; warn: number; block: number; total: number } {
  const n = (state: StepState) => steps.filter((s) => s.state === state).length;
  return { pass: n("pass"), warn: n("warn"), block: n("block"), total: steps.length };
}
