// Issuer War-Room page (spec stewardiq-issuer-war-room-design), against a stubbed API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { IssuerWarRoom } from "../src/features/stewardiq/IssuerWarRoom";

const U = "11111111-1111-4111-8111-111111111111";
const ROOM = {
  company_uuid: U, issuer_name: "RWE AG", sector: "Power & Utilities", country: "DE", identifiers: { ISIN: "DE0007037129" },
  programmes: [
    { programme_id: "ai", label: "AI", status: "none", objective_count: 0 },
    { programme_id: "climate", label: "Climate", status: "enrolled", objective_count: 2 },
    { programme_id: "nature", label: "Nature", status: "proposed", objective_count: 0 },
  ],
  engagements: [{ engagement_id: "e1", theme: "Coal exit", status: "open", interaction_class: "Engagement", voice_eligible: true,
    collaboration_mode: "Individual", coalition_role: "N/A (Individual)", max_allowed_influence: 5, started_at: null }],
  objectives: [],
  watchdog: { commitments: [{ commitment_id: "c1", engagement_id: "e1", text: "Publish SBTi target", status: "open", watchdog_verdict: null,
    verified_doc_id: null, verified_xbrl_tag: null, target_date: "2026-12-31" }], counts: { total: 1, open: 1, fulfilled: 0, broken: 0 } },
  programme_assessments: [],
  voice_assessments: [{ assessment_id: "v1", objective_id: "o1", engagement_id: "e1", assessment_date: "2026-05-02", influence_level: 2,
    validation_required: false, validation_status: "Not Required", assessed_by: "ana", validator_name: null }],
  sector_barriers: { sector: "Power & Utilities", barriers: [{ code: "PWR-T1", sector: "Power & Utilities", region: "EU",
    category: "Technology", criterion: "LCOE vs fossil", rating: "H", confidence: "high", last_verified: "2026-08-14" }] },
  votes: [],
};
const HISTORY = { items: [{ id: "a1", kind: "dialogue", occurred_at: "2026-03-01T00:00:00+00:00", summary: "Call with CFO", actor: "bob" }] };

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function stub(issuers: unknown[] = [], room: unknown = ROOM) {
  const fetch = vi.fn(async (input: RequestInfo | URL) => {
    const u = String(input instanceof Request ? input.url : input);
    if (u.includes("/brief")) return new Response("# PM brief: RWE AG\n", { status: 200, headers: { "Content-Type": "text/markdown" } });
    if (u.includes("/history")) return json(HISTORY);
    if (u.includes("/warroom")) return room ? json(room) : json({ detail: `Unknown company ${U}` }, 404);
    return json({ issuers });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

function show(params: string[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><IssuerWarRoom params={params} /></QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Issuer War-Room", () => {
  it("lists issuers as links and searches through ?q=", async () => {
    const fetch = stub([{ company_uuid: U, name: "RWE AG", sector: "Power & Utilities", country: "DE", engagement_count: 1 }]);
    show([]);
    const link = await screen.findByRole("link", { name: "RWE AG" });
    expect(link.getAttribute("href")).toBe(`#/issuerWarRoom/${U}`);
    fireEvent.change(screen.getByLabelText("Search issuers"), { target: { value: "rw" } });
    await vi.waitFor(() => expect(fetch.mock.calls.some(([r]) => String(r instanceof Request ? r.url : r).includes("q=rw"))).toBe(true));
  });

  it("shows the empty list text", async () => {
    stub([]);
    show([]);
    expect(await screen.findByText("No issuers with engagements yet.")).toBeTruthy();
  });

  it("shows the issuer, programme chips, tabs and timeline", async () => {
    stub();
    show([U]);
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("RWE AG");
    expect(screen.getByText("Power & Utilities · DE")).toBeTruthy();
    expect(screen.getByText("Enrolled")).toBeTruthy();
    expect(screen.getByText("Nature: Proposed")).toBeTruthy();
    expect(screen.getByText("VOICE cap L5")).toBeTruthy();
    expect(await screen.findByText("2026-03-01 · Call with CFO")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Watchdog" }));
    expect(screen.getByText("Open 1 · Fulfilled 0 · Broken 0 · Total 1")).toBeTruthy();
    expect(screen.getByText("Publish SBTi target")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "VOICE" }));
    expect(screen.getByText("L2")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Barriers" }));
    expect(screen.getByText("LCOE vs fossil")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Votes" }));
    expect(screen.getByText("No votes recorded.")).toBeTruthy();
  });

  it("downloads the PM brief as brief_<uuid>.md", async () => {
    stub();
    const names: string[] = [];
    vi.stubGlobal("URL", Object.assign(globalThis.URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { names.push(this.download); });
    show([U]);
    fireEvent.click(await screen.findByRole("button", { name: "PM brief" }));
    await vi.waitFor(() => expect(names).toEqual([`brief_${U}.md`]));
    click.mockRestore();
  });

  it("names an unknown company", async () => {
    stub([], null);
    show([U]);
    expect(await screen.findByText(`Unknown company ${U}`)).toBeTruthy();
  });
});
