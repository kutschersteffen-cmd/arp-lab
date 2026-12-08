// Company page identifiers: the internal MERGED_INTO alias (left by `arp db companies merge`) is not shown.
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { Company } from "../src/pages/Company";

const COMPANY = {
  id: "c1", name: "Kinder Morgan", country: "US", sector: "Energy", isic_code: null, fiscal_year_end: null, regimes: [],
  identifiers: [
    { scheme: "ISIN", value: "US49456B1017", valid_from: "2026-11-29", valid_to: null },
    { scheme: "MERGED_INTO", value: "50A8DF2D-CFFA-44F3-91E2-CEE0F3F0B9CF", valid_from: "2026-12-06", valid_to: null },
    { scheme: "USER", value: "KMI-OWN", valid_from: "2026-12-06", valid_to: null },
    { scheme: "UNIVERSE", value: "KMI-UNIV", valid_from: "2026-12-06", valid_to: null },
  ],
  fact_counts: {}, open_review_items: 0, documents: 0, runs: 0, holders: [], holders_available: false,
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("lists the ISIN but not the merge alias, the user's own id or a universe ref", async () => {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const body = String(input).includes("/transition") ? { in_scope: false, reason: "n/a" } : String(input).includes("/risk-factors") ? { risks: [] } : String(input).match(/\/(facts|simulated-esg)/) ? [] : COMPANY;
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  render(<Company companyRef="TICKER:KMI" />);
  expect(await screen.findByText("US49456B1017")).toBeTruthy();
  expect(screen.queryByText("MERGED_INTO")).toBeNull();
  expect(screen.queryByText("KMI-OWN")).toBeNull();
  expect(screen.queryByText("KMI-UNIV")).toBeNull();
});
