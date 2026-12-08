// Tech-look quick fixes (design review, 2026-11-29): the pages they touch, against stubbed APIs.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import { ArgusFlow } from "../src/pages/ArgusFlow";
import { centreStep } from "../src/pages/ProcessHub";
import { WorkspacePage } from "../src/pages/WorkspacePage";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/lib/queryClient";
import { WORKSPACES, type WorkspaceId } from "../src/lib/processes";
import { StewardWorkflow } from "../src/pages/StewardWorkflow";
import { TaxonomyLibrary } from "../src/pages/TaxonomyLibrary";
import { Agent } from "../src/pages/Agent";
import { ReviewControls } from "../src/components/ReviewControls";
import * as reviewer from "../src/lib/reviewer";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const flow = (schema_choice: unknown) => ({
  flow_id: "f1", step: 4, run_id: null, companies: [], rows: [], identity_run_id: null, identity: null, schema_choice,
  settings: {}, repeat: {}, repeat_rows: [], source: "upload", reporting_year: 2025,
});

describe("Argus flow head (F1, app-layout-linear slice 5)", () => {
  // The page title is no longer the chosen schema's name: the head reads `New extraction / <flow id>` (AC-54).
  it("names the flow whether or not a schema is chosen", async () => {
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ kind: "schema", schema_id: "sch_capex", version: 1 }) as never);
    vi.spyOn(api, "getSchema").mockResolvedValue({ name: "Transition capex facts" } as never);
    render(<ArgusFlow flowId="f1" param="settings" />);
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toMatch(/^New extraction\s*\/\s*f1/);
  });

  it("keeps the same head while no schema is chosen", async () => {
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(null) as never);
    render(<ArgusFlow flowId="f1" param="settings" />);
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toMatch(/^New extraction\s*\/\s*f1/);
  });
});

// app-layout-linear slice 4 replaced the workspace overview (flow viewer, pinned ask box, status line): these cover the new page.
function stubWorkspace(runs: unknown[] = [], items: unknown[] = []) {
  vi.spyOn(api, "listRuns").mockResolvedValue({ runs } as never);
  vi.spyOn(api, "listReviewItems").mockResolvedValue({ items } as never);
  vi.spyOn(api, "listDrafts").mockResolvedValue({ drafts: [] } as never);
  vi.spyOn(api, "listFeeds").mockResolvedValue({ feeds: [] } as never);
  vi.spyOn(api, "lastMonthlyRun").mockResolvedValue(null as never);
  vi.spyOn(api, "listAgentSkills").mockResolvedValue([]);
}
const renderWorkspace = (id: WorkspaceId, canAsk = false) => render(<QueryClientProvider client={createQueryClient()}><WorkspacePage id={id} canAsk={canAsk} /></QueryClientProvider>);

describe("Workspace page (slice 4)", () => {
  it("has four pills with the first pressed, and one band per process with a card per step", async () => {
    stubWorkspace();
    const { container } = renderWorkspace("stewardiq");
    const pills = await screen.findAllByRole("button", { pressed: true });
    expect(pills.map((b) => b.textContent)).toEqual(["Needs you 0"]);
    expect(screen.getAllByRole("button", { pressed: false }).map((b) => b.textContent)).toEqual(["Running 0", "Runs this month 0", "Last run —"]);
    const w = WORKSPACES.find((x) => x.id === "stewardiq")!;
    expect(container.querySelectorAll(".wsp-band")).toHaveLength(w.processes.length);
    expect(container.querySelectorAll(".wsp-step")).toHaveLength(w.processes.reduce((n, p) => n + p.steps.length, 0));
    expect(container.querySelector(".hub-step")).toBeNull();
  });

  it("asks from a head button that opens the pinned chat, and has no button without the right to ask", async () => {
    stubWorkspace();
    const { unmount } = renderWorkspace("stewardiq", true);
    expect(screen.queryByRole("complementary", { name: "Ask ARP" })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Ask about StewardIQ" }));
    expect(screen.getByRole("complementary", { name: "Ask ARP" })).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("complementary", { name: "Ask ARP" })).toBeNull();
    unmount();
    renderWorkspace("stewardiq");
    await screen.findByRole("heading", { level: 1, name: "StewardIQ" });
    expect(screen.queryByRole("button", { name: /^Ask about/ })).toBeNull();
  });

  it("says so when the backend does not answer", async () => {
    stubWorkspace();
    vi.spyOn(api, "listRuns").mockRejectedValue(new Error("runs down"));
    renderWorkspace("stewardiq");
    expect(await screen.findByText(/Runs could not be loaded: runs down/)).toBeTruthy();
  });

  it("lists a failed run under Activity with Resume", async () => {
    stubWorkspace([{ run_id: "r1", run_type: "theme", status: "failed", created_at: "2026-11-30T08:00:00Z", company_count: 0, completed_count: 0, failed_count: 0 }]);
    const resume = vi.spyOn(api, "resumeRun").mockResolvedValue({} as never);
    renderWorkspace("rdLab");
    fireEvent.click(await screen.findByRole("button", { name: "Resume" }));
    await waitFor(() => expect(resume).toHaveBeenCalledWith("r1"));
  });
});

