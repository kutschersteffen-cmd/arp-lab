// Transition Intel workbench, slice 4: every screen and pane against a stubbed API (company tabs, filters,
// matrix and pathways, cell and sector workbenches as analyst and approver, research pane, document viewer).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { documentUrl, fmtPct, segments } from "../src/lib/transitionWorkbench";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const row = (ref: string, company: string, over: Record<string, unknown> = {}) => ({
  issuer_ref: ref, company, sector: "Power & Utilities", region: "European Union",
  walk_talk: { walk_pct: 40, talk_pct: 60 },
  capex: { actual_pct: 55, benchmark_pct: 95, gap_pp: -40, benchmark_status: "ratified" },
  redlines: { breached: 1, flags: 1, barrier_rating: "M" },
  abatement_on_l_or_m_tech_pct: 60,
  coverage: { pct: 70, presets: { transition_plan_indicators: { pct: 100, missing: [] }, sch_transition_capex: { pct: 20, missing: ["a", "b", "c", "d", "e", "f", "g"] }, sch_transition_plan_actions: { pct: 0, missing: ["x"] } } },
  ...over,
});
const ROWS = [
  row("iss_volt", "Volt Power AG"),
  row("iss_steel", "Nordstahl AG", { sector: "Steel", walk_talk: { walk_pct: 20, talk_pct: 70 }, redlines: { breached: 0, flags: 0, barrier_rating: null }, capex: { actual_pct: null, benchmark_pct: 30, gap_pp: null, benchmark_status: "bundled" }, abatement_on_l_or_m_tech_pct: null }),
  row("iss_up", "Upside Co", { capex: { actual_pct: 99, benchmark_pct: 95, gap_pp: 4, benchmark_status: "bundled" }, redlines: { breached: 0, flags: 1, barrier_rating: "H" } }),
];
const DETAIL = {
  ...ROWS[0],
  walk_talk_indicators: [
    { id: "tp_a_ambition_4", identifier: "A_ambition_4", category: "target", classification: "walk", question: "Net-zero target?", guideline: "1.5C aligned", status: "bundled", answer: true },
    { id: "tp_g_1", identifier: null, category: "governance", classification: "talk", question: "Board oversight?", guideline: "Named committee", status: "bundled", answer: false },
    { id: "tp_s_1", identifier: "S_1", category: "strategy", classification: "walk", question: "Capex plan?", guideline: "Quantified", status: "bundled", answer: null },
    { id: "tp_t_1", identifier: "T_1", category: "tracking", classification: "walk", question: "Progress report?", guideline: "Annual", status: "bundled", answer: "Partly" },
  ],
  capex_detail: {
    ry_pct: 55, ry1_pct: 60,
    benchmark: { low_carbon_capex_pct: 95, status: "proposed", proposed: { low_carbon_capex_pct: 90 } },
    rd_tests: [{ id: "rd1", label: "Low-carbon R&D share", value: 50, company_value: 30 }],
    delivery_kpis: [{ id: "k1", label: "Renewable share", field_id: "tk_ren", points: [{ value: 50, year: 2030 }], company_value: 25 }],
  },
  redline_checks: [
    { id: "r1", label: "No new coal", fact: "tc_new_unabated_coal", status: "BREACHED" },
    { id: "r2", label: "No new gas", fact: "tc_gas", status: "PASS" },
    { id: "r3", label: "No oil", fact: "tc_oil", status: "NO_DATA" },
  ],
  internal_carbon_price: 110,
  scenario_prices: [{ group: "advanced economies", prices: { 2030: 140, 2050: 250 } }],
  barrier_exposure: [{ code: "PWR-T1", criterion: "LCOE", category: "Technology", regions: { "European Union": { rating: "L", status: "ratified", proposed_rating: null }, "United States": { rating: "H", status: "bundled", proposed_rating: null } } }],
  levers: [
    { name: "Wind", status: "On track", region: "European Union", promised_abatement_share: 40, capex_allocated: 100, capex_needed: 100, matched_criterion: "PWR-T1", tech_rating: "H", verdict: "credible" },
    { name: null, status: null, region: null, promised_abatement_share: null, capex_allocated: null, capex_needed: null, matched_criterion: null, tech_rating: null, verdict: "no_barrier_match" },
  ],
  companies: [{ issuer_ref: "iss_volt", company: "Volt Power AG" }, { issuer_ref: "iss_steel", company: "Nordstahl AG" }],
};

let role = "analyst";
let cell: Record<string, unknown>;
let pathway: Record<string, unknown>;
let analysisRows = ROWS;
const calls: string[] = [];

