import type { components } from "../../../api/schema.gen";

type Run = components["schemas"]["RunSummary"];

export const RANK: Record<string, number> = { viewer: 0, analyst: 1, approver: 2 };

/** E8 summary line, e.g. `clean (0 flags)` or `flagged (1 flag)`. */
export function e8Label(flags: unknown[]): string {
  const n = flags.length;
  return `${n ? "flagged" : "clean"} (${n} flag${n === 1 ? "" : "s"})`;
}

/** The signed-in user may ratify a draft: an approver who did not write it. */
export function canRatify(run: Pick<Run, "status" | "generated_by">, me: { role: string; user_id: string } | null): boolean {
  return !!me && run.status === "draft" && RANK[me.role] >= 2 && run.generated_by !== me.user_id.trim().toLowerCase();
}
