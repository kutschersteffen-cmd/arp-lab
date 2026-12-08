import { toCsv } from "./board";
import type { CompanyRating, Ledger } from "../types";

// The Argus company ledger (#/argus/ledger/<company>): one company's approved values by year.

export const ledgerHref = (companyId: string) => `#/argus/ledger/${encodeURIComponent(companyId)}`;

/** The id the ratings API knows the company by: `isin_<ISIN>` where it has an ISIN. Without one it is the ledger's company id, which only matches when that is the fact-store id (a ticker-keyed demo duplicate finds no rating). */
export const issuerRef = (l: Ledger): string => (l.isin ? `isin_${l.isin}` : l.company_id);

/** The verdict screen of one company in one ratified rating version. */
export const verdictHref = (r: CompanyRating, ref: string) =>
  `#/argus/ratings/${encodeURIComponent(r.rating_id)}/v/${r.version}/company/${encodeURIComponent(ref)}`;

/** The year columns, oldest first. */
export const ledgerYears = (l: Ledger): string[] => [...new Set(l.rows.flatMap((r) => Object.keys(r.values)))].sort();

/** A value as the table shows it: thousands separated, but a year-like whole number (a coal exit year) as it is. */
export function cellText(v: Ledger["rows"][number]["values"][string] | undefined): string {
  if (v === null || v === undefined) return "open";
  if (typeof v !== "number") return String(v);
  return Number.isInteger(v) && v >= 1900 && v <= 2100 ? String(v) : v.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

/** `field,2023,2024,2025,change,last_run`, one line per field; a year with no value is empty. */
export function ledgerCsv(l: Ledger): string {
  const years = ledgerYears(l);
  return toCsv(["field", ...years, "change", "last_run"], l.rows.map((r) => [r.field, ...years.map((y) => { const v = r.values[y]; return v === null || v === undefined ? null : typeof v === "number" ? v : String(v); }), r.change, r.last_run]));
}

/** The CHANGE cell: the server's signed percent, `same` for none, a dash when it cannot say. */
export const changeText = (change: string | null): string => (change === null ? "–" : /^[+-]0 %$/.test(change) ? "same" : change);

/** `RWEG · LEI 5299…C940 · DE · Utilities · 3 runs`: what is known of the company, then how many runs hold its values. */
export function metaLine(l: Ledger): string {
  const lei = l.lei && l.lei.length > 8 ? `${l.lei.slice(0, 4)}…${l.lei.slice(-4)}` : l.lei;
  return [l.ticker, lei && `LEI ${lei}`, l.country, l.sector, `${l.runs.length} ${l.runs.length === 1 ? "run" : "runs"}`].filter(Boolean).join(" · ");
}

/** The points of a row that has numbers in at least two years, else null (nothing to draw). */
export function series(r: Ledger["rows"][number], years: string[]): { year: string; value: number }[] | null {
  const pts = years.flatMap((year) => { const v = r.values[year]; return typeof v === "number" ? [{ year, value: v }] : []; });
  return pts.length >= 2 ? pts : null;
}
