// StewardIQ Reporting tab (spec stewardiq-reporting-design).
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StewardReporting } from "../src/features/stewardiq/reporting/StewardReporting";
import { canRatify, e8Label } from "../src/features/stewardiq/reporting/reporting";
import { setMe } from "../src/lib/auth";

const LEDGER = {
  audience: "external",
  view: "v_voice_layer_a_external",
  columns: ["case_id"],
  column_count: 50,
  row_count: 2,
  masked_l3_count: 1,
  excluded_dialogues_count: 1,
  rows: [
    { case_id: "c1", objective_id: "o1", issuer_name: "Alpha Steel", objective_description: "Set targets.", reportable_influence_level: 4, derived_voice_category: "Transformation", reporting_gate_status: "REPORTABLE" },
    { case_id: "c2", objective_id: "o2", issuer_name: "Delta Chemicals", objective_description: "Publish a plan.", reportable_influence_level: null, derived_voice_category: "Pending Assessment", reporting_gate_status: "HELD - PENDING VALIDATION" },
  ],
};

const RUN = {
  report_run_id: "rep_1", framework: "fir_voice", generated_by: "analyst1", created_at: "2026-11-29T12:00:00+00:00",
  ratified_by: null, ratified_at: null, e8_style_status: "clean", flag_count: 0, anonymised: false, content_sha256: "x",
};
type Call = { method: string; url: string; body: unknown };

/** Routes the page's requests; returns the calls it saw. */
function stub(role: string, runs: object[] = [], userId = "u1") {
  const calls: Call[] = [];
  setMe({ user_id: userId, name: userId, role: role as "viewer" | "analyst" | "approver" });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = req ? req.url : String(input);
    const method = req ? req.method : (init?.method ?? "GET");
    const raw = req ? await req.clone().text() : (init?.body as string | undefined);
    calls.push({ method, url, body: raw ? JSON.parse(raw) : undefined });
    let body: unknown = LEDGER;
    if (url.includes("/api/me")) body = { user_id: userId, name: userId, role, roles: [] };
    else if (url.includes("/style/check")) body = { flags: /we secured/.test(raw ?? "") ? [{ phrase: "we secured", suggestion: "Say what the company committed to." }] : [] };
    else if (url.includes("/layer-b/runs") && url.includes("/ratify")) body = { ...RUN, status: "ratified", ratified_by: userId };
    else if (url.endsWith("/layer-b/runs") && method === "POST") body = { ...RUN, status: "draft", markdown: "x", e8_flags: [] };
    else if (url.includes("/layer-b/runs/") && url.includes("/export")) return new Response("# md", { status: 200, headers: { "Content-Disposition": 'attachment; filename="r.md"' } });
    else if (url.endsWith("/layer-b/runs")) body = { runs };
    else if (url.endsWith("/layer-b")) body = { framework: "fir_voice", toggles: {}, markdown: "# FIR VOICE Stewardship Outcome Brief", row_count: 5, masked_l3_count: 1, e8_status: "clean", e8_flags: [] };
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}

function mount() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <StewardReporting />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  setMe(null);
  vi.unstubAllGlobals();
});

describe("Reporting helpers", () => {
  it("labels the E8 result", () => {
    expect(e8Label([])).toBe("clean (0 flags)");
    expect(e8Label([{}])).toBe("flagged (1 flag)");
    expect(e8Label([{}, {}])).toBe("flagged (2 flags)");
  });
  it("lets only a different approver ratify a draft", () => {
    const draft = { status: "draft", generated_by: "analyst1" };
    expect(canRatify(draft, { role: "approver", user_id: "approver1" })).toBe(true);
    expect(canRatify(draft, { role: "approver", user_id: "Analyst1" })).toBe(false);
    expect(canRatify(draft, { role: "analyst", user_id: "x" })).toBe(false);
    expect(canRatify({ ...draft, status: "ratified" }, { role: "approver", user_id: "approver1" })).toBe(false);
    expect(canRatify(draft, null)).toBe(false);
  });
});

