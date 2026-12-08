import type { S } from "../../../types";

export type LedgerTab = S["LedgerOut"]["tab"];

/** The ten ledger tabs in display order; `id` is the API tab and the `?tab=` value. */
export const LEDGER_TABS: { id: LedgerTab; label: string }[] = [
  { id: "profile", label: "Profile & risks" },
  { id: "activities", label: "Activities & themes" },
  { id: "trends", label: "Trends" },
  { id: "finances", label: "Finances" },
  { id: "segments", label: "Segments" },
  { id: "relations", label: "Group & supply chain" },
  { id: "transition", label: "Transition" },
  { id: "stewardship", label: "Stewardship" },
  { id: "holdings", label: "Holdings" },
  { id: "sources", label: "Sources" },
];

/** The tab named by `?tab=`; an unknown or missing one is the first. */
export const ledgerTab = (v: string | null): LedgerTab => LEDGER_TABS.find((t) => t.id === v)?.id ?? "profile";

export const ledgerHref = (id: string): string => `#/companies/${encodeURIComponent(id)}`;

const grouped = (n: number): string => n.toLocaleString("en-US", { maximumFractionDigits: 2 });

/** `USD million` reads `USD m`; other units are shown as stored. */
const unitText = (unit: string | null): string => (unit ?? "").replace(/ million$/i, " m");

/** A number with its unit, e.g. `34,000 USD m`; a text value as it is. */
export function valueText(value: unknown, unit: string | null): string {
  if (value == null) return "—";
  return typeof value === "number" ? [grouped(value), unitText(unit)].filter(Boolean).join(" ") : String(value);
}

export const pctText = (p: number): string => `${p.toFixed(1)}%`;

/** `10-K FY2025`; the year is left out when the filing has none. */
export const filingText = (f: S["Filing"]): string => [f.doc_type, f.fiscal_year != null && `FY${f.fiscal_year}`].filter(Boolean).join(" ");

/** The URL when it is http(s), else null: a stored `javascript:` link must not become a href. */
export const webUrl = (u: string | null | undefined): string | null => (u && /^https?:\/\//i.test(u) ? u : null);

export const SERIES_LABEL: Record<string, string> = {
  revenue: "Revenue", capex: "Capex", rnd: "R&D", operating_income: "Operating income", free_cash_flow: "Free cash flow", net_debt: "Net debt",
};

const RELATION_OUT: Record<string, string> = { supplier_of: "Supplies", parent_of: "Parent of", ppa_supplier_of: "PPA supplier of" };
const RELATION_IN: Record<string, string> = { supplier_of: "Supplied by", parent_of: "Subsidiary of", ppa_supplier_of: "PPA customer of" };
export const relationText = (kind: string, dir: "out" | "in"): string => (dir === "out" ? RELATION_OUT : RELATION_IN)[kind] ?? kind.replace(/_/g, " ");
