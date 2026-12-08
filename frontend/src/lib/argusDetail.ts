import type { Citation, ExtractedField, ExtractionRecord } from "../types";
import { fieldItemKey } from "./reviewKeys.ts";

/** The detail of one value in the Argus flow: `#/argus/<flow>/5/<item key>`. */
export const detailHref = (flowId: string, itemKey: string) => `#/argus/${flowId}/5/${encodeURIComponent(itemKey)}`;
export const sourceHref = (flowId: string, itemKey: string) => `${detailHref(flowId, itemKey)}/source`;

/** The passage a person picked on the source page, kept until the Detail page opens its correction with it. */
export interface PickedPassage { item_key: string; doc_id: string; doc_type: string; page: number; quote: string }
const PICK = "arp.argus.pick";
export const keepPick = (p: PickedPassage) => {
  try {
    sessionStorage.setItem(PICK, JSON.stringify(p));
  } catch { /* private window: the correction just opens empty */ }
};
/** Takes the kept passage if it is for this item. */
export const takePick = (itemKey: string): PickedPassage | null => {
  try {
    const p = JSON.parse(sessionStorage.getItem(PICK) ?? "null") as PickedPassage | null;
    sessionStorage.removeItem(PICK);
    return p && p.item_key === itemKey ? p : null;
  } catch {
    return null;
  }
};

interface KeyedRow { key: string; companyId: string; company: string; runId: string; item: unknown }

/** The row before or after `key`: among the rows that need a person while this one does, else among all rows. */
export function neighbourKey<R extends KeyedRow>(rows: R[], key: string, dir: 1 | -1): string | null {
  const here = rows.find((r) => r.key === key);
  const list = here?.item ? rows.filter((r) => r.item) : rows;
  const at = list.findIndex((r) => r.key === key);
  return at < 0 ? null : (list[at + dir]?.key ?? null);
}

export interface RailCompany { id: string; name: string; label: string; open: number; total: number; firstKey: string }

/** The companies of step 5 in row order, each with the row to open and how many of its values wait on a person. */
export function railCompanies<R extends KeyedRow>(rows: R[], records: Pick<ExtractionRecord, "company_id" | "ticker">[]): RailCompany[] {
  const ticker = new Map(records.map((r) => [r.company_id, r.ticker]));
  const out = new Map<string, RailCompany>();
  for (const r of rows) {
    const id = `${r.runId}/${r.companyId}`;
    const c = out.get(id) ?? { id, name: r.company, label: ticker.get(r.companyId) || r.company.slice(0, 4).toUpperCase(), open: 0, total: 0, firstKey: r.key };
    c.total++;
    if (r.item) {
      if (c.open === 0) c.firstKey = r.key;
      c.open++;
    }
    out.set(id, c);
  }
  return [...out.values()];
}

/** The stored field a result row shows, from its run's records. */
export function fieldOf(records: ExtractionRecord[], runId: string, companyId: string, key: string): { record: ExtractionRecord; field: ExtractedField } | null {
  const record = records.find((r) => r.run_id === runId && r.company_id === companyId);
  const field = record?.fields.find((f) => fieldItemKey(record, f) === key);
  return record && field ? { record, field } : null;
}

/** A card's quiet line: confidence and what is asked of the person. */
export const cardLine = (f: Pick<ExtractedField, "confidence">, open: boolean, state: string): string =>
  `conf ${f.confidence.toFixed(2)} · ${open ? "needs you" : state}`;

/** A schema data type as a person reads it: `currency_amount` is "Currency amount". */
export const dataTypeLabel = (t: string): string => (t.charAt(0).toUpperCase() + t.slice(1)).replaceAll("_", " ");

/** A passage card's quiet line: who read it and whether the quote was found. */
export function passageLine(f: Pick<ExtractedField, "extractor_confidence" | "verifier_confidence" | "grounded">, c: Pick<Citation, "grounded"> | null): string {
  const parts = [f.extractor_confidence != null ? "extractor ✓" : null, f.verifier_confidence != null ? "verifier ✓" : null, c && !c.grounded ? "quote not found" : null];
  return parts.filter(Boolean).join(" · ") || (c ? "cited" : "no citation");
}

/** The question the review dock asks about a row. */
export function questionFor(r: { field: string; value: string; period: string | null; notFound: boolean; accepted?: string; companyLevel?: boolean }): string {
  const field = r.field.toLowerCase();
  const period = r.period ? ` for ${r.period}` : "";
  if (r.companyLevel) return `${r.field}: ${r.value}`;
  if (r.accepted !== undefined) return `Replace the accepted ${r.accepted} with ${r.value} for ${field}?`;
  if (r.notFound) return `Is ${field}${period} really not disclosed?`;
  return `Is ${r.value} the ${field}${period}?`;
}

const VALUE_LABELS = { approve: "Approve", correct: "Edit", reject: "Reject" } as const;
// A not-found value is either right (approve: confirmed not disclosed) or wrong (correct: the value the source gives).
const NOT_FOUND_LABELS = { approve: "Confirm not disclosed", correct: "Enter value" } as const;
const CONFLICT_LABELS = { reject: "Keep accepted", approve: "Accept new" } as const;
type Decision = "approve" | "correct" | "reject";

/** The words of the decision buttons for a row and which decisions it offers; a whole-company row keeps the kind's own. */
export function decisionOptions(r: { notFound: boolean; accepted?: string; companyLevel?: boolean }): { labels?: Partial<Record<Decision, string>>; choices?: Decision[] } {
  if (r.companyLevel) return {};
  if (r.accepted !== undefined) return { labels: CONFLICT_LABELS, choices: ["reject", "approve"] };
  if (r.notFound) return { labels: NOT_FOUND_LABELS, choices: ["approve", "correct"] };
  return { labels: VALUE_LABELS, choices: ["approve", "correct", "reject"] };
}