describe("Layer A ledger", () => {
  it("lists the rows with counts and withholds the held level", async () => {
    stub("analyst");
    mount();
    expect(await screen.findByText("Alpha Steel")).toBeTruthy();
    expect(screen.getByText("50 columns · 2 rows · 1 held · 1 dialogue excluded")).toBeTruthy();
    expect(screen.getByText("withheld")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Download CSV" })).toBeTruthy();
  });
});

describe("Layer A audience", () => {
  it("hides the internal audit choice from a viewer", async () => {
    stub("viewer");
    mount();
    expect(await screen.findByText("Alpha Steel")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Internal audit" })).toBeNull();
  });
  it("asks for the internal audit view when an analyst picks it", async () => {
    const calls = stub("analyst");
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Internal audit" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("audience=internal_audit"))).toBe(true));
  });
});

describe("Layer B narrative", () => {
  it("generates, re-checks E8 after an edit and saves the draft once", async () => {
    const calls = stub("analyst", [], "analyst1");
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Layer B narrative" }));
    await screen.findByText("No saved reports yet.");
    await waitFor(() => expect((screen.getByRole("button", { name: "Generate" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Generate" }));
    const box = (await screen.findByDisplayValue("# FIR VOICE Stewardship Outcome Brief")) as HTMLTextAreaElement;
    expect(screen.getByText("E8 style check: clean (0 flags)")).toBeTruthy();
    fireEvent.change(box, { target: { value: "we secured it" } });
    expect(await screen.findByText("E8 style check: flagged (1 flag)", {}, { timeout: 2000 })).toBeTruthy();
    expect(screen.getByText(/Say what the company committed to/)).toBeTruthy();
    const save = screen.getByRole("button", { name: "Save draft" });
    await act(async () => {
      fireEvent.click(save);
      fireEvent.click(save);
    });
    await screen.findByRole("button", { name: "Saved" });
    const posts = calls.filter((c) => c.method === "POST" && c.url.endsWith("/layer-b/runs"));
    expect(posts).toHaveLength(1);
    expect(posts[0].body).toMatchObject({ framework: "fir_voice", markdown: "we secured it" });
  });

  it("lets a different approver ratify a draft and export a ratified run", async () => {
    const calls = stub("approver", [{ ...RUN, status: "draft" }, { ...RUN, report_run_id: "rep_2", status: "ratified", ratified_by: "approver1" }], "approver2");
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Layer B narrative" }));
    const ratify = await screen.findByRole("button", { name: "Ratify" });
    await waitFor(() => expect((ratify as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(ratify);
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/layer-b/runs/rep_1/ratify"))).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "Export PDF" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("/layer-b/runs/rep_2/export?format=pdf"))).toBe(true));
  });

  it("sends one ratify for a double click and keeps the button off", async () => {
    const calls = stub("approver", [{ ...RUN, status: "draft" }], "approver2");
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Layer B narrative" }));
    const ratify = (await screen.findByRole("button", { name: "Ratify" })) as HTMLButtonElement;
    await waitFor(() => expect(ratify.disabled).toBe(false));
    await act(async () => {
      fireEvent.click(ratify);
      fireEvent.click(ratify);
    });
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/ratify"))).toBe(true));
    expect(calls.filter((c) => c.url.endsWith("/ratify"))).toHaveLength(1);
    expect(ratify.disabled).toBe(true);
  });

  it("shows a refused ratify and lets the approver try again", async () => {
    stub("approver", [{ ...RUN, status: "draft" }], "approver2");
    const routed = globalThis.fetch;
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = input instanceof Request ? input.url : String(input);
      if (url.endsWith("/ratify")) {
        return new Response(JSON.stringify({ detail: "E8 style gate: 1 flagged phrase(s)" }), { status: 409, headers: { "Content-Type": "application/json" } });
      }
      return routed(input, init);
    });
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Layer B narrative" }));
    const ratify = (await screen.findByRole("button", { name: "Ratify" })) as HTMLButtonElement;
    await waitFor(() => expect(ratify.disabled).toBe(false));
    fireEvent.click(ratify);
    expect((await screen.findByRole("alert")).textContent).toContain("E8 style gate");
    await waitFor(() => expect(ratify.disabled).toBe(false));
  });

  it("disables ratify for the draft's own author", async () => {
    stub("approver", [{ ...RUN, status: "draft", generated_by: "approver1" }], "approver1");
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Layer B narrative" }));
    const ratify = (await screen.findByRole("button", { name: "Ratify" })) as HTMLButtonElement;
    await new Promise((r) => setTimeout(r, 50));
    expect(ratify.disabled).toBe(true);
  });
});
