// Theme dossier display rules: state labels, their colour classes, step link text and the shelved banner.
// The states themselves are derived by the backend (arp/themes/dossiers.py).
import type { Dossier, DossierItem, DossierStepState } from "../types.ts";

export const STATE_LABEL: Record<DossierStepState, string> = {
  done: "Done",
  waiting: "Waiting",
  running: "Running",
  failed: "Failed",
  not_started: "Not started",
  skipped: "Skipped",
  not_built: "Coming later",
};

// Waiting is on a person, so it alone takes the signal (DESIGN.md, The One Signal Rule).
export const STATE_CLASS: Record<DossierStepState, string> = {
  done: "status-pill status-completed",
  waiting: "status-pill dossier-waiting",
  running: "status-pill status-running",
  failed: "status-pill status-failed",
  not_started: "status-pill status-pending",
  skipped: "status-pill status-pending",
  not_built: "status-pill status-pending dossier-not-built",
};

export const dossierHref = (id: string) => `#/themes/${encodeURIComponent(id)}`;

export function stepLinkText(number: number, href: string): string {
  if (number === 4) return href === "#/theme" ? "Find companies" : href.startsWith("#/review/") ? "Review the open items" : "Open the run";
  if (number === 3) return "Open research";
  return number === 1 ? "Open Emerging Themes" : "Open Taxonomies";
}

export function shelvedBanner(d: Pick<Dossier, "status" | "shelved_by" | "shelved_at" | "shelve_reason">): string | null {
  if (d.status !== "shelved") return null;
  return `Shelved by ${d.shelved_by} on ${(d.shelved_at ?? "").slice(0, 10)}: ${d.shelve_reason}`;
}

export const visibleDossiers = (items: DossierItem[], showShelved: boolean) =>
  showShelved ? items : items.filter((d) => d.status !== "shelved");

/** The dossier opened from an Emerging Themes candidate, if one has it as origin. */
export const dossierOfCandidate = (items: DossierItem[], runId: string, themeId: string) =>
  items.find((d) => d.origin === "candidate" && d.run_id === runId && d.theme_id === themeId);

export type SegmentState = "done" | "active" | "open";
const SEGMENT_OF: Record<DossierStepState, SegmentState> = {
  done: "done", skipped: "done", waiting: "active", running: "active", failed: "active", not_started: "open", not_built: "open",
};

/** The Themes list's step bar (spec rd-lab-target-state D12): one segment per step, the first step still to do, and who the theme waits on. */
export function stepSegments(steps: { title: string; state: DossierStepState; detail: string }[]): { segments: SegmentState[]; current: string; waitingOn: string } {
  const segments = steps.map((s) => SEGMENT_OF[s.state]);
  const waiting = steps.find((s) => s.state === "waiting");
  return {
    segments,
    current: steps[segments.findIndex((s) => s !== "done")]?.title ?? "Done",
    waitingOn: waiting ? `you · ${waiting.detail}` : "nobody",
  };
}
