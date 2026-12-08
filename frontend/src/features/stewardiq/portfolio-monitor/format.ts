// Number formats and ledger rules for the Portfolio Monitor (spec stewardiq-portfolio-monitor-design D11).
import type { components } from "../../../api/schema.gen";

export type MonitorResponse = components["schemas"]["MonitorResponse"];
export type Issuer = components["schemas"]["Issuer"];
export type ChartSpec = components["schemas"]["PortfolioChartSpec"];

/** `EUR 1.23bn`, `EUR 12.3m`, `EUR 12.3k`, else `EUR 12`. */
export function formatEur(amount: number): string {
  const abs = Math.abs(amount);
  if (abs >= 1e9) return `EUR ${(amount / 1e9).toFixed(2)}bn`;
  if (abs >= 1e6) return `EUR ${(amount / 1e6).toFixed(1)}m`;
  if (abs >= 1e3) return `EUR ${(amount / 1e3).toFixed(1)}k`;
  return `EUR ${Math.round(amount)}`;
}

/** At most one decimal: 60 -> "60", 54.55 -> "54.6". */
export function formatNum(value: number | null | undefined): string {
  if (value === null || value === undefined) return "–";
  return value.toLocaleString("en-GB", { maximumFractionDigits: 1 });
}

export const formatPct = (value: number): string => `${value.toFixed(1)}%`;

/** A chart value in its unit. */
export function formatValue(value: number, unit: string): string {
  if (unit === "EUR") return formatEur(value);
  if (unit === "score" || unit === "count") return formatNum(value);
  return `${formatNum(value)} ${unit}`;
}

export type SortKey = "exposure_eur" | "financed_emissions_ktco2e" | "waci_tco2e_per_eur_m" | "composite_risk_score" | "walk_talk_gap";
export type Sort = { key: SortKey; dir: "desc" | "asc" };

/** A header click: a new column sorts descending, the same column again flips to ascending (and back). */
export function nextSort(current: Sort, key: SortKey): Sort {
  return current.key === key ? { key, dir: current.dir === "desc" ? "asc" : "desc" } : { key, dir: "desc" };
}

/** Sorted by `sort`, nulls last both ways; ties keep the server order (exposure, then name). */
export function sortIssuers(issuers: readonly Issuer[], sort: Sort): Issuer[] {
  return [...issuers].sort((a, b) => {
    const x = a[sort.key] ?? null;
    const y = b[sort.key] ?? null;
    if (x === null && y === null) return 0;
    if (x === null) return 1;
    if (y === null) return -1;
    return sort.dir === "desc" ? y - x : x - y;
  });
}

/** Case-insensitive substring match on the issuer name. */
export function searchIssuers(issuers: readonly Issuer[], query: string): Issuer[] {
  const q = query.trim().toLowerCase();
  return q ? issuers.filter((i) => i.issuer_name.toLowerCase().includes(q)) : [...issuers];
}
