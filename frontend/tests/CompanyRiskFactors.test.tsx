// Company page Risk factors section (spec company-risk-facts AC-21..AC-25), against a stubbed API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { Company } from "../src/pages/Company";

const URL = "https://www.sec.gov/Archives/edgar/data/797468/000162828026009059/oxy-20251231.htm";
const RISKS = {
  filing: { doc_id: "sec-1", title: "Occidental Petroleum Corp. 10-K FY2025", source_url: URL, period_end: "2025-12-31" },
  risks: [
    { fact_id: 11, risk_id: "r1", heading: "Commodity prices move.", theme: "market", category: null,
      mitigations: [{ fact_id: 12, quote: "Management may hedge." }] },
    { fact_id: 13, risk_id: "r2", heading: "Rules change.", theme: "regulation", category: "GENERAL RISK FACTORS", mitigations: [] },
    { fact_id: 14, risk_id: "r3", heading: "Rules change again.", theme: "regulation", category: null, mitigations: [] },
  ],
};
const COMPANY = {
  id: "c1", name: "Occidental Petroleum Corp.", country: "US", sector: "Energy", isic_code: null, fiscal_year_end: null, regimes: [],
  identifiers: [], fact_counts: {}, open_review_items: 0, documents: 1, runs: 0, holders: [], holders_available: false,
};
const TRAIL = { fact_id: 11, company_id: "c1", field_id: "risk_factor", period_end: "2025-12-31", basis: "r1", versions: [] };

function stub(risks: unknown) {
  const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  const fetch = vi.fn(async (input: RequestInfo | URL) => {
    const u = String(input);
    if (u.includes("/risk-factors")) return json(risks);
    if (u.includes("/transition")) return json({ in_scope: false, reason: "not a steel company" });
    if (u.includes("/facts/11/trail")) return json(TRAIL);
    if (u.includes("/simulated-esg") || u.includes("/facts")) return json([]);
    return json(COMPANY);
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Risk factors section", () => {
  it("shows the meta line, the 10-K link, the risks and filters by theme", async () => {
    const fetch = stub(RISKS);
    render(<Company companyRef="TICKER:OXY" />);
    const section = (await screen.findByRole("heading", { name: "Risk factors" })).closest("section")!;
    await within(section).findByText("3 risks from the 10-K for the period ending 2025-12-31 · 1 with mitigations");
    expect(fetch.mock.calls.some(([u]) => String(u).endsWith("/api/companies/TICKER%3AOXY/risk-factors"))).toBe(true);
    const link = within(section).getByRole("link", { name: "Open 10-K on sec.gov" });
    expect([link.getAttribute("href"), link.getAttribute("target")]).toEqual([URL, "_blank"]);
    expect(within(section).getByText("“Commodity prices move.”")).toBeTruthy();
    expect(within(section).getByText("Mitigation: “Management may hedge.”")).toBeTruthy();
    expect(within(section).getByText("Regulation · GENERAL RISK FACTORS")).toBeTruthy();
    const select = within(section).getByLabelText("Theme") as HTMLSelectElement;
    expect([...select.options].map((o) => o.text)).toEqual(["All themes (3)", "Regulation (2)", "Market (1)"]);
    fireEvent.change(select, { target: { value: "regulation" } });
    expect(section.querySelectorAll(".risk-list > li")).toHaveLength(2);
  });

  it("shows 10 risks, then all of them, and 10 again after a theme change", async () => {
    const many = Array.from({ length: 12 }, (_, i) => ({ fact_id: 100 + i, risk_id: `r${i + 1}`, heading: `Risk ${i + 1}.`,
      theme: i < 11 ? "market" : "cyber", category: null, mitigations: [] }));
    stub({ ...RISKS, risks: many });
    render(<Company companyRef="TICKER:OXY" />);
    const section = (await screen.findByRole("heading", { name: "Risk factors" })).closest("section")!;
    await within(section).findByText("“Risk 1.”");
    expect(section.querySelectorAll(".risk-list > li")).toHaveLength(10);
    fireEvent.click(within(section).getByRole("button", { name: "Show all 12 risks" }));
    expect(section.querySelectorAll(".risk-list > li")).toHaveLength(12);
    expect(within(section).queryByRole("button", { name: /Show all/ })).toBeNull();
    fireEvent.change(within(section).getByLabelText("Theme"), { target: { value: "market" } });
    expect(section.querySelectorAll(".risk-list > li")).toHaveLength(10);
    expect(within(section).getByRole("button", { name: "Show all 11 risks" })).toBeTruthy();
  });

  it("opens the risk's trail", async () => {
    const fetch = stub(RISKS);
    Element.prototype.scrollIntoView = vi.fn(); // jsdom has none; the trail drawer scrolls its heading into view
    render(<Company companyRef="TICKER:OXY" />);
    fireEvent.click(await screen.findByRole("button", { name: "Trail of risk r1" }));
    await vi.waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes("/facts/11/trail"))).toBe(true));
  });

  it("renders nothing for a company without risks", async () => {
    const fetch = stub({ filing: null, risks: [] });
    render(<Company companyRef="TICKER:NONE" />);
    await screen.findByRole("heading", { name: "Facts" });
    await vi.waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes("/risk-factors"))).toBe(true));
    await vi.waitFor(() => expect(screen.queryByRole("heading", { name: "Risk factors" })).toBeNull());
  });

  it("shows an error in an alert", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => String(input).includes("/risk-factors")
      ? new Response("boom", { status: 500 })
      : new Response(JSON.stringify(String(input).includes("/facts") || String(input).includes("esg") ? [] : COMPANY), { status: 200, headers: { "Content-Type": "application/json" } })));
    render(<Company companyRef="TICKER:OXY" />);
    const section = (await screen.findByRole("heading", { name: "Risk factors" })).closest("section")!;
    expect(await within(section).findByRole("alert")).toBeTruthy();
  });
});
