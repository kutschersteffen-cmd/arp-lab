import { valueLabel } from "./fieldValue";
import type { EvidenceSpan, ExtractedField, ItemContext, ReviewItem, ReviewItemKind } from "../types";
import { reasonSentence } from "./routeReasons";

/** Kinds that need more than approve or reject: they are decided in Needs you, so a panel only links there. */
export const OPEN_ONLY: ReviewItemKind[] = ["conflict", "identity", "security", "barrier_cell", "no_documents", "quarantined_document"];

/** The three filters over a run's open items. */
export type ReviewPill = "needs" | "disagrees" | "failed";

export interface ReviewRow {
  /** `<run id>/<item key>`: unique across runs. */
  key: string;
  item: ReviewItem;
  company: string;
  field: string;
  period: string;
  value: string;
  confidence: string;
  verifier: "agrees" | "disagrees" | "failed" | "—";
  reason: string;
}

/** The item's reason codes, from the payload the extraction wrote. */
const reasonCodes = (item: ReviewItem): string[] => {
  const codes = item.payload.reason_codes;
  return Array.isArray(codes) ? codes.map(String) : [];
};

export function itemsFor(items: ReviewItem[], pill: ReviewPill): ReviewItem[] {
  if (pill === "needs") return items;
  const code = pill === "disagrees" ? "verifier_disagrees" : "extraction_failed";
  return items.filter((i) => reasonCodes(i).includes(code));
}

/** A period end as the table shows it: `2025-12-31` is `FY25`. */
const periodLabel = (end: unknown) => (typeof end === "string" && /^\d{4}/.test(end) ? `FY${end.slice(2, 4)}` : "—");

/** One table line of a review item. */
export function reviewRow(item: ReviewItem): ReviewRow {
  const p = item.payload;
  const field = (p.field ?? {}) as Partial<ExtractedField>;
  const codes = reasonCodes(item);
  const verifier = codes.includes("extraction_failed") ? "failed" : codes.includes("verifier_disagrees") ? "disagrees" : typeof field.verifier_confidence === "number" ? "agrees" : "—";
  const value = valueLabel(field as Pick<ExtractedField, "value" | "value_state" | "unit">);
  return {
    key: `${item.run_id}/${item.item_key}`,
    item,
    company: typeof p.name === "string" ? p.name : "—",
    field: field.field_name ?? (typeof p.field_id === "string" ? p.field_id : item.kind),
    period: periodLabel(p.period_end),
    value,
    confidence: typeof field.confidence === "number" ? field.confidence.toFixed(2) : "—",
    verifier,
    reason: codes[0] ? reasonSentence(codes[0]).replace(/\.$/, "") : item.kind,
  };
}

/** One line of the Passages list: a quoted passage with the page, chunk and score its citation gave. */
export interface PassageLine { page: number | null; chunk: string | null; score: number | null; evidence: EvidenceSpan }

export function passageLines(ctx: ItemContext): PassageLine[] {
  const citations = ctx.value?.citations ?? [];
  return (ctx.evidence ?? []).map((e) => {
    const c = citations.find((x) => x.doc_id === e.doc_id && (x.page ?? null) === e.page);
    return { page: e.page, chunk: c?.passage_id ?? null, score: c?.match_score ?? null, evidence: e };
  });
}

/** What the page text says before and after the quote, so the quote sits in its paragraph. */
export function aroundQuote(evidence: EvidenceSpan): [before: string, after: string] {
  const text = evidence.page_text ?? "";
  const quote = evidence.quote ?? "";
  // The span's own offsets place a quote that occurs twice on the page; the first match is the fallback.
  const offset = evidence.char_start - (evidence.page_start ?? 0);
  const at = text.slice(offset, offset + quote.length) === quote && offset >= 0 ? offset : text.indexOf(quote);
  return at < 0 ? ["", ""] : [text.slice(0, at), text.slice(at + quote.length)];
}
