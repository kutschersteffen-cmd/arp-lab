// The Inspector (spec app-layout-linear, slice 7): AC-68 to AC-70.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { ArgusInspector } from "../src/pages/ArgusInspector";
import { createQueryClient } from "../src/lib/queryClient";
import { actionEntry, firstStageWithCalls, inspectorEvents, type CallSummary } from "../src/lib/runTrace";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const run = { run_id: "R", run_type: "extraction", status: "completed", created_at: "2026-12-06T10:00:00Z", updated_at: "2026-12-06T10:05:00Z", params: { schema_name: "S" },
  company_count: 1, completed_count: 1, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0 };
const call = (id: number, stage: string, extra: Partial<CallSummary> = {}): CallSummary => ({ call_id: id, attempt_no: 1, company_id: "C", field_id: "F", field_ids: ["F"], stage: stage as CallSummary["stage"], role: "extractor",
  provider: "p", model: "gemini-x", prompt_version: "v1", input_tokens: 100, output_tokens: 10, cache_read_tokens: 38, cache_creation_tokens: 0, cost_usd: 0.11, seconds: 30, error: null, fallback_from: null, retry_no: 0,
  created_at: `2026-12-06T10:0${id}:00Z`, chunks: [], ...extra });
const calls = [call(1, "read"), call(2, "extract", { error: "timed out" }), call(3, "check")];

function stub(viewer = false) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    const stage = url.searchParams.get("stage");
    if (url.pathname === "/api/runs") return json({ runs: [run] });
    if (url.pathname === "/api/runs/R/calls") return json(calls.filter((c) => !stage || c.stage === stage));
    if (url.pathname === "/api/runs/R/progress") return json({ companies: [{ company_id: "C", name: "Acme", percent: 100, stages: {} }] });
    if (url.pathname === "/api/runs/R/attempts") return json([{ attempt_no: 1, status: "completed", started_at: "2026-12-06T10:00:00Z", ended_at: "2026-12-06T10:09:00Z", resumed_from: null, principal: null }]);
    const m = /^\/api\/model-calls\/(\d+)$/.exec(url.pathname);
    if (m) return json({ ...calls[Number(m[1]) - 1], system: null, prompt: viewer ? null : `PROMPT-${m[1]}`, answer: null, redacted: viewer });
    return json({});
  }));
}
function Hash() { return <p data-testid="hash">{useLocation().pathname}</p>; }
function mount(path: string, ids: [string | null, string | null, string | null]) {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Hash />
        <Routes>
          <Route path="*" element={<ArgusInspector runId={ids[0]} companyId={ids[1]} fieldId={ids[2]} />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Inspector page", () => {
  it("AC-68: the seven tabs, each stage count equal to its calls", async () => {
    stub();
    mount("/argus/inspector/R/C/F", ["R", "C", "F"]);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Extract 1" })).toBeTruthy());
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Inputs", "Read 1", "Find 0", "Extract 1", "Check 1", "Combine 0", "Issues 1"]);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("Acme · F");
  });

  it("opens on the first stage with a call and shows the action log, oldest first", async () => {
    stub();
    mount("/argus/inspector/R/C/F", ["R", "C", "F"]);
    await screen.findByRole("tab", { name: "Read 1" });
    expect(screen.getByRole("tab", { name: "Read 1" }).getAttribute("aria-selected")).toBe("true");
    const items = within(screen.getByText("Action log").closest("div")!).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual([expect.stringContaining("Text read"), expect.stringContaining("Attempt 1 failed"), expect.stringContaining("Verifier")]);
  });

  it("without company and field it picks the call with an error", async () => {
    stub();
    mount("/argus/inspector/R", ["R", null, null]);
    await waitFor(() => expect(screen.getByTestId("hash").textContent).toBe("/argus/inspector/R/C/F"));
  });

  it("with a company but no field it picks that company's first value", async () => {
    stub();
    mount("/argus/inspector/R/C", ["R", "C", null]);
    await waitFor(() => expect(screen.getByTestId("hash").textContent).toBe("/argus/inspector/R/C/F"));
  });

  it("AC-69: a viewer sees Hidden for your role and no prompt", async () => {
    stub(true);
    mount("/argus/inspector/R/C/F", ["R", "C", "F"]);
    fireEvent.click(await screen.findByRole("button", { name: "Full answer" }));
    expect(await screen.findByText("Hidden for your role")).toBeTruthy();
    expect(screen.queryByText(/PROMPT-/)).toBeNull();
  });

  it("AC-70: an analyst sees the prompt of the Read call", async () => {
    stub();
    mount("/argus/inspector/R/C/F", ["R", "C", "F"]);
    fireEvent.click(await screen.findByRole("button", { name: "Full answer" }));
    expect(await screen.findByText("PROMPT-1")).toBeTruthy();
  });
});

describe("inspector helpers", () => {
  it("events interleave calls and attempts by time; stage tab and entries", () => {
    const events = inspectorEvents(calls, [{ attempt_no: 1, status: "failed", started_at: "2026-12-06T09:59:00Z", ended_at: "2026-12-06T10:09:00Z", resumed_from: null, principal: null }]);
    expect(events.map((e) => e.text.split(" ")[0] + e.text.split(" ")[1])).toEqual(["Attempt1", "Read·", "Extract·", "Check·", "Attempt1"]);
    expect(firstStageWithCalls({ read: 0, find: 0, extract: 2, check: 0, combine: 0 })).toBe("extract");
    expect(firstStageWithCalls({ read: 0, find: 0, extract: 0, check: 0, combine: 0 })).toBe("read");
    expect(actionEntry(calls[1])).toMatchObject({ title: "Attempt 1 failed", failed: true });
  });
});
