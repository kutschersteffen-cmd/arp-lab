import test from "node:test";
import assert from "node:assert/strict";
import { riskMeta, themeLabel, themeOptions } from "../src/pages/company/riskFactors.ts";
import type { CompanyRiskFactors } from "../src/types.ts";

// OXY FY2025's themes in filing order (demo-data/us-risk-factors/views/OXY/2025.json)
const OXY = ["market", "regulation", "financial", "geopolitical", "regulation", "other", "regulation", "climate_transition", "market",
  "financial", "other", "water", "supply_chain", "financial", "regulation", "cyber", "financial"];
const risk = (i: number, theme: string, mitigations = 0) => ({
  fact_id: i, risk_id: `r${i}`, heading: `Risk ${i}`, theme, category: null,
  mitigations: Array.from({ length: mitigations }, (_, n) => ({ fact_id: 100 + n, quote: `q${n}` })),
});

test("themeLabel spaces underscores and capitalises the first letter", () => {
  assert.equal(themeLabel("climate_transition"), "Climate transition");
  assert.equal(themeLabel("market"), "Market");
});

test("themeOptions: count descending, then key alphabetically (AC-23)", () => {
  const opts = themeOptions(OXY.map((t, i) => risk(i + 1, t)));
  assert.deepEqual(opts.map((o) => `${o.label} (${o.count})`), [
    "Financial (4)", "Regulation (4)", "Market (2)", "Other (2)", "Climate transition (1)", "Cyber (1)", "Geopolitical (1)",
    "Supply chain (1)", "Water (1)",
  ]);
});

test("riskMeta counts risks with at least one mitigation", () => {
  const data: CompanyRiskFactors = {
    filing: { doc_id: "sec-1", title: "X 10-K FY2025", source_url: "https://www.sec.gov/x.htm", period_end: "2025-12-31" },
    risks: [risk(1, "market", 3), risk(2, "other", 0)],
  };
  assert.equal(riskMeta(data), "2 risks from the 10-K for the period ending 2025-12-31 · 1 with mitigations");
});
