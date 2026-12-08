import { describe, expect, it } from "vitest";
import {
  formatEur,
  formatNum,
  formatPct,
  formatValue,
  nextSort,
  searchIssuers,
  sortIssuers,
  type Issuer,
} from "../src/features/stewardiq/portfolio-monitor/format";

const issuer = (name: string, composite: number | null, exposure: number): Issuer =>
  ({
    company_id: name,
    issuer_name: name,
    sector: "S",
    region: "R",
    exposure_eur: exposure,
    equity_eur: exposure,
    fixed_income_eur: 0,
    portfolios_holding: 1,
    portfolio_ids: ["P1"],
    waci_tco2e_per_eur_m: null,
    financed_emissions_ktco2e: 0,
    walk_talk_gap: 0,
    composite_risk_score: composite,
    active_engagement_id: null,
    is_hotspot: false,
    programme_gaps: {},
  }) as Issuer;

describe("portfolio monitor formats", () => {
  it("writes EUR compactly and never another currency", () => {
    expect(formatEur(1_234_000_000)).toBe("EUR 1.23bn");
    expect(formatEur(200_000_000)).toBe("EUR 200.0m");
    expect(formatEur(12_300)).toBe("EUR 12.3k");
    expect(formatEur(12)).toBe("EUR 12");
    expect(formatValue(5e7, "EUR")).toBe("EUR 50.0m");
    expect(formatValue(60, "ktCO2e")).toBe("60 ktCO2e");
  });
  it("rounds to one decimal and shows a dash for null", () => {
    expect(formatNum(54.55)).toBe("54.6");
    expect(formatNum(null)).toBe("–");
    expect(formatPct(25)).toBe("25.0%");
  });
});

describe("issuer ledger", () => {
  const rows = [issuer("Alpha Power", 80, 3), issuer("Beta Steel", 50, 2), issuer("Gamma Soft", null, 1)];
  it("sorts descending, then ascending, nulls last both ways", () => {
    const first = nextSort({ key: "exposure_eur", dir: "desc" }, "composite_risk_score");
    expect(sortIssuers(rows, first).map((i) => i.issuer_name)).toEqual(["Alpha Power", "Beta Steel", "Gamma Soft"]);
    const second = nextSort(first, "composite_risk_score");
    expect(second.dir).toBe("asc");
    expect(sortIssuers(rows, second).map((i) => i.issuer_name)).toEqual(["Beta Steel", "Alpha Power", "Gamma Soft"]);
  });
  it("searches by issuer name, case-insensitive", () => {
    expect(searchIssuers(rows, "GAM").map((i) => i.issuer_name)).toEqual(["Gamma Soft"]);
    expect(searchIssuers(rows, " ")).toHaveLength(3);
  });
});
