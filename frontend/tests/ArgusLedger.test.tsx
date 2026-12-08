// Argus company ledger (spec argus-target-state, slice 7): values by year, the runs that hold them, CSV, company switch.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { ArgusLedger } from "../src/pages/ArgusLedger";
import { ArgusResults } from "../src/pages/ArgusResults";
import { cellText, changeText, ledgerCsv, metaLine, series } from "../src/lib/argusLedger";
import type { ArgusFlow, Ledger } from "../src/types";

const LEDGER: Ledger = {
  company_id: "rwe", name: "RWE", ticker: null, lei: null, isin: null, cik: null, country: null, sector: null,
  rows: [
    { field: "Total capex", values: { "2023": 8690, "2024": 11320, "2025": 11887 }, change: "+5 %", last_run: "29 Nov" },
    { field: "Total R&D spend", values: { "2023": 33, "2024": 41, "2025": null }, change: null, last_run: "12 Oct" },
  ],
  runs: [{ run_id: "r2", label: "Capex v2", date: "29 Nov" }, { run_id: "r1", label: "Capex v1", date: "12 Oct" }],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const RATING = { rating_id: "r_1", name: "Climate rating", version: 2, letter: "AA", score: 81.5, provisional: false };

beforeEach(() => {
  vi.spyOn(api, "getRatingsByCompany").mockResolvedValue([]);
});

describe("Argus company ledger", () => {
  it("shows the company, the KPIs and the table by year with open cells", async () => {
    vi.spyOn(api, "getArgusLedger").mockResolvedValue(LEDGER);
    render(<ArgusLedger companyId="rwe" />);
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("RWE");
    expect([...document.querySelectorAll(".argus-ledger-kpis > div")].map((d) => d.textContent)).toEqual(["Approved values2", "Runs2", "Last run29 Nov"]);
    const table = screen.getByRole("table", { name: "Approved values over time" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Field", "2023", "2024", "2025", "Change"]);
    const rows = within(table).getAllByRole("row").slice(1).map((r) => [...r.children].map((c) => c.textContent));
    expect(rows).toEqual([
      ["Total capex", "8,690", "11,320", "11,887", "+5 %"],
      ["Total R&D spend", "33", "41", "open", "–"],
    ]);
    expect(screen.getByRole("img", { name: "2023: 8,690, 2024: 11,320, 2025: 11,887" })).toBeTruthy();
  });

  it("has the tabs Values and Runs only, and the Runs tab links each run to its review", async () => {
    vi.spyOn(api, "getArgusLedger").mockResolvedValue(LEDGER);
    render(<ArgusLedger companyId="rwe" />);
    await screen.findByRole("heading", { level: 1 });
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Values", "Runs"]);
    expect(screen.queryByRole("button", { name: /Excel/ })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Runs" }));
    const runs = screen.getByRole("list", { name: "Runs with RWE" });
    expect(within(runs).getAllByRole("link").map((a) => [a.getAttribute("href"), a.textContent])).toEqual([
      ["#/argus/review/r2", "r2Capex v229 Nov"], ["#/argus/review/r1", "r1Capex v112 Oct"],
    ]);
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("shows a dash for Last run when no run holds a value", async () => {
    vi.spyOn(api, "getArgusLedger").mockResolvedValue({ ...LEDGER, rows: [], runs: [] });
    render(<ArgusLedger companyId="rwe" />);
    await screen.findByRole("heading", { level: 1 });
    expect(document.querySelectorAll(".argus-ledger-kpis > div")[2].textContent).toBe("Last run—");
  });

  it("adds the company to a new draft with its identifiers and opens the flow's settings", async () => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "approver" as const });
    vi.spyOn(api, "getArgusLedger").mockResolvedValue({ ...LEDGER, name: "Acme", lei: "L1", isin: "I1", rows: [], runs: [] });
    vi.spyOn(api, "createArgusFlow").mockResolvedValue({ flow_id: "f9" } as never);
    const add = vi.spyOn(api, "addFlowCompanies").mockResolvedValue({} as never);
    render(<ArgusLedger companyId="C" />);
    fireEvent.click(await screen.findByRole("button", { name: "New extraction for Acme" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/f9/settings"));
    expect(add).toHaveBeenCalledWith("f9", { company: { name: "Acme", lei: "L1", isin: "I1" } });
  });

  it("links to all of the company's data by ISIN, else to the company list", async () => {
    const get = vi.spyOn(api, "getArgusLedger").mockResolvedValue({ ...LEDGER, isin: "DE0007037129" });
    const { unmount } = render(<ArgusLedger companyId="rwe" />);
    expect((await screen.findByRole("link", { name: "All company data" })).getAttribute("href")).toBe("#/companies/ISIN%3ADE0007037129");
    unmount();
    get.mockResolvedValue(LEDGER);
    render(<ArgusLedger companyId="rwe" />);
    expect((await screen.findByRole("link", { name: "All companies" })).getAttribute("href")).toBe("#/companies");
  });

  it("shows a transition-plan indicator's question beside its id, after the figures", async () => {
    vi.spyOn(api, "getArgusLedger").mockResolvedValue({ ...LEDGER, rows: [
      { field: "A_headline_1", values: { "2025": true }, change: null, last_run: "29 Nov" },
      LEDGER.rows[0],
    ] });
    vi.spyOn(api, "getTransitionPlanIndicators").mockResolvedValue([{ identifier: "A_headline_1", question: "Does the company report an absolute target?" }] as never);
    render(<ArgusLedger companyId="rwe" />);
    const cell = await screen.findByText(/Does the company report an absolute target\?/);
    expect(cell.textContent).toContain("A_headline_1");
    const names = within(screen.getByRole("table", { name: "Approved values over time" })).getAllByRole("row").slice(1).map((r) => r.children[0].textContent);
    expect(names[0]).toBe("Total capex");
  });

  it("downloads the table as CSV with field, the years, change and last_run in the first line", async () => {
    vi.spyOn(api, "getArgusLedger").mockResolvedValue(LEDGER);
    let blob: Blob | undefined;
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn((b: Blob) => ((blob = b), "blob:x")), revokeObjectURL: vi.fn() }));
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<ArgusLedger companyId="rwe" />);
    fireEvent.click(await screen.findByRole("button", { name: "Download CSV" }));
    expect((await blob!.text()).split("\n")[0]).toBe("field,2023,2024,2025,change,last_run");
  });

  it("lists matching companies after three letters and links each to its ledger", async () => {
    const search = vi.spyOn(api, "searchArgusLedger").mockResolvedValue([{ company_id: "rwe", name: "RWE", ticker: "RWEG" }]);
    render(<ArgusLedger companyId={null} />);
    expect(screen.queryByRole("list", { name: "Matching companies" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Switch company: name, ticker, LEI"), { target: { value: "rwe" } });
    const list = await screen.findByRole("list", { name: "Matching companies" });
    expect(search).toHaveBeenCalledWith("rwe");
    expect(within(list).getByRole("link", { name: "RWE" }).getAttribute("href")).toBe("#/argus/ledger/rwe");
  });

  it("says a company without approved values has none, and shows a missing company's error", async () => {
    vi.spyOn(api, "getArgusLedger").mockResolvedValueOnce({ ...LEDGER, rows: [], runs: [] }).mockRejectedValueOnce(new Error("Company not found"));
    const { rerender } = render(<ArgusLedger companyId="rwe" />);
    expect(await screen.findByText("No value of this company has been approved yet.")).toBeTruthy();
    rerender(<ArgusLedger companyId="nope" />);
    expect((await screen.findByRole("alert")).textContent).toContain("Company not found");
  });
});

describe("Argus company ledger: Ratings", () => {
  const section = async () => within(await screen.findByRole("region", { name: "Ratings" }));

  it("lists a rating with name, version, letter and score, linking to the verdict, looked up by the company id without an ISIN", async () => {
    vi.spyOn(api, "getArgusLedger").mockResolvedValue(LEDGER);
    const byCompany = vi.spyOn(api, "getRatingsByCompany").mockResolvedValue([RATING]);
    render(<ArgusLedger companyId="rwe" />);
    const box = await section();
    const link = await box.findByRole("link", { name: "Climate rating v2, letter AA, score 81.5" });
    expect(link.getAttribute("href")).toBe("#/argus/ratings/r_1/v/2/company/rwe");
    expect(link.textContent).toBe("AAClimate rating v281.5");
    expect(byCompany).toHaveBeenCalledWith("rwe");
  });

  it("looks the company up as isin_<ISIN> and marks a provisional letter", async () => {
    vi.spyOn(api, "getArgusLedger").mockResolvedValue({ ...LEDGER, isin: "DE0007037129" });
    const byCompany = vi.spyOn(api, "getRatingsByCompany").mockResolvedValue([{ ...RATING, provisional: true }]);
    render(<ArgusLedger companyId="rwe" />);
    const box = await section();
    const link = await box.findByRole("link", { name: /Climate rating/ });
    expect(byCompany).toHaveBeenCalledWith("isin_DE0007037129");
    expect(link.getAttribute("href")).toBe("#/argus/ratings/r_1/v/2/company/isin_DE0007037129");
    expect(link.textContent).toContain("provisional");
  });

  it("says no ratified rating covers a company that has none", async () => {
    vi.spyOn(api, "getArgusLedger").mockResolvedValue(LEDGER);
    render(<ArgusLedger companyId="rwe" />);
    const box = await section();
    expect(await box.findByText("No ratified rating covers this company yet.")).toBeTruthy();
    expect(box.queryByRole("link")).toBeNull();
  });

  it("shows why the ratings could not be loaded while the values stay", async () => {
    vi.spyOn(api, "getArgusLedger").mockResolvedValue(LEDGER);
    vi.spyOn(api, "getRatingsByCompany").mockRejectedValue(new Error("Ratings are down"));
    render(<ArgusLedger companyId="rwe" />);
    const box = await section();
    expect((await box.findByRole("alert")).textContent).toContain("Ratings are down");
    expect(screen.getByRole("table", { name: "Approved values over time" })).toBeTruthy();
  });
});

describe("Argus Results header", () => {
  const flow = (companies: { company_id: string; name: string }[]) =>
    ({ run_id: "run1", companies, repeat: {}, repeat_rows: [], schema_choice: null }) as unknown as ArgusFlow;
  const mount = (f: ArgusFlow) => {
    Element.prototype.scrollIntoView = vi.fn();
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "approver" as const });
    vi.spyOn(api, "getExtractionResults").mockResolvedValue({ total: 0, results: [] } as never);
    vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [] } as never);
    vi.spyOn(api, "getExtractionReviewDecisions").mockResolvedValue({ decisions: {} } as never);
    render(<ArgusResults flow={f} />);
  };

  it("offers Open in Company ledger for a single-company run only", async () => {
    mount(flow([{ company_id: "rwe", name: "RWE" }]));
    expect((await screen.findByRole("link", { name: "Open in Company ledger" })).getAttribute("href")).toBe("#/argus/ledger/rwe");
    cleanup();
    mount(flow([{ company_id: "rwe", name: "RWE" }, { company_id: "eon", name: "E.ON" }]));
    await waitFor(() => expect(screen.getByRole("link", { name: "Download CSV" })).toBeTruthy());
    expect(screen.queryByRole("link", { name: "Open in Company ledger" })).toBeNull();
  });
});

describe("ledger formatting", () => {
  it("separates thousands, leaves a year as it is and reads a gap as open", () => {
    expect([cellText(8690), cellText(2030), cellText(87.5), cellText(false), cellText(null)]).toEqual(["8,690", "2030", "87.5", "false", "open"]);
  });

  it("reads no change as same, and no figure as a dash", () => {
    expect([changeText("+5 %"), changeText("+0 %"), changeText("-0 %"), changeText("-30 %"), changeText(null)]).toEqual(["+5 %", "same", "same", "-30 %", "–"]);
  });

  it("writes the company line and keeps a chart for rows with two numbers", () => {
    expect(metaLine({ ...LEDGER, ticker: "RWEG", lei: "529900ABCDEFGHIJC940", country: "DE", sector: "Utilities" })).toBe("RWEG · LEI 5299…C940 · DE · Utilities · 2 runs");
    expect(series(LEDGER.rows[0], ["2023", "2024", "2025"])).toHaveLength(3);
    expect(series({ ...LEDGER.rows[0], values: { "2023": 1, "2024": null, "2025": "x" } }, ["2023", "2024", "2025"])).toBeNull();
  });

  it("writes the CSV with every year of every field and an empty cell for a gap", () => {
    expect(ledgerCsv(LEDGER)).toBe("field,2023,2024,2025,change,last_run\nTotal capex,8690,11320,11887,+5 %,29 Nov\nTotal R&D spend,33,41,,,12 Oct");
  });
});
