// Theme Builder result first (spec rd-lab-target-state D5 to D8): step bar, counts, chips and the company panel.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { ThemeBuilder } from "../src/pages/ThemeBuilder";
import { ThemeStepBar } from "../src/components/ThemeStepBar";
import type { CompanyMatch } from "../src/types";

function match(name: string, verdict: CompanyMatch["verdict"], extra: Partial<CompanyMatch> = {}): CompanyMatch {
  return {
    company_id: name, name, activity_id: "a1", activity_name: "Grid", verdict, exposure_estimate: "significant", confidence: 0.8,
    adjudicator_rationale: `${name} rationale`, citations: [], flagged_for_review: false, generated_at: "2026-01-01T00:00:00Z", ...extra,
  };
}

const opinion = (stance: string) => ({ stance, rationale: `${stance} because`, citations: [], exposure_estimate: "minor" as const });
const manifest = { run_id: "r1", run_type: "theme", status: "completed", params: {}, company_count: 3, completed_count: 3, failed_count: 0, review_count: 1, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0 };

function setup(results: CompanyMatch[], onSendToArgus?: (path: string) => Promise<void>, params: Record<string, unknown> = {}) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } })));
  vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
  vi.spyOn(api, "getThemeLayers").mockRejectedValue(new Error("500 no layers"));
  vi.spyOn(api, "getThemeQuality").mockRejectedValue(new Error("404 none"));
  vi.spyOn(api, "getRun").mockResolvedValue({ ...manifest, params } as never);
  vi.spyOn(api, "getThemeResults").mockResolvedValue({ results } as never);
  render(<ThemeBuilder initialRunId="r1" onSendToArgus={onSendToArgus} />);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const tableNames = () => [...document.querySelectorAll("tbody > tr")].map((tr) => tr.querySelector("td")!.textContent!.trim());