function renderAt(path: string) {
  setToken(`t_${role}_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <AppEntry />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  role = "analyst";
  analysisRows = ROWS;
  calls.length = 0;
  cell = { code: "PWR-T1", region: "European Union", rating: "H", confidence: "high", evidence: "LCOE below gas", status: "bundled", proposed: null };
  pathway = { sector: "Power & Utilities", low_carbon_capex_pct: 95, rd_tests: [{ id: "rd1", label: "R&D", value: 50 }], redlines: [{ id: "r1", label: "No coal", fact: "f" }], delivery_kpis: [{ id: "k1", label: "Ren", field_id: "x", points: [{ value: 50, year: null }] }], scenario_prices: [], status: "bundled", proposed: null };
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:doc"), revokeObjectURL: vi.fn() }));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input);
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    calls.push(`${method} ${u}`);
    if (u.includes("/api/me")) return json({ user_id: role + "1", name: role, role });
    if (u.includes("/api/waiting")) return json({ total: 0, by_type: {} });
    if (u.includes("/api/runs")) return json({ runs: [] });
    if (u.includes("/research/sessions") && u.endsWith("/approve")) return json({ ok: true });
    if (u.endsWith("/research/sessions/latest")) return json({ session_id: "rs_0", approved: [{ source_id: "doc_old", doc_id: "doc_old", title: "Grid outlook.pdf", url: null }, { source_id: "src_x", doc_id: null, title: "EUR-Lex", url: "https://eur-lex.europa.eu/x" }] });
    if (u.endsWith("/research/sessions")) return json({ session_id: "rs_1" });
    if (u.endsWith("/research/search")) return json({ results: [{ source_id: "S1", title: "IEA WEI", url: "https://iea.org", snippet: "LCOE fell", authority_score: 96 }, { source_id: "S2", title: "Blog", url: "https://b.example", snippet: "opinion", authority_score: 30 }] });
    if (u.endsWith("/research/upload")) return json({ doc_id: "doc_9" });
    if (u.endsWith("/research/draft-barrier")) {
      cell = { ...cell, status: "proposed", proposed: { rating: "M", origin: "agent_draft", by: "analyst1", at: "t2", approved_sources: [{ source_id: "doc_9", doc_id: "doc_9", page: 3, quote: "LCOE of EUR 45", field: "rating", title: "IEA.pdf", url: null }] } };
      return json({ value: { rating: "M" }, ungrounded: ["confidence"], proposal: cell.proposed });
    }
    if (u.endsWith("/research/draft-benchmark")) return json({ value: {}, ungrounded: ["low_carbon_capex_pct"], proposal: null });
    if (u.includes("/research/documents/")) return new Response(new Blob(["%PDF-1.4"], { type: "application/pdf" }), { status: 200 });
    if (u.endsWith("/analysis")) return json({ tiles: { in_scope: analysisRows.length, avg_walk_pct: analysisRows.length ? 40 : null, avg_talk_pct: 60, redline_breaches: 1, avg_coverage_pct: 70 }, sectors: ["Power & Utilities", "Steel"], companies: analysisRows });
    if (u.endsWith("/detail")) return u.includes("missing") ? json({ detail: "no inputs for company missing" }, 404) : json(DETAIL);
    if (u.includes("/barriers/cells/") && u.endsWith("/ratify")) {
      cell = { ...cell, rating: (cell.proposed as { rating: string }).rating, status: "ratified", proposed: null };
      return json(cell);
    }
    if (u.includes("/barriers/cells/") && method === "PUT") {
      const body = JSON.parse(input instanceof Request ? await input.clone().text() : String(init?.body));
      cell = { ...cell, status: "proposed", proposed: { ...body, origin: "analyst_assessment", by: "analyst1", at: "t1" } };
      return json(cell);
    }
    if (u.endsWith("/history")) return json([{ origin: "bundled", previous_value: null, value: { rating: "H" }, by: null, at: "", rationale: null, approved_sources: [] }, { origin: "analyst_assessment", previous_value: null, value: { low_carbon_capex_pct: 40 }, by: "analyst1", at: "2026-11-29T07:00:00", rationale: "why", approved_sources: [] }]);
    if (u.endsWith("/barriers/matrix")) {
      return json({ regions: ["European Union", "United States", "China"], criteria: [
        { code: "PWR-T1", sector: "Power & Utilities", category: "Technology", criterion: "LCOE", status: "bundled" },
        { code: "PWR-R1", sector: "Power & Utilities", category: "Regulation", criterion: "Carbon price", status: "bundled" },
        { code: "PWR-D9", sector: "Power & Utilities", category: "Demand & Economics", criterion: "PPA", status: "ratified" },
      ], cells: { "PWR-T1": { "European Union": cell, "United States": { code: "PWR-T1", region: "United States", rating: "M", status: "ratified", proposed: null } } } });
    }
    if (u.includes("/pathways/") && u.endsWith("/ratify")) {
      pathway = { ...pathway, low_carbon_capex_pct: (pathway.proposed as { low_carbon_capex_pct: number }).low_carbon_capex_pct, status: "ratified", proposed: null };
      return json(pathway);
    }
    if (u.includes("/pathways/") && method === "PUT") {
      const body = JSON.parse(input instanceof Request ? await input.clone().text() : String(init?.body));
      pathway = { ...pathway, status: "proposed", proposed: { ...body, by: "analyst1", at: "t1" } };
      return json(pathway);
    }
    if (u.endsWith("/pathways")) return json([pathway, { ...pathway, sector: "Steel", status: "proposed", proposed: { low_carbon_capex_pct: 45 } }]);
    return json([]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Plan Analysis", () => {
  it("filters by sector, breach, talk-heavy gap and search", async () => {
    renderAt("/transition/plans");
    await screen.findByText("Volt Power AG");
    expect(screen.getByText("Avg walk · talk %")).toBeTruthy();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "Steel" } });
    expect(screen.queryByText("Volt Power AG")).toBeNull();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "" } });
    fireEvent.click(screen.getByLabelText("Redline breached"));
    expect(screen.queryByText("Upside Co")).toBeNull();
    fireEvent.click(screen.getByLabelText("Redline breached"));
    fireEvent.click(screen.getByLabelText("Talk-heavy gap"));
    expect(screen.getByText("Nordstahl AG")).toBeTruthy();
    expect(screen.queryByText("Volt Power AG")).toBeNull();
    fireEvent.click(screen.getByLabelText("Talk-heavy gap"));
    fireEvent.change(screen.getByLabelText("Search issuers"), { target: { value: "zzz" } });
    expect(screen.getByText("No issuer matches these filters.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search issuers"), { target: { value: "iss_up" } });
    expect(screen.getByText("Upside Co")).toBeTruthy();
    expect(screen.getByText("+4 pp")).toBeTruthy();
  });

  it("explains an empty project", async () => {
    analysisRows = [];
    renderAt("/transition/plans");
    expect(await screen.findByText("No issuers in scope yet")).toBeTruthy();
  });
});

describe("Company page", () => {
  it("shows all five tabs and switches between them and companies", async () => {
    renderAt("/transition/company/iss_volt");
    expect(await screen.findByText("Net-zero target?")).toBeTruthy();
    expect(screen.getByText("1.5C aligned").closest("details")?.open).toBe(false);
    expect(screen.getByText("Partly")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Capex & Pathway" }));
    expect(await screen.findByText("Low-carbon R&D share")).toBeTruthy();
    expect(screen.getByText(/awaiting ratification/)).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Redlines, Flags & Barriers" }));
    expect(await screen.findByText("BREACHED")).toBeTruthy();
    expect(screen.getByText("No data")).toBeTruthy();
    expect(screen.getByTestId("exposure-PWR-T1-European Union").textContent).toContain("L");
    fireEvent.click(screen.getByRole("tab", { name: "Actions × Tech Barriers" }));
    expect(await screen.findByText("Credible")).toBeTruthy();
    expect(screen.getByText("No barrier match")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Coverage & Extraction" }));
    expect((await screen.findAllByText("Extract Missing in Argus →")).length).toBe(2);
    expect(screen.getByRole("heading", { name: "Transition capex" }).getAttribute("title")).toBe("sch_transition_capex");
    fireEvent.change(screen.getByLabelText("Company"), { target: { value: "iss_steel" } });
    await waitFor(() => expect(calls.some((c) => c.includes("/companies/iss_steel/detail"))).toBe(true));
  });

  it("shows an unknown company's error", async () => {
    renderAt("/transition/company/missing");
    expect((await screen.findByRole("alert")).textContent).toContain("no inputs");
  });
});

describe("Policies & Pathways", () => {
  it("lists the matrix and the sector table", async () => {
    renderAt("/transition/pathways");
    expect(await screen.findByText("Power & Utilities")).toBeTruthy();
    expect(screen.getByText("Regulatory")).toBeTruthy();
    expect(screen.getByText("Demand")).toBeTruthy();
    cleanup();
    renderAt("/transition/pathways/sectors");
    expect(await screen.findByText("Steel")).toBeTruthy();
    expect(screen.getByText("✎ 45%")).toBeTruthy();
  });

  it("drafts with the research agent and opens the cited page in the viewer (AC-71)", async () => {
    renderAt("/transition/pathways/cell/PWR-T1/European%20Union");
    await screen.findByText("Analyst assessment");
    fireEvent.change(screen.getByLabelText("Search authoritative sources"), { target: { value: "LCOE" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByText("IEA WEI")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "Approve" })[0]);
    expect(await screen.findByRole("button", { name: "Approved" })).toBeTruthy();
    const file = new File(["%PDF"], "IEA.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Attach PDF"), { target: { files: [file] } });
    fireEvent.click(await screen.findByRole("button", { name: "IEA.pdf" }));
    expect(await screen.findByTestId("viewer-page")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.click(screen.getByRole("button", { name: "Draft with Barrier Research Agent" }));
    expect(await screen.findByText(/agent draft/)).toBeTruthy();
    expect(screen.getByText("confidence")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "“LCOE of EUR 45”" }));
    expect((await screen.findByTestId("viewer-page")).textContent).toBe("Page 3");
    expect(screen.getByText("LCOE of EUR 45", { selector: "mark" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByTestId("viewer-page").textContent).toBe("Page 4");
    fireEvent.click(screen.getByRole("button", { name: "Prev" }));
    fireEvent.change(screen.getByLabelText("Go to page"), { target: { value: "7" } });
    fireEvent.submit(screen.getByLabelText("Go to page"));
    expect(screen.getByTestId("viewer-page").textContent).toBe("Page 7");
  });

  it("shows the approved sources of the project's latest research session after a reload", async () => {
    renderAt("/transition/pathways/cell/PWR-T1/European%20Union");
    expect(await screen.findByRole("button", { name: "Grid outlook.pdf" })).toBeTruthy();
    expect(screen.getByText("EUR-Lex")).toBeTruthy();
    expect(screen.queryByText(/None yet/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Draft with Barrier Research Agent" }));
    await screen.findByText(/agent draft/);
    expect(calls.some((c) => c.startsWith("POST") && c.endsWith("/research/sessions"))).toBe(false);
  });

  it("lets an approver ratify a proposed cell (AC-69)", async () => {
    role = "approver";
    cell = { ...cell, status: "proposed", proposed: { rating: "L", origin: "analyst_assessment", by: "analyst1", at: "t1" } };
    renderAt("/transition/pathways/cell/PWR-T1/European%20Union");
    fireEvent.click(await screen.findByRole("button", { name: "Ratify ✎ Proposed L" }));
    await waitFor(() => expect(screen.getByTestId("live-rating").textContent).toContain("L"));
  });

  it("proposes and ratifies a sector benchmark", async () => {
    renderAt("/transition/pathways/sector/Power%20%26%20Utilities");
    const input = await screen.findByLabelText(/Low-carbon capex benchmark/);
    fireEvent.change(input, { target: { value: "40" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as proposal" }));
    expect(await screen.findByText("✎ Proposed 40%")).toBeTruthy();
    expect(screen.getByText("An approver ratifies the proposal.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Draft with Pathway Research Agent" }));
    cleanup();
    role = "approver";
    renderAt("/transition/pathways/sector/Power%20%26%20Utilities");
    fireEvent.click(await screen.findByRole("button", { name: "Ratify ✎ Proposed" }));
    await waitFor(() => expect(screen.getAllByText("Ratified").length).toBeGreaterThan(0));
  });

  it("names an unknown cell or sector", async () => {
    renderAt("/transition/pathways/cell/NOPE/China");
    expect(await screen.findByText("No cell NOPE / China in this project.")).toBeTruthy();
    cleanup();
    renderAt("/transition/pathways/sector/Nowhere");
    expect(await screen.findByText("No pathway for Nowhere.")).toBeTruthy();
  });
});

describe("Later screens and helpers", () => {
  it("shows the next-in-plan card and a not-found card", async () => {
    renderAt("/transition/scorecard");
    expect(await screen.findByRole("heading", { name: "Scorecard" })).toBeTruthy();
    cleanup();
    renderAt("/transition/nope");
    expect(await screen.findByText("This Transition Intel screen does not exist.")).toBeTruthy();
  });

  it("builds viewer URLs and bars", () => {
    expect(documentUrl({ doc_id: "d 1", title: "t", page: 2, quote: "a b" })).toMatch(/\/research\/documents\/d%201#page=2&search=a%20b$/);
    expect(documentUrl({ doc_id: "d", title: "t", page: 1, quote: "" })).toMatch(/#page=1$/);
    expect([segments(null), segments(55), segments(140)]).toEqual([0, 6, 10]);
    expect([fmtPct(null), fmtPct(12.34)]).toEqual(["—", "12.3%"]);
  });
});
