// Present threads on the Agent screen (spec presentation-agent, slice 5): the rules, kept out of the components so they
// are testable without rendering them.
import type { Finding, ReportManifest } from "../types";

/** The thread header's token line: the report's input plus output tokens, with thousands separators. */
export const tokensLine = (m: Pick<ReportManifest, "input_tokens" | "output_tokens">): string =>
  `${(m.input_tokens + m.output_tokens).toLocaleString("en-US")} tokens`;

/** Which Refine kind a chat turn on the report goes to: its storyline while it waits for review, its deck once built. */
export function presentTurnKind(m: Pick<ReportManifest, "status" | "has_deck">): "storyline" | "deck" | null {
  if (m.status === "storyline_ready") return "storyline";
  return m.has_deck ? "deck" : null;
}

export type PresentTab = "storyline" | "deck" | "findings" | "sources";
export const PRESENT_TABS: { id: PresentTab; label: string }[] = [
  { id: "storyline", label: "Storyline" }, { id: "deck", label: "Deck" }, { id: "findings", label: "Findings" }, { id: "sources", label: "Sources" },
];

/** The tab a Present thread opens on: Deck once it has one, else Storyline. */
export const defaultPresentTab = (m: Pick<ReportManifest, "has_deck"> | null): PresentTab => (m?.has_deck ? "deck" : "storyline");

const STAGES: Finding["stage"][] = ["data", "lint", "fit", "qa"];

/** Findings grouped by `stage`, in pipeline order; a stage with none is left out. */
export const findingGroups = (findings: Finding[]): { stage: Finding["stage"]; items: Finding[] }[] =>
  STAGES.map((stage) => ({ stage, items: findings.filter((f) => f.stage === stage) })).filter((g) => g.items.length > 0);

/** `Slide <n>` for a finding: `Finding.slide` is 0-based, the screen counts from 1. */
export const findingSlide = (f: Pick<Finding, "slide">): string => `Slide ${f.slide + 1}`;

/** What **Ask agent to fix** puts in the composer. */
export const fixPrompt = (f: Pick<Finding, "slide" | "message">): string => `Fix slide ${f.slide + 1}: ${f.message}`;

/** One dataset line on the Sources tab. */
export const datasetLine = (d: { name: string; rows: number }): string => `${d.name} (${d.rows} rows)`;

/** What an attached file becomes: a dataset (CSV, XLSX), an image (PNG, JPEG), or nothing. */
export function attachKind(filename: string): "dataset" | "image" | null {
  const ext = filename.toLowerCase().split(".").pop() ?? "";
  if (ext === "csv" || ext === "xlsx") return "dataset";
  if (ext === "png" || ext === "jpg" || ext === "jpeg") return "image";
  return null;
}

/** The name a deck uses for an uploaded image: the file's stem as 1 to 32 of a-z, 0-9, `_`, `-`, starting with a
 * letter or digit (`arp.storage.report_images.check_name`); `image` when nothing is left. */
export function imageName(filename: string): string {
  const stem = filename.replace(/\.[^.]*$/, "").toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^[^a-z0-9]+/, "");
  return stem.slice(0, 32) || "image";
}
