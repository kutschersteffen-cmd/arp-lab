// Theme catalog slice 6 (spec theme-catalog): AC-36, AC-37, AC-39, AC-50, AC-51 against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { TaxonomyLibrary } from "../src/pages/TaxonomyLibrary";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const candidate = (candidate_id: string, name: string, status: string, taxonomy_id: string | null, sources: number) => ({
  candidate_id, name, description: "", wikidata_id: null, status, taxonomy_id, merged_into: null, error: null, created_at: "2026-12-05T10:00:00Z",
  sources: Array.from({ length: sources }, (_, i) => ({ source: `S${i}`, url: "" })),
});
const CANDIDATES = [
  candidate("tc_1", "Hydrogen", "candidate", null, 2),
  candidate("tc_2", "Offshore wind", "drafted", "tax_wind", 1),
  candidate("tc_3", "Heat pumps", "drafted", "tax_heat", 3),
];
const GAPS = {
  uncovered: [{ sector: "Air transport (62)", nace2_codes: ["51"] }, { sector: "Fishing", nace2_codes: ["03"] }],
  covered: 161, total: 163,
};
const TAXONOMY = {
  taxonomy_id: "tax_wind", name: "Offshore wind", derivation_method: "manual", version: 1, status: "draft", ratified_by: null,
  source_notes: "From theme catalog tc_2", theme: { name: "Offshore wind", description: "", activities: [] },
};

beforeEach(() => {
  vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [TAXONOMY] } as never);
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
    const url = new URL(urlOf(input), "http://localhost");
    if (url.pathname === "/api/theme-catalog/gaps") return json(GAPS);
    const status = url.searchParams.get("status");
    return json({ candidates: CANDIDATES.filter((c) => !status || c.status === status) });
  }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const renderCatalog = () => render(<QueryClientProvider client={createQueryClient()}><TaxonomyLibrary catalog /></QueryClientProvider>);

describe("theme catalog page", () => {
  it("AC-36: one row per candidate with name, status and source count", async () => {
    renderCatalog();
    const rows = await screen.findAllByRole("row");
    expect(rows.slice(1).map((r) => Array.from(r.querySelectorAll("td")).slice(0, 3).map((td) => td.textContent))).toEqual([
      ["Hydrogen", "candidate", "2"],
      ["Offshore wind", "drafted", "1"],
      ["Heat pumps", "drafted", "3"],
    ]);
  });

  it("AC-37: the status filter keeps the drafted rows", async () => {
    renderCatalog();
    await screen.findByText("Hydrogen");
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "drafted" } });
    await waitFor(() => expect(screen.queryByText("Hydrogen")).toBeNull());
    expect(screen.getAllByRole("row")).toHaveLength(3);
  });

  it("AC-50: a drafted row links to its taxonomy, a candidate row has no link", async () => {
    renderCatalog();
    const wind = (await screen.findByText("Offshore wind")).closest("tr")!;
    expect(within(wind).getByRole("link").getAttribute("href")).toBe("#/taxonomy/open/tax_wind");
    expect(within(screen.getByText("Hydrogen").closest("tr")!).queryByRole("link")).toBeNull();
  });

  it("AC-51: one entry per uncovered sector with its NACE codes, then the covered line", async () => {
    renderCatalog();
    const list = await screen.findByRole("list", { name: "Uncovered sectors" });
    expect(Array.from(list.querySelectorAll("li")).map((li) => li.textContent)).toEqual(["Air transport (62) NACE 51", "Fishing NACE 03"]);
    expect(screen.getByText("161 of 163 sectors covered")).toBeTruthy();
  });
});

describe("taxonomy library routes", () => {
  it("AC-39: the library list renders as before and the catalog is only a tab", async () => {
    render(<QueryClientProvider client={createQueryClient()}><TaxonomyLibrary /></QueryClientProvider>);
    expect(await screen.findByText("Offshore wind")).toBeTruthy();
    expect(screen.queryByText("Theme candidates")).toBeNull();
    expect(screen.getByRole("button", { name: "Theme catalog" })).toBeTruthy();
  });

  it("AC-50: #/taxonomy/open/<id> expands that taxonomy's row", async () => {
    render(<QueryClientProvider client={createQueryClient()}><TaxonomyLibrary openId="tax_wind" /></QueryClientProvider>);
    expect(await screen.findByText("From theme catalog tc_2")).toBeTruthy();
    expect(screen.getByLabelText("Version notes")).toBeTruthy();
  });
});

describe("catalog states and tabs", () => {
  it("only a drafted row links to its taxonomy, and the link names the candidate", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) =>
      json(urlOf(input).includes("/gaps") ? { uncovered: [], covered: 0, total: 0 } : { candidates: [candidate("tc_9", "Old name", "merged", "tax_old", 1), CANDIDATES[1]] })));
    renderCatalog();
    expect((await screen.findByRole("link", { name: "Open taxonomy Offshore wind" })).getAttribute("href")).toBe("#/taxonomy/open/tax_wind");
    // the head's "R&D Lab" breadcrumb is a link too; only taxonomy links count here
    expect(screen.getAllByRole("link").filter((a) => a.getAttribute("href")?.startsWith("#/taxonomy/"))).toHaveLength(1);
  });

  it("says so while loading and when the catalog is empty", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) =>
      json(urlOf(input).includes("/gaps") ? { uncovered: [], covered: 0, total: 0 } : { candidates: [] })));
    renderCatalog();
    expect(screen.getByText("Loading the catalog…")).toBeTruthy();
    expect(screen.getByText("Loading the sector gaps…")).toBeTruthy();
    expect(await screen.findByText(/No candidates yet/)).toBeTruthy();
  });

  it("shows an error for each list that fails to load", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => json({ detail: "boom" }, 500)));
    renderCatalog();
    expect((await screen.findByText(/The catalog could not be loaded/)).textContent).toContain("boom");
    expect((await screen.findByText(/The sector gaps could not be loaded/)).textContent).toContain("boom");
  });

  it("the tabs move the address: Theme catalog to #/taxonomy/catalog, any other tab back to #/taxonomy", async () => {
    window.location.hash = "#/taxonomy";
    const view = render(<QueryClientProvider client={createQueryClient()}><TaxonomyLibrary /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Theme catalog" }));
    expect(window.location.hash).toBe("#/taxonomy/catalog");
    expect(await screen.findByText("Theme candidates")).toBeTruthy();
    view.rerender(<QueryClientProvider client={createQueryClient()}><TaxonomyLibrary catalog /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "New taxonomy" }));
    expect(window.location.hash).toBe("#/taxonomy");
    expect(screen.queryByText("Theme candidates")).toBeNull();
  });

  it("leaving the catalog address (Back) returns to the Library tab", async () => {
    const tree = (catalog: boolean) => <QueryClientProvider client={createQueryClient()}><TaxonomyLibrary catalog={catalog} /></QueryClientProvider>;
    const view = render(tree(true));
    expect(await screen.findByText("Theme candidates")).toBeTruthy();
    view.rerender(tree(false));
    await waitFor(() => expect(screen.queryByText("Theme candidates")).toBeNull());
    expect(screen.getByRole("button", { name: "Library" }).getAttribute("aria-pressed")).toBe("true");
  });
});
