/** The landing page's status pill (docs/superpowers/specs/2026-12-06-landing-linear.md): what runs and what waits for a person.
 * Each count is null while unknown; unknown parts are left out, never shown as zero, and the pill is absent when both are. */
export function pillText(running: number | null, waiting: number | null): string | null {
  const parts: string[] = [];
  if (running !== null) parts.push(running === 0 ? "No agents at work" : running === 1 ? "1 agent at work" : `${running} agents at work`);
  if (waiting !== null) parts.push(waiting === 0 ? "Nothing needs you" : waiting === 1 ? "1 item needs you" : `${waiting} items need you`);
  return parts.length ? parts.join(" · ") : null;
}

/** The three promises under the landing page's head and under the Argus Overview. */
export const PROMISES = [
  ["01 · Plan", "The LLM plans, code computes", "Models draft the plan; deterministic code does the maths."],
  ["02 · Cite", "Every citation re-verified", "Each quote is checked against the source document, not trusted from the model."],
  ["03 · Approve", "Nothing flagged ships", "No flagged item reaches an export until a named person approves it."],
] as const;
