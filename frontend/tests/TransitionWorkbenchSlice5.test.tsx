// Transition Intel workbench, slice 5: Screen 3 (Plan Indicators) and Screen 4 (Evidence & Action-Barriers)
// against a stubbed API, as analyst and approver (AC-72 to AC-75).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { factCitation } from "../src/lib/transitionWorkbench";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);
const bodyOf = async (i: RequestInfo | URL, init?: RequestInit) => JSON.parse(i instanceof Request ? await i.clone().text() : String(init?.body));

type Ind = Record<string, unknown> & { id: string };
const bundled = (id: string, over: Record<string, unknown> = {}): Ind => ({
  id, field_id: id, identifier: null, category: "target", classification: "walk", data_type: "boolean", question: `Q ${id}?`,
  guideline: "g", rules: [], status: "bundled", has_bundled: true, proposed: null, ...over,
});
const lever = (name: string, verdict: string, tech: string, over: Record<string, unknown> = {}) => ({
  name, status: "FID Approved", region: "European Union", promised_abatement_share: 40, capex_allocated: 100, capex_needed: 100,
  criterion_code: "PWR-T1", matched_criterion: "PWR-T1", tech_rating: tech, funding_ratio: 1,
  barriers: { tech: { criterion_code: "PWR-T1", rating: tech }, regulatory: { criterion_code: "PWR-R1", rating: "M" }, demand: null }, verdict, ...over,
});
const AUDIT = {
  issuer_ref: "iss_volt", company: "Volt Power AG", sector: "Power & Utilities", region: "European Union",
  levers: [lever("Offshore wind", "credible", "H"), lever("Grid storage", "tech_barrier_dependent", "M", { region: "United States" }), lever("CN solar", "tech_barrier_dependent", "L", { region: "China" })],
  abatement_on_l_or_m_tech_pct: 60,
  indicators: [
    { id: "tp_a_ambition_3", identifier: null, category: "target", classification: "walk", value: true, review_status: "approved", rule_check: null,
      evidence: { quote: "We aim to reach net zero by 2050.", page: 25, doc_id: "P1", title: "Transition Plan 2025", doc_type: "transition_plan", company_id: "volt", filename: "plan.pdf", source_url: null } },
    { id: "tp_a_ambition_4", identifier: null, category: "target", classification: "walk", value: true, review_status: "analyst_assessment", rule_check: "fail", evidence: null },
    { id: "tp_g_1", identifier: null, category: "governance", classification: "talk", value: null, review_status: "missing", rule_check: null, evidence: null },
  ],
};

