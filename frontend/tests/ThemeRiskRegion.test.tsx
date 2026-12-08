// Risk exposure region on a risk theme run (spec theme-risk-mode, slice 4).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { ThemeBuilder } from "../src/pages/ThemeBuilder";
import type { RiskResults } from "../src/types";

const K: RiskResults = {
  topic: "Water scarcity",
  counts: { exposed_disclosed: 2, exposed_undisclosed: 1, not_exposed: 1, not_assessed: 0 },
  results: [
    {
      company_id: "ha", name: "Halden Beverages", label: "exposed_disclosed", channels: ["Operations"],
      disclosure: { term: "drought", quote: "Drought could stop production at two plants.", doc_id: "d1", where: "risk_section", page: 12 },
      mitigation: "stated", mitigation_quotes: ["We recycle water at both plants."],
    },
    { company_id: "os", name: "Ostra Gases", label: "exposed_undisclosed", channels: ["Operations", "Supply chain"], disclosure: null, mitigation: null, mitigation_quotes: [] },
    {
      company_id: "me", name: "Meridian Membranes", label: "exposed_disclosed", channels: ["Supply chain"],
      disclosure: { term: "water scarcity", quote: "Water scarcity is a risk for us.", doc_id: "d2", where: "document", page: null },
      mitigation: "none_stated", mitigation_quotes: [],
    },
    { company_id: "li", name: "Lindqvist Power", label: "not_exposed", channels: [], disclosure: null, mitigation: null, mitigation_quotes: [] },
  ],
};

function setup(params: Record<string, string>, risk: () => Promise<RiskResults>) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } })));
  vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
  vi.spyOn(api, "getThemeLayers").mockRejectedValue(new Error("500 no layers"));
  vi.spyOn(api, "getThemeQuality").mockRejectedValue(new Error("404 none"));
  vi.spyOn(api, "getThemeResults").mockImplementation(() => Promise.resolve({ results: [] } as never));
  vi.spyOn(api, "getRun").mockResolvedValue({
    run_id: "run_k", run_type: "theme", status: "completed", params, company_count: 4, completed_count: 4, failed_count: 0,
    review_count: 0, estimated_cost_usd: 0, input_tokens: 0, output_tokens: 0, cache_read_tokens: 0,
  } as never);
  const getRisk = vi.spyOn(api, "getThemeRisk").mockImplementation(risk);
  render(<ThemeBuilder initialRunId="run_k" />);
  return getRisk;
}

const region = () => screen.findByRole("region", { name: "Risk exposure" });
const rowTexts = (r: HTMLElement) =>
  [...r.querySelectorAll("tbody > tr")].map((tr) => [...tr.querySelectorAll("td")].map((td) => td.textContent));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Risk exposure region", () => {
  it("shows chips, note and one row per result in API order", async () => {
    setup({ mode: "risk", topic: "Water scarcity" }, () => Promise.resolve(K));
    const r = await region();
    await within(r).findByRole("table");
    expect(within(r).getAllByRole("button").map((b) => b.textContent)).toEqual(["Disclosed 2", "Not disclosed 1", "Not exposed 1"]);
    expect(r.textContent).toContain("“Not disclosed” means the company does not name the risk, but its documents show it is exposed.");
    expect([...r.querySelectorAll("th")].map((th) => th.textContent)).toEqual(["Company", "Exposure", "Channels", "Mitigation"]);
    expect(rowTexts(r)).toEqual([
      ["Halden Beverages", "Disclosed", "Operations", "stated"],
      ["Ostra Gases", "Not disclosed", "Operations, Supply chain", "–"],
      ["Meridian Membranes", "Disclosed", "Supply chain", "none"],
      ["Lindqvist Power", "Not exposed", "–", "–"],
    ]);
  });

  it("filters by one chip at a time and shows all rows when pressed again", async () => {
    setup({ mode: "risk" }, () => Promise.resolve(K));
    const r = await region();
    const chip = await within(r).findByRole("button", { name: "Not disclosed 1" });
    fireEvent.click(chip);
    expect(chip.getAttribute("aria-pressed")).toBe("true");
    expect(rowTexts(r).map((row) => row[0])).toEqual(["Ostra Gases"]);
    fireEvent.click(within(r).getByRole("button", { name: "Disclosed 2" }));
    expect(chip.getAttribute("aria-pressed")).toBe("false");
    expect(rowTexts(r).map((row) => row[0])).toEqual(["Halden Beverages", "Meridian Membranes"]);
    fireEvent.click(within(r).getByRole("button", { name: "Disclosed 2" }));
    expect(rowTexts(r)).toHaveLength(4);
  });

  it("expands a row into its disclosure, place and mitigations", async () => {
    setup({ mode: "risk" }, () => Promise.resolve(K));
    const r = await region();
    fireEvent.click(await within(r).findByText("Halden Beverages"));
    let detail = r.querySelector(".detail-cell")!.textContent!;
    expect(detail).toContain("Named as a risk: “Drought could stop production at two plants.”");
    expect(detail).toContain("Found in: risk section, page 12");
    expect(detail).toContain("Stated mitigation: “We recycle water at both plants.”");
    fireEvent.click(within(r).getByText("Meridian Membranes"));
    detail = r.querySelector(".detail-cell")!.textContent!;
    expect(detail).toContain("Found in: document text");
    expect(detail).not.toContain("page");
    fireEvent.click(within(r).getByText("Ostra Gases"));
    expect(r.querySelector(".detail-cell")!.textContent).toBe("Not named as a risk in the documents checked.");
  });

  it("says when no company has been assessed yet, and fetches again on Refresh results", async () => {
    const getRisk = setup({ mode: "risk" }, () => Promise.resolve({ ...K, results: [] }));
    const r = await region();
    expect(await within(r).findByText("No companies assessed yet.")).toBeTruthy();
    await vi.waitFor(() => expect(api.getThemeResults).toHaveBeenCalledTimes(1));
    await new Promise((resolve) => setTimeout(resolve, 0));
    const before = getRisk.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Refresh results" }));
    await vi.waitFor(() => expect(getRisk).toHaveBeenCalledTimes(before + 1));
  });

  it("says when the risk results fail to load", async () => {
    setup({ mode: "risk" }, () => Promise.reject(new Error("500 boom")));
    const r = await region();
    expect(await within(r).findByText("Risk results could not be loaded.")).toBeTruthy();
  });

  it("shows nothing and asks nothing for an activity run", async () => {
    const getRisk = setup({}, () => Promise.resolve(K));
    await screen.findByText("Run quality");
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByRole("region", { name: "Risk exposure" })).toBeNull();
    expect(getRisk).not.toHaveBeenCalled();
  });
});