describe("Workspace page with data (slice 4)", () => {
  const item = (key: string, kind: string) => ({ run_id: "r1", item_key: key, kind, run_type: "theme", payload: {}, state: "pending", escalated: false, high_risk: false, decision: null });
  const running = { run_id: "r1", run_type: "theme", status: "running", created_at: "2026-11-30T08:00:00Z", company_count: 8, completed_count: 2, failed_count: 0 };

  it("lists the items under Needs you with kind pills, and the rows of a pressed KPI", async () => {
    stubWorkspace([running], [item("k1", "value"), item("k2", "conflict"), item("k3", "conflict")]);
    renderWorkspace("rdLab");
    expect((await screen.findAllByText("Showing 3 of 3")).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: /^Conflict/ }));
    expect(screen.getAllByText("Showing 2 of 2").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: /^Running/ }));
    expect(screen.getAllByText("25 %").length).toBeGreaterThan(0);
  });

  it("remembers the step that was opened", async () => {
    stubWorkspace();
    const { container } = renderWorkspace("rdLab");
    await screen.findByRole("heading", { level: 1 });
    const link = container.querySelector("a.wsp-step") as HTMLAnchorElement;
    fireEvent.click(link);
    expect(link.getAttribute("href")).toMatch(/^#\//);
  });
});

describe("StewardIQ page titles (F8)", () => {
  it("names the Priority worklist screen", async () => {
    vi.spyOn(api, "getHouseUniverse").mockResolvedValue({ source: "sample", issuers: 3, set_by: null } as never);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } })));
    render(<StewardWorkflow initialTab="workbench" />);
    expect(screen.getByRole("heading", { level: 1, name: "Priority worklist" })).toBeTruthy();
  });
});

describe("Taxonomies (F13)", () => {
  it("shows the status as text with a marker", async () => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({
      taxonomies: [{ taxonomy_id: "t1", name: "Electrolyser makers", derivation_method: "manual", version: 1, status: "ratified", ratified_by: "approver1", theme: { activities: [] } }],
    } as never);
    const { container } = render(<TaxonomyLibrary onUseInTheme={() => {}} />);
    await screen.findByText("ratified by approver1");
    expect(container.querySelector(".status-dot[data-state='ratified']")).not.toBeNull();
    expect(container.querySelector(".row-chevron")?.getAttribute("aria-hidden")).toBe("true");
  });
});

describe("Agent empty state (F10)", () => {
  it("offers example questions that fill the composer", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(() => Promise.resolve(new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } }))));
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
    render(<Agent selected={null} onSelect={() => {}} canAsk focusToken={0} pendingAsk={null} onPendingAskTaken={() => {}} />);
    const q = await screen.findByRole("button", { name: "What is our total equity exposure by sector?" });
    fireEvent.click(q);
    expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toBe("What is our total equity exposure by sector?");
  });

  it("says Steps on the tab and in the placeholder when no plan is selected (AC-20)", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(() => Promise.resolve(new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } }))));
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
    render(<Agent selected={null} onSelect={() => {}} canAsk focusToken={0} pendingAsk={null} onPendingAskTaken={() => {}} />);
    fireEvent.click(await screen.findByRole("tab", { name: "Steps" }));
    expect(screen.getByText("The selected plan’s steps, changes and audit trail show here.")).toBeTruthy();
    expect(screen.queryByRole("tab", { name: "Script" })).toBeNull();
  });
});

describe("Review controls (F2, F11, F12)", () => {
  it("puts Review, History, comment and the extra link in one quiet row, and names the document type", async () => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a1", name: "a1", role: "approver" } as never);
    vi.spyOn(api, "getItemContext").mockResolvedValue({
      etag: "e", blind: false, decisions: [{ decision: "approve", role: "analyst", decided_at: "2026-11-29T09:05:00", step: "first" }],
      evidence: [{ doc_type: "10-K", quote: "q", page: 3, page_text: null, company_id: null, source_filename: null }],
      documents: [{ doc_id: "d1", doc_type: "10-K", title: "RWE report", pages: 12 }],
      failed_checks: [], route_reasons: [], field_definition: null, value: null, confidence: null,
    } as never);
    const { container } = render(
      <ReviewControls runId="r1" itemKey="k1" item={{ kind: "value", state: "pending", escalated: false, decision: null }} onDone={() => {}} onOpenSource={() => {}} extra={<a href="#/x">How was this found?</a>} />,
    );
    const quiet = container.querySelector(".review-quiet")!;
    expect(Array.from(quiet.children).map((c) => c.textContent)).toEqual(["Review", "History", "Add a comment", "How was this found?"]);
    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    await waitFor(() => expect(screen.getByText(/"q"/).textContent).toContain("[Annual report]"));
    expect(screen.getByRole("option", { name: /RWE report \[Annual report\]/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    expect(await screen.findByText(/29 Nov 2026, 09:05/)).toBeTruthy();
  });
});

describe("Process board opening position (F3)", () => {
  /** A board 5 cards wide: card i is 180 px wide at x = 200 i, in a window `width` px wide. */
  function board(width: number) {
    const ol = document.createElement("ol");
    ol.style.paddingLeft = "0px";
    ol.style.paddingRight = "0px";
    let left = 0;
    Object.defineProperty(ol, "scrollLeft", { configurable: true, get: () => left, set: (v: number) => (left = Math.max(0, Math.min(v, 1000 - width))) });
    Object.defineProperty(ol, "clientWidth", { configurable: true, value: width });
    ol.getBoundingClientRect = () => ({ left: 0, right: width, width, top: 0, bottom: 0, height: 0, x: 0, y: 0, toJSON: () => ({}) });
    for (let i = 0; i < 5; i++) {
      const li = document.createElement("li");
      li.getBoundingClientRect = () => ({ left: 200 * i - left, right: 200 * i - left + 180, width: 180, top: 0, bottom: 0, height: 0, x: 0, y: 0, toJSON: () => ({}) });
      ol.append(li);
    }
    document.body.append(ol);
    return ol;
  }

  it("moves the cut card out of view and stays scrolled to the waiting step", () => {
    const ol = board(400);
    centreStep(ol, 3);
    expect(ol.scrollLeft).toBe(580); // card 3 is now the first card
    ol.remove();
  });
});
