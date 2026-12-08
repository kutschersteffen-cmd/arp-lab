// Ask ARP pinned on each page sends what the page shows as the agent turn's context (spec agent-panel D2).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { triageApi } from "../src/features/stewardiq/triage/triage";
import { ArgusDetail } from "../src/pages/ArgusDetail";
import { ArgusLedger } from "../src/pages/ArgusLedger";
import { ArgusResults } from "../src/pages/ArgusResults";
import { ArgusOverview } from "../src/pages/ArgusOverview";
import { WorkspacePage } from "../src/pages/WorkspacePage";
import { TaxonomyLibrary } from "../src/pages/TaxonomyLibrary";
import type { ArgusFlow, ExtractedField, ExtractionRecord } from "../src/types";
import { turn } from "./agentTurn";

let post: ReturnType<typeof vi.spyOn<typeof api, "postAgentTurn">>;

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn();
  window.location.hash = "";
  vi.spyOn(api, "listAgentSkills").mockResolvedValue([]);
  post = vi.spyOn(api, "postAgentTurn").mockResolvedValue(turn());
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "analyst" as const });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** Types a question into the panel and returns the context of the request it sent. */
async function askAndRead(about: string) {
  fireEvent.change(await screen.findByLabelText(`Ask about ${about}`), { target: { value: "Q?" } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
  await waitFor(() => expect(post).toHaveBeenCalled());
  return post.mock.calls.at(-1)![0].context;
}

const field = (id: string): ExtractedField => ({ field_id: id, field_name: id, value: 12, citations: [], confidence: 0.9, grounded: true, conflicting_sources: false,
  value_state: "found", period_end: "2025-12-31", route: "review", route_reasons: [], checks: [] }) as unknown as ExtractedField;
const record = { company_id: "c1", issuer_key: "kc1", ticker: null, name: "Alpha AG", schema_id: "s", run_id: "run1", fields: [field("capex")], overall_confidence: 0.9, needs_review: false, generated_at: "" } as unknown as ExtractionRecord;
const item = { item_key: "kc1:capex:2025-12-31", kind: "value", run_id: "run1", run_type: "extraction", payload: {}, state: "pending", escalated: false, high_risk: false, decision: null };
const flow = { flow_id: "f1", run_id: "run1", companies: [{ company_id: "c1", name: "Alpha AG" }], repeat: {}, repeat_rows: [], schema_choice: null } as unknown as ArgusFlow;

function stubResults() {
  vi.spyOn(api, "getExtractionResults").mockResolvedValue({ total: 1, results: [record] } as never);
  vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [item] } as never);
  vi.spyOn(api, "getExtractionReviewDecisions").mockResolvedValue({ decisions: {} } as never);
}

describe("context per page", () => {
  it("Argus Results: the run it shows", async () => {
    stubResults();
    vi.spyOn(api, "flowAssist").mockResolvedValue({ message: "m", template: "t", issues: 1, actions: [], quick_keys: [item.item_key] });
    render(<ArgusResults flow={flow} />);
    fireEvent.click(await screen.findByRole("button", { name: "Ask about these results" }));
    expect(await askAndRead("these results")).toEqual({ workspace: "argus", run_id: "run1" });
  });

  it("Argus Detail: the row's run and company", async () => {
    stubResults();
    vi.spyOn(api, "itemAssist").mockResolvedValue({ definition: "d", suggestion: "Approve", message: "m", template: "t" } as never);
    vi.spyOn(api, "getItemContext").mockResolvedValue({ item, value: record.fields[0], failed_checks: [], route_reasons: [], corrections: [], conflict: null, confidence: null,
      state: "pending", decisions: [], etag: "e", evidence: [], documents: [], field_definition: null, prior_period: null, published: null, blind: false } as never);
    render(<ArgusDetail flow={flow} itemKey={item.item_key} title="Capex facts" />);
    fireEvent.click(await screen.findByRole("button", { name: "Ask about this value" }));
    expect(await askAndRead("Alpha AG, capex")).toEqual({ workspace: "argus", run_id: "run1", company_id: "c1" });
  });

  it("Argus ledger: the ledger's company", async () => {
    vi.spyOn(api, "getArgusLedger").mockResolvedValue({ company_id: "rwe", name: "RWE", ticker: null, lei: null, isin: null, cik: null, country: null, sector: null,
      rows: [{ field: "Total capex", values: { "2025": 1 }, change: null, last_run: "29 Nov" }], runs: [] });
    render(<ArgusLedger companyId="rwe" />);
    expect(await askAndRead("RWE")).toEqual({ workspace: "argus", company_id: "rwe" });
  });

  it("Argus Overview: the workspace only", async () => {
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x").pathname;
      if (path === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
      return json(path === "/api/runs" || path === "/api/argus/runs" ? { runs: [], next_cursor: null } : path === "/api/argus/flows" ? { flows: [] } : path === "/api/review/items" ? { items: [] } : []);
    }));
    render(<QueryClientProvider client={createQueryClient()}><ArgusOverview /></QueryClientProvider>);
    const box = (await screen.findByLabelText("Ask about Argus")) as HTMLInputElement;
    await waitFor(() => expect(box.disabled).toBe(false));
    expect(await askAndRead("Argus")).toEqual({ workspace: "argus" });
  });

  it("the workspace hubs: the router's name of each workspace", async () => {
    vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [] } as never);
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
    vi.spyOn(api, "listDrafts").mockResolvedValue({ drafts: [] } as never);
    vi.spyOn(api, "listFeeds").mockResolvedValue({ feeds: [] } as never);
    vi.spyOn(api, "lastMonthlyRun").mockResolvedValue(null as never);
    vi.spyOn(triageApi, "queue").mockResolvedValue({ pending_count: 0 } as never);
    vi.spyOn(api, "listEngagementRecords").mockResolvedValue({ records: [] } as never);
    const seen: unknown[] = [];
    for (const [id, about] of [["transitionIntel", "Transition Intel"], ["rdLab", "R&D Lab"], ["dataHub", "Data Hub"]] as const) {
      render(<QueryClientProvider client={createQueryClient()}><WorkspacePage id={id} canAsk /></QueryClientProvider>);
      fireEvent.click(await screen.findByRole("button", { name: `Ask about ${about}` }));
      seen.push((await askAndRead(about)).workspace);
      cleanup();
    }
    expect(seen).toEqual(["transition", "rd_lab", "data_hub"]);
  });

  it("the R&D Lab pages: rd_lab", async () => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    render(<TaxonomyLibrary canAsk />);
    expect(await askAndRead("Taxonomies")).toEqual({ workspace: "rd_lab" });
  });
});
