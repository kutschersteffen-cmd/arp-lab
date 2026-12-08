// analyst-agent-lab, slice H (AC-17): the lab page asks, shows the brief, runs and shows the package.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { Analyst } from "../src/pages/Analyst";
import type { AnalystBrief, AnalystPackage } from "../src/lib/analyst";

const BRIEF: AnalystBrief = {
  brief_id: "brief_1",
  question: "Baue mir ein Universum für Netzspeicher und bewerte es",
  language: "de",
  theme: { catalog_id: "th_1", name: "Grid-scale battery storage", taxonomy_id: "tx_1", taxonomy_version: 1, status: "ratified" },
  include: ["Fluence"],
  exclude: [],
  base_universe: "msci_world",
  rating_questions: [],
  confirmed: false,
};

const step = (name: string, seconds: number) => ({ name, status: "done", seconds, model_calls: 3, cost_usd: 0.02 });
const DONE: AnalystPackage = {
  run_id: "run_1",
  brief: { ...BRIEF, confirmed: true },
  universe: [
    { company_id: "c2", name: "Minor Co", role: "minor", reason: "Sells a few inverters.", evidence: [] },
    { company_id: "c1", name: "Fluence", role: "pure_play", reason: "Builds storage systems.", evidence: [{ doc_id: "doc_a", page: 12, quote: "storage revenue" }] },
  ],
  rating: { scorecard_id: "sc_1", bands: { c1: "AA", c2: "B" }, drivers: { c1: ["order backlog"] } },
  claims: [{ claim_id: "k1", text: "Fluence grew 40%" }],
  verdicts: [{ claim_id: "k1", verdict: "supported", reason: "" }],
  report_id: "rep_1",
  open_points: ["Eine Zahl ohne Seite."],
  trace: { steps: ["theme_resolve", "universe", "fill_gaps", "rating", "check", "deck"].map((n, i) => step(n, i + 1)), seconds: 21, cost_usd: 0.12 },
  status: "complete",
  partial_reason: null,
};

beforeEach(() => {
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "analyst" });
  vi.spyOn(api, "createAnalystBrief").mockResolvedValue(BRIEF);
  vi.spyOn(api, "confirmAnalystBrief").mockResolvedValue({ ...BRIEF, confirmed: true });
  vi.spyOn(api, "startAnalystRun").mockResolvedValue({ run_id: "run_1" });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

async function toBrief() {
  render(<Analyst />);
  fireEvent.change(screen.getByLabelText("Your question"), { target: { value: BRIEF.question } });
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
  await screen.findByRole("heading", { name: "Brief" });
}

