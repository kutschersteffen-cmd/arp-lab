// Theme results: the Run quality box and calibrated confidence (spec theme-precision-scorecard, v1 #769).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { api } from "../src/api/client";
import { ThemeBuilder } from "../src/pages/ThemeBuilder";
import type { CompanyMatch, RunQuality } from "../src/types";

function match(name: string, confidence: number, calibrated: number | null): CompanyMatch {
  return {
    company_id: name, name, activity_id: "a1", activity_name: "Grid", verdict: "include",
    exposure_estimate: "significant", confidence, calibrated_confidence: calibrated, adjudicator_rationale: "",
    citations: [], flagged_for_review: false, generated_at: "2026-01-01T00:00:00Z",
  };
}

const quality: RunQuality = {
  set_id: "s1", taxonomy_id: "t1", taxonomy_version: 2, created_at: "2026-01-01T00:00:00Z", holdout_companies: 12,
  precision: 0.875, recall_core: null, recall_peripheral: 0.5, quotes_found: 0.904,
};

function setup(qualityResult: Promise<RunQuality>) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } })));
  vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
  vi.spyOn(api, "getThemeLayers").mockRejectedValue(new Error("500 no layers"));
  vi.spyOn(api, "getThemeQuality").mockReturnValue(qualityResult);
  vi.spyOn(api, "getThemeResults").mockResolvedValue({
    results: [match("Raw high", 0.9, 0.4), match("Calibrated high", 0.5, 0.8), match("No calibration", 0.6, null)],
  } as never);
  render(<ThemeBuilder initialRunId="r1" />);
}

function rowNames(): string[] {
  const table = screen.getByRole("combobox", { name: "Sort results" }).closest("section")!.querySelector("tbody")!;
  return [...table.querySelectorAll(":scope > tr")].map((tr) => tr.querySelector("td")!.textContent!.trim());
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("ThemeBuilder run quality", () => {
  it("shows the holdout scorecard and sorts by calibrated confidence where there is one", async () => {
    setup(Promise.resolve(quality));
    expect(await screen.findByText("0.88")).toBeTruthy();
    expect(screen.getByText("90%")).toBeTruthy();
    expect(screen.getByText("12 holdout companies")).toBeTruthy();
    expect(screen.getByText("n/a")).toBeTruthy(); // recall core not measured
    await screen.findByRole("combobox", { name: "Sort results" });
    expect(rowNames()).toEqual(["Calibrated high", "No calibration", "Raw high"]);
    fireEvent.change(screen.getByRole("combobox", { name: "Sort results" }), { target: { value: "confidence_desc" } });
    expect(rowNames()).toEqual(["Calibrated high", "No calibration", "Raw high"]);
    fireEvent.change(screen.getByRole("combobox", { name: "Sort results" }), { target: { value: "confidence_asc" } });
    expect(rowNames()).toEqual(["Raw high", "No calibration", "Calibrated high"]);
  });

  it("says when the run was never measured, and when the scorecard cannot load", async () => {
    setup(Promise.reject(new Error("404 No holdout scorecard for this run.")));
    expect(await screen.findByText("Not measured on a golden set yet.")).toBeTruthy();
    cleanup();
    setup(Promise.reject(new Error("500 boom")));
    expect(await screen.findByText("Run quality could not be loaded.")).toBeTruthy();
  });
});