let role = "analyst";
let items: Ind[];
let auditCompanies: string[];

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
  auditCompanies = [];
  items = [bundled("tp_a_ambition_3"), bundled("tp_a_ambition_4", { rules: [{ kind: "requires", field: "tp_a_ambition_3", equals: "YES", rule_id: "r1" }] }),
    bundled("tp_g_1", { category: "governance", classification: "talk" })];
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:doc"), revokeObjectURL: vi.fn() }));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input);
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    if (u.includes("/api/me")) return json({ user_id: role + "1", name: role, role });
    if (u.includes("/api/waiting")) return json({ total: 0, by_type: {} });
    if (u.includes("/api/runs")) return json({ runs: [] });
    if (u.endsWith("/research/sessions/latest")) return json({ session_id: null, approved: [] });
    if (u.endsWith("/indicators") && method === "POST") {
      const b = await bodyOf(input, init);
      const added: Ind = { ...bundled(b.id), identifier: null, category: null, classification: null, question: "", guideline: "", status: "proposed", has_bundled: false,
        proposed: { ...b, origin: "analyst_assessment", by: "analyst1", at: "t1" } };
      Object.assign(added, { category: b.category, classification: b.classification, data_type: b.data_type, question: b.question, rules: b.rules });
      items = [...items, added];
      return json(added, 201);
    }
    if (u.includes("/indicators/") && u.endsWith("/ratify")) {
      const id = decodeURIComponent(u.split("/indicators/")[1].replace("/ratify", ""));
      items = items.map((i) => (i.id === id ? { ...i, status: "ratified", proposed: null } : i));
      return json(items.find((i) => i.id === id));
    }
    if (u.includes("/indicators/") && method === "PUT") {
      const id = decodeURIComponent(u.split("/indicators/")[1]);
      const b = await bodyOf(input, init);
      items = items.map((i) => (i.id === id ? { ...i, status: "proposed", proposed: { ...b, origin: "analyst_assessment", by: "analyst1", at: "t2" } } : i));
      return json(items.find((i) => i.id === id));
    }
    if (u.endsWith("/indicators")) return json(items);
    if (u.endsWith("/analysis")) return json({ tiles: {}, sectors: [], companies: [{ issuer_ref: "iss_volt", company: "Volt Power AG" }, { issuer_ref: "iss_steel", company: "Nordstahl AG" }] });
    if (u.endsWith("/evidence-audit")) {
      const ref = decodeURIComponent(u.split("/companies/")[1].replace("/evidence-audit", ""));
      auditCompanies.push(ref);
      return ref === "iss_volt" ? json(AUDIT) : json({ ...AUDIT, issuer_ref: ref, company: "Nordstahl AG", levers: [], abatement_on_l_or_m_tech_pct: null, indicators: [] });
    }
    if (u.includes("/api/documents/")) return new Response(new Blob(["%PDF-1.4"], { type: "application/pdf" }), { status: 200 });
    return json([]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Plan Indicators", () => {
  it("filters the overview by category, walk/talk, rules and status", async () => {
    renderAt("/transition/indicators");
    await screen.findByText("tp_g_1");
    expect(screen.getByText("3 of 3 indicators")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Category"), { target: { value: "governance" } });
    expect(screen.queryByText("tp_a_ambition_3")).toBeNull();
    fireEvent.change(screen.getByLabelText("Category"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Rules"), { target: { value: "requires" } });
    expect(screen.getByText("1 of 3 indicators")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Rules"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Walk / talk"), { target: { value: "talk" } });
    expect(screen.getByText("1 of 3 indicators")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Walk / talk"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "custom" } });
    expect(screen.getByText("0 of 3 indicators")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Search indicators"), { target: { value: "ambition_4" } });
    expect(screen.getByText("1 of 3 indicators")).toBeTruthy();
  });

  it("adds tp_custom_1 as ✎ Proposed, and an approver ratifies it to Custom (AC-72, AC-73)", async () => {
    renderAt("/transition/indicators/new");
    fireEvent.change(await screen.findByLabelText("Identifier"), { target: { value: "tp_custom_1" } });
    fireEvent.change(screen.getByLabelText("Data type"), { target: { value: "boolean" } });
    fireEvent.change(screen.getByLabelText("Walk / talk"), { target: { value: "walk" } });
    fireEvent.change(screen.getByLabelText("Question"), { target: { value: "Custom question?" } });
    await screen.findByRole("option", { name: "tp_a_ambition_3" });
    fireEvent.change(screen.getByLabelText("Parent indicator"), { target: { value: "tp_a_ambition_3" } });
    fireEvent.click(screen.getByRole("button", { name: "Add rule" }));
    expect(screen.getByText("requires tp_a_ambition_3 == YES")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save as proposal" }));
    await waitFor(() => expect(items.some((i) => i.id === "tp_custom_1")).toBe(true));
    const added = items.find((i) => i.id === "tp_custom_1")!;
    expect((added.proposed as { rules: unknown[]; classification: string }).classification).toBe("walk");
    expect((added.proposed as { rules: unknown[] }).rules).toEqual([{ kind: "requires", field: "tp_a_ambition_3", equals: "YES" }]);
    cleanup();
    renderAt("/transition/indicators");
    const row = await screen.findByTestId("indicator-tp_custom_1");
    expect(within(row).getByText("✎ Proposed")).toBeTruthy();
    cleanup();
    role = "approver";
    renderAt("/transition/indicators/tp_custom_1");
    fireEvent.click(await screen.findByRole("button", { name: "Ratify ✎ Proposed" }));
    await waitFor(() => expect(items.find((i) => i.id === "tp_custom_1")!.status).toBe("ratified"));
    cleanup();
    renderAt("/transition/indicators");
    expect(within(await screen.findByTestId("indicator-tp_custom_1")).getByText("Custom")).toBeTruthy();
  });

  it("proposes an edit to a bundled indicator and names an unknown one", async () => {
    renderAt("/transition/indicators/tp_g_1");
    fireEvent.change(await screen.findByLabelText("Extraction guideline"), { target: { value: "Named board committee" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as proposal" }));
    await waitFor(() => expect(items.find((i) => i.id === "tp_g_1")!.status).toBe("proposed"));
    expect(await screen.findByText("An approver ratifies the proposal.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Draft with Indicator Research Agent" })).toBeTruthy();
    cleanup();
    renderAt("/transition/indicators/nope");
    expect(await screen.findByText("No indicator nope in this project.")).toBeTruthy();
  });
});

describe("Evidence & Action-Barriers", () => {
  it("shows the three verdicts and 60.0% dependent on L/M tech barriers (AC-74)", async () => {
    renderAt("/transition/evidence/iss_volt");
    expect((await screen.findByTestId("abatement-at-risk")).textContent).toContain("60.0%");
    expect(screen.getByText("Credible")).toBeTruthy();
    expect(screen.getAllByText("Tech-barrier dependent").length).toBe(2);
    expect(screen.getByText("Approved")).toBeTruthy();
    expect(screen.getByText("Analyst input")).toBeTruthy();
    expect(screen.getByText("Missing")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Answered only"));
    expect(screen.queryByText("Missing")).toBeNull();
  });

  it("opens the cited page in the side viewer from Section B (AC-75)", async () => {
    renderAt("/transition/evidence/iss_volt");
    fireEvent.click(await screen.findByRole("button", { name: "p. 25" }));
    expect((await screen.findByTestId("viewer-page")).textContent).toBe("Page 25");
    expect(screen.getByText("We aim to reach net zero by 2050.", { selector: "mark" })).toBeTruthy();
  });

  it("defaults to the first company and switches companies", async () => {
    renderAt("/transition/evidence");
    await screen.findByText("Credible");
    expect(auditCompanies[0]).toBe("iss_volt");
    fireEvent.change(screen.getByLabelText("Company"), { target: { value: "iss_steel" } });
    expect(window.location.hash).toBe("#/transition/evidence/iss_steel");
  });

  it("builds a viewer citation only for an openable document", () => {
    const e = AUDIT.indicators[0].evidence!;
    expect(factCitation(e)?.url).toMatch(/\/api\/documents\/volt\/transition_plan\/plan\.pdf\/raw$/);
    expect(factCitation({ ...e, filename: null, source_url: "https://x/plan.pdf" })?.url).toBe("https://x/plan.pdf");
    expect(factCitation({ ...e, filename: null })).toBeNull();
    expect(factCitation({ ...e, page: null })).toBeNull();
    expect(factCitation(null)).toBeNull();
  });
});