describe("Analyst page", () => {
  it("sends the question and shows the brief with the theme and its status", async () => {
    await toBrief();
    expect(api.createAnalystBrief).toHaveBeenCalledWith(BRIEF.question);
    expect(screen.getByText("Grid-scale battery storage")).toBeTruthy();
    expect(screen.getByText("Ratified")).toBeTruthy();
    expect(screen.getByText("MSCI World companies in the ledger")).toBeTruthy();
    expect((screen.getByLabelText(/Always include/) as HTMLTextAreaElement).value).toBe("Fluence");
  });

  it("warns when the theme is not in the catalog", async () => {
    vi.spyOn(api, "createAnalystBrief").mockResolvedValue({ ...BRIEF, theme: { catalog_id: null, name: null, taxonomy_id: null, taxonomy_version: null, status: "missing" } });
    await toBrief();
    expect(screen.getByText(/not in the catalog. The run returns a preview/)).toBeTruthy();
  });

  it("warns when the theme is still a draft", async () => {
    vi.spyOn(api, "createAnalystBrief").mockResolvedValue({ ...BRIEF, theme: { ...BRIEF.theme, status: "draft" } });
    await toBrief();
    expect(screen.getByText(/still a draft taxonomy/)).toBeTruthy();
  });

  it("shows a skipped, an errored and a cut step as the run slice reports them", async () => {
    const steps = [
      { name: "theme_resolve", status: "done", seconds: 1, model_calls: 1, cost_usd: 0 },
      { name: "universe", status: "skipped", seconds: 0, model_calls: 0, cost_usd: 0 },
      { name: "fill_gaps", status: "error", seconds: 2, model_calls: 1, cost_usd: 0 },
    ];
    vi.spyOn(api, "getAnalystRun").mockResolvedValue({ ...DONE, status: "failed", partial_reason: "error:fill_gaps", trace: { ...DONE.trace, steps } });
    await toBrief();
    fireEvent.click(screen.getByRole("button", { name: "Confirm and run" }));
    await screen.findByRole("heading", { name: "The run failed" });
    expect(screen.getByText("Skipped")).toBeTruthy();
    expect(screen.getByText("Failed")).toBeTruthy();
    expect(screen.getAllByText("Done")).toHaveLength(1);
    expect(screen.getByText('The step "Fill evidence gaps" failed.')).toBeTruthy();
  });

  it("confirms the edited lists, starts the run and shows each step with its seconds, then the package", async () => {
    vi.spyOn(api, "getAnalystRun").mockResolvedValue(DONE);
    await toBrief();
    fireEvent.change(screen.getByLabelText(/Always exclude/), { target: { value: "Tesla\n\nSunPower " } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm and run" }));
    await waitFor(() => expect(api.confirmAnalystBrief).toHaveBeenCalledWith("brief_1", { include: ["Fluence"], exclude: ["Tesla", "SunPower"] }));
    expect(api.startAnalystRun).toHaveBeenCalledWith("brief_1");

    await screen.findByRole("heading", { name: "Complete" });
    for (const label of ["Find the theme", "Build the universe", "Fill evidence gaps", "Rate the companies", "Check the claims", "Write the deck"]) expect(screen.getByText(label)).toBeTruthy();
    expect(screen.getByText("6 s")).toBeTruthy();
    expect(screen.getByText(/21 s · \$0\.12 · 2 companies · 1 of 1 claims supported/)).toBeTruthy();

    const rows = within(screen.getByRole("table", { name: "Universe" })).getAllByRole("row").slice(1);
    expect(rows[0].textContent).toContain("Fluence");
    expect(rows[0].textContent).toContain("Pure play");
    expect(rows[0].textContent).toContain("AA");
    expect(rows[0].textContent).toContain("doc_a p. 12");
    expect(rows[1].textContent).toContain("Minor Co");
    expect(screen.getByText("Eine Zahl ohne Seite.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open the deck" }).getAttribute("href")).toBe("#/agent/presentation/rep_1");
    expect(screen.getByRole("link", { name: "Fluence" }).getAttribute("href")).toBe("#/companies/c1");
  });

  it("shows why a partial run stopped and no deck link without a report", async () => {
    vi.spyOn(api, "getAnalystRun").mockResolvedValue({ ...DONE, status: "partial", partial_reason: "time_budget", report_id: null, trace: { ...DONE.trace, steps: DONE.trace.steps.slice(0, 2) } });
    await toBrief();
    fireEvent.click(screen.getByRole("button", { name: "Confirm and run" }));
    await screen.findByRole("heading", { name: "Partial result" });
    expect(screen.getByText("The time budget ran out.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Open the deck" })).toBeNull();
    expect(screen.getAllByText("Not run")).toHaveLength(4);
  });

  it("shows the API's message when the brief cannot be made", async () => {
    vi.spyOn(api, "createAnalystBrief").mockRejectedValue(new Error("503: no model"));
    render(<Analyst />);
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect((await screen.findByRole("alert")).textContent).toBe("no model");
  });

  it("a viewer cannot start", () => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "v", name: "v", role: "viewer" });
    render(<Analyst />);
    expect(screen.getByText("Starting a run needs the analyst role.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "x" } });
    expect((screen.getByRole("button", { name: "Continue" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("New question returns to the empty form", async () => {
    vi.spyOn(api, "getAnalystRun").mockResolvedValue(DONE);
    await toBrief();
    fireEvent.click(screen.getByRole("button", { name: "Confirm and run" }));
    await screen.findByRole("heading", { name: "Complete" });
    fireEvent.click(screen.getByRole("button", { name: "New question" }));
    expect((screen.getByLabelText("Your question") as HTMLTextAreaElement).value).toBe("Baue mir ein Universum für Netzspeicher und bewerte es");
  });
});