describe("Theme Builder result first", () => {
  it("AC-23: the step bar marks one current step", () => {
    render(<ThemeStepBar states={["done", "done", "done", "active", "open"]} />);
    const bar = screen.getByRole("navigation", { name: "Theme Builder steps" });
    const items = within(bar).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual(["Spot", "Define", "Match", "Review", "Report"]);
    expect(items.filter((li) => li.getAttribute("aria-current") === "step").map((li) => li.textContent)).toEqual(["Review"]);
  });

  it("AC-18, AC-24, AC-27: step bar above the table, counts line and chips from the results", async () => {
    setup([match("A", "include"), match("B", "exclude"), match("C", "uncertain"), match("D", "include", { flagged_for_review: true })]);
    expect(await screen.findByText("4 screened · 2 exposed · 1 excluded · 1 uncertain")).toBeTruthy();
    const bar = screen.getByRole("navigation", { name: "Theme Builder steps" });
    const table = document.querySelector("table")!;
    expect(bar.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByRole("button", { name: "Needs me 2" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Exposed 2" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Excluded 1" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "All 4" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByRole("combobox", { name: "Filter by verdict" })).toBeNull();
  });

  it("AC-28: a chip shows the rows of its companies and keeps the All number", async () => {
    setup([match("A", "include"), match("B", "exclude"), match("C", "uncertain")]);
    await screen.findByRole("button", { name: "Exposed 1" });
    fireEvent.click(screen.getByRole("button", { name: "Exposed 1" }));
    expect(screen.getByRole("button", { name: "Exposed 1" }).getAttribute("aria-pressed")).toBe("true");
    expect(tableNames()).toEqual(["A"]);
    fireEvent.click(screen.getByRole("button", { name: "Needs me 1" }));
    expect(tableNames()).toEqual(["C"]);
    expect(screen.getByRole("button", { name: "All 3" })).toBeTruthy();
  });

  it("AC-29, AC-30, AC-31: a row opens the company panel with Source, Debate and Checks; Close and Escape shut it", async () => {
    setup([match("A", "include", { advocate: opinion("supports"), opposing: opinion("doubts"), calibrated_confidence: 0.8 })]);
    fireEvent.click(await screen.findByRole("cell", { name: "A" }));
    const panel = screen.getByRole("complementary", { name: "Company detail" });
    const tabs = within(panel).getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["Source", "Debate", "Checks"]);
    expect(tabs[0].getAttribute("aria-selected")).toBe("true");
    expect(within(panel).getByText("Nothing recorded for this company.")).toBeTruthy();
    fireEvent.click(within(panel).getByRole("tab", { name: "Debate" }));
    for (const text of ["supports because", "doubts because", "A rationale", "Confidence: correct 8 in 10 at this level"]) expect(within(panel).getByText(text)).toBeTruthy();
    fireEvent.click(within(panel).getByRole("button", { name: "Close company detail" }));
    expect(screen.queryByRole("complementary", { name: "Company detail" })).toBeNull();
    fireEvent.click(screen.getByRole("cell", { name: "A" }));
    expect(within(screen.getByRole("complementary", { name: "Company detail" })).getByRole("tab", { name: "Source" }).getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("complementary", { name: "Company detail" })).toBeNull();
  });

  it("AC-32: Escape closes an open source first and leaves the company panel", async () => {
    const citation = { doc_id: "d1", doc_type: "10-K", quote: "Revenue rose", grounded: true, company_id: "A", source_filename: "r.pdf", source_url: null, page: null, sheet: null, match_method: "exact" };
    setup([match("A", "include", { citations: [citation] as never })]);
    fireEvent.click(await screen.findByRole("cell", { name: "A" }));
    fireEvent.click(screen.getByRole("button", { name: "view source" }));
    expect(document.querySelector(".split-review .source-panel")).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(document.querySelector(".source-panel")).toBeNull();
    expect(screen.getByRole("complementary", { name: "Company detail" })).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("complementary", { name: "Company detail" })).toBeNull();
  });

  it("AC-33: run quality and run progress follow the table, and the form sits in a closed details", async () => {
    setup([match("A", "include")]);
    await screen.findByRole("cell", { name: "A" });
    const table = document.querySelector("table")!;
    const quality = screen.getByRole("heading", { name: "Run quality" });
    const progress = await screen.findByRole("button", { name: "Refresh results" });
    const details = screen.getByText("Theme definition and run settings").closest("details")!;
    const follows = (a: Node, b: Node) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(follows(table, quality) && follows(quality, progress) && follows(progress, details)).toBe(true);
    expect(details.open).toBe(false);
    expect(details.querySelector("summary")!.textContent).toBe("Theme definition and run settings");
    expect(within(details).getByRole("heading", { name: "1. Define the theme" })).toBeTruthy();
  });

  it("Checks shows revenue, CapEx and structural exposure; Debate and Checks say when nothing is recorded", async () => {
    const metric = (value_pct: number | null, source: "catalogue" | "unresolved", labels: string[]) => ({ value_pct, source, confidence: 1, matched_catalogue_labels: labels, notes: "" });
    const io = { company_id: "A", isic_code: "2710", isic_label: "Electrical equipment", upstream_exposure: 0.25, downstream_exposure: 0.5, core_sector: true, io_edition: "WIOD 2016", generated_at: "" };
    setup([
      match("A", "include", {
        ticker: "AAA", indirect_exposure: io,
        revenue_exposure: { activity_id: "a1", revenue: metric(0.42, "catalogue", ["Grid sales"]), capex: metric(null, "unresolved", []), sector_relevant: true },
      }),
      match("B", "exclude", { adjudicator_rationale: "" }),
    ]);
    fireEvent.click(await screen.findByRole("cell", { name: /^A/ }));
    const panel = screen.getByRole("complementary", { name: "Company detail" });
    expect(within(panel).getByRole("heading", { name: /A.*\(AAA\)/ })).toBeTruthy();
    fireEvent.click(within(panel).getByRole("tab", { name: "Checks" }));
    for (const text of [/Revenue: 42\.0% \(catalogue\) — Grid sales/, /CapEx: unresolved \(unresolved\)/, /Sector-relevant to this company: yes/, /Upstream exposure: 25\.0%/, /Downstream exposure: 50\.0%/, /Computed from WIOD 2016/, "core sector"]) {
      expect(within(panel).getByText(text)).toBeTruthy();
    }
    fireEvent.click(screen.getByRole("cell", { name: "B" }));
    expect(within(screen.getByRole("complementary", { name: "Company detail" })).getByText("Nothing recorded for this company.")).toBeTruthy();
    fireEvent.click(within(screen.getByRole("complementary", { name: "Company detail" })).getByRole("tab", { name: "Debate" }));
    expect(within(screen.getByRole("complementary", { name: "Company detail" })).getByText("Nothing recorded for this company.")).toBeTruthy();
  });

  it("shows the Structural column only when a shown row has structural exposure", async () => {
    const io = { company_id: "A", isic_code: "2710", isic_label: "", upstream_exposure: 0.25, downstream_exposure: 0.5, core_sector: true, io_edition: "", generated_at: "" };
    setup([match("A", "include"), match("B", "exclude")]);
    await screen.findByRole("cell", { name: "A" });
    expect(screen.queryByRole("columnheader", { name: "Structural" })).toBeNull();
    cleanup();
    setup([match("A", "include", { indirect_exposure: io })]);
    expect(await screen.findByRole("columnheader", { name: "Structural" })).toBeTruthy();
  });

  it("saves the shown companies as a universe and hands it to Argus", async () => {
    const send = vi.fn().mockResolvedValue(undefined);
    vi.spyOn(api, "universeFromCompanies").mockResolvedValue({ path: "u.json", company_count: 1, sample: [] } as never);
    setup([match("A", "include")], send);
    fireEvent.click(await screen.findByRole("button", { name: "Save 1 company as a universe" }));
    expect(await screen.findByText("Saved 1 company as a universe.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Argus/ }));
    await waitFor(() => expect(send).toHaveBeenCalledWith("u.json"));
  });

  it("hands Argus the schema revision of the run that produced the shortlist", async () => {
    const send = vi.fn().mockResolvedValue(undefined);
    vi.spyOn(api, "universeFromCompanies").mockResolvedValue({ path: "u.json", company_count: 1, sample: [] } as never);
    setup([match("A", "include")], send, { extraction_schema_id: "sch_grid_v1", extraction_schema_version: 2 });
    fireEvent.click(await screen.findByRole("button", { name: "Save 1 company as a universe" }));
    fireEvent.click(await screen.findByRole("button", { name: /Argus/ }));
    await waitFor(() => expect(send).toHaveBeenCalledWith("u.json", { schema_id: "sch_grid_v1", version: 2 }));
  });

  it("AC-34: with no run the page is the form, with no step bar and no details", () => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    render(<ThemeBuilder />);
    expect(screen.getByRole("heading", { name: "1. Define the theme" })).toBeTruthy();
    expect(screen.queryByRole("navigation", { name: "Theme Builder steps" })).toBeNull();
    expect(screen.queryByText("Theme definition and run settings")).toBeNull();
  });
});

describe("Theme Builder head", () => {
  it("AC-65, AC-66: the R&D Lab drawing sits before the title, with and without a run", async () => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    render(<ThemeBuilder />);
    const drawing = document.querySelector('[data-workspace-drawing="rdLab"]')!;
    const h1 = screen.getByRole("heading", { level: 1, name: "Theme Builder" });
    expect(document.querySelectorAll('[data-workspace-drawing="rdLab"]')).toHaveLength(1);
    expect(drawing.compareDocumentPosition(h1) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    cleanup();
    setup([match("A", "include")]);
    await screen.findByRole("cell", { name: "A" });
    expect(document.querySelectorAll('[data-workspace-drawing="rdLab"]')).toHaveLength(1);
  });
});
