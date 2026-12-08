import type { CompanyRiskFactors } from "../../types";

type Risk = CompanyRiskFactors["risks"][number];

/** `climate_transition` → `Climate transition`. */
export function themeLabel(key: string): string {
  const s = key.replaceAll("_", " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** One option per theme present: count descending, then key alphabetically. */
export function themeOptions(risks: Risk[]): { key: string; label: string; count: number }[] {
  const counts = new Map<string, number>();
  for (const r of risks) counts.set(r.theme, (counts.get(r.theme) ?? 0) + 1);
  return [...counts]
    .sort(([a, n], [b, m]) => m - n || (a < b ? -1 : a > b ? 1 : 0))
    .map(([key, count]) => ({ key, label: themeLabel(key), count }));
}

export function riskMeta(data: CompanyRiskFactors): string {
  const n = data.risks.length;
  const m = data.risks.filter((r) => r.mitigations.length > 0).length;
  return `${n} ${n === 1 ? "risk" : "risks"} from the 10-K for the period ending ${data.filing?.period_end ?? "—"} · ${m} with mitigations`;
}
