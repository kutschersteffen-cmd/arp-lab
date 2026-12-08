import { SOURCE_KIND_LABEL } from "../components/argus/CitationPanel";
import type { DeskAnswer, DeskSentence, DeskSource } from "../types";

interface AnswerRow { company: string; statement: string; source: string; check: "exact quote" | "calculated" | "to check" }

/** The statuses as words a reader uses. */
export const STATUS_WORD: Record<DeskSentence["status"], string> = { found: "found in source", calculated: "calculated", to_check: "to check" };

/** A sentence cut to 90 characters, `…` when it was longer. */
export const cut = (text: string): string => (text.length > 90 ? `${text.slice(0, 90)}…` : text);

const label = (s: DeskSource): string => s.filename ?? SOURCE_KIND_LABEL[s.kind] ?? s.kind;

/** One row per sentence that cites something, in sentence order: who, what, where from, and how it was checked. */
export function answerTableRows(answer: DeskAnswer, sources: DeskSource[]): AnswerRow[] {
  return answer.sentences.filter((s) => s.citations.length > 0).map((s) => {
    const first = s.citations[0];
    const source = sources.find((x) => x.n === first.source);
    return {
      company: source?.company_name ?? "—",
      statement: cut(s.text),
      source: source ? `[${first.source}] ${label(source)}` : `[${first.source}]`,
      check: first.grounded ? "exact quote" : s.status === "calculated" ? "calculated" : "to check",
    };
  });
}

/** The answer as plain text: each sentence with its source numbers, then one line per cited source. */
export function copyText(answer: DeskAnswer, sources: DeskSource[]): string {
  const body = answer.sentences.map((s) => {
    const marks = [...new Set(s.citations.map((c) => c.source))].map((n) => `[${n}]`).join("");
    return marks ? `${s.text} ${marks}` : s.text;
  }).join("\n\n");
  const cited = [...new Set(answer.sentences.flatMap((s) => s.citations.map((c) => c.source)))].sort((a, b) => a - b);
  if (cited.length === 0) return body;
  const lines = cited.map((n) => {
    const source = sources.find((x) => x.n === n);
    return source ? `[${n}] ${source.company_name ?? "—"} · ${label(source)}` : `[${n}]`;
  });
  return `${body}\n\n${lines.join("\n")}`;
}
