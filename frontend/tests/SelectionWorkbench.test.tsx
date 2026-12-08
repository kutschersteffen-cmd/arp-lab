// StewardIQ slice 6: the Selection Workbench page against a stubbed lifecycle API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { allowedActions, formatExposure, historyLine } from "../src/features/stewardiq/selectionApi";

const A = "00000000-0000-0000-0000-00000000000a";
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const exp = (id: string, programme_id: string, title: string) => ({
  expectation_id: id, programme_id, title, expectation_rule: "r", ambition_level: "Operational", display_order: 1,
  status: "No Data", observed_value: null, assessment_summary: null, assessed_by: null, assessed_at: null,
});
let openReview: Record<string, unknown> | null;
let history: Record<string, unknown>[];
const calls: { method: string; url: string; body?: unknown }[] = [];

function candidate() {
  return {
    company_uuid: A, name: "Alpha AG", sector: null, country: null, exposure_eur: 55_000_000, active_programmes: [],
    open_review: openReview ? { review_id: "rev_1", review_status: openReview.review_status, analyst_id: "dev", four_eyes_required: openReview.four_eyes_required, action_count: 1 } : null,
  };
}

function dossier() {
  return {
    company: candidate(),
    programmes: [
      { programme_id: "ai", label: "AI", active: false, expectations: [exp("exp_ai_policy", "ai", "Published responsible AI policy")] },
      { programme_id: "climate", label: "Climate", active: false, expectations: [exp("exp_climate_targets", "climate", "Science-based emission reduction targets")] },
    ],
    history,
    open_review: openReview,
  };
}

beforeEach(() => {
  openReview = null;
  history = [];
  calls.length = 0;
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = urlOf(input);
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    const raw = input instanceof Request ? await input.clone().text() : init?.body ? String(init.body) : "";
    calls.push({ method, url, body: raw ? JSON.parse(raw) : undefined });
    if (url.includes("/api/me")) return json({ user_id: "dev", name: "dev", role: "approver" });
    if (url.includes("/api/waiting")) return json({ total: 0, by_type: {} });
    if (url.includes("/api/runs")) return json({ runs: [] });
    if (url.includes("/lifecycle/candidates")) return json({ queue: "all", count: 1, candidates: [candidate()] });
    if (url.endsWith("/dossier")) return json(dossier());
    if (url.endsWith("/stage") && method === "PUT") {
      const body = JSON.parse(raw);
      const four = body.actions.some((a: { action: string }) => a.action === "INCLUDE" || a.action === "TERMINATE");
      openReview = { review_id: "rev_1", company_uuid: A, review_type: "initial_inclusion", review_status: four ? "Pending_Four_Eyes" : "Staged", analyst_id: "dev", four_eyes_required: four, interaction_class: "Engagement", coalition_role: "N/A (Individual)", rationale_memo: body.rationale_memo, exposure_eur_snapshot: 55_000_000, actions: body.actions, created_at: "2026-11-29T12:00:00+00:00" };
      return json(openReview);
    }
    if (url.endsWith("/ratify")) {
      if (openReview?.four_eyes_required) return json({ detail: "Four-eyes rule: selection ratification needs an approver who is not an author" }, 403);
      history = [{ lifecycle_event_id: "lce_1", programme_id: "ai", action: "DECLINE_MONITOR", exit_reason_code: null, actor_id: "dev", validator_id: null, review_id: "rev_1", effective_at: "2026-11-29T12:01:00+00:00" }];
      openReview = null;
      return json({ review_id: "rev_1", review_status: "Ratified", ratified_by: "dev", events: history });
    }
    if (url.endsWith("/assessments")) return json({ assessment_id: "pas_1", expectation_id: "exp_ai_policy", status: "Gap", source_kind: "MANUAL", observed_value: null, assessment_summary: null, assessed_by: "dev", assessed_at: "t" });
    return json({});
  }));
  setToken(`t_${Math.random()}`);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderPage() {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={["/selection"]}>
        <AppEntry />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function choose() {
  renderPage();
  fireEvent.click(await screen.findByRole("button", { name: /Alpha AG/ }));
  await screen.findByRole("heading", { name: "Alpha AG" });
}

describe("Selection Workbench", () => {
  it("lists candidates with queue buttons and exposure", async () => {
    renderPage();
    expect(await screen.findByRole("heading", { name: "Selection Workbench" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "All" }).getAttribute("aria-pressed")).toBe("true");
    for (const q of ["Inclusion", "Continuation", "Staged"]) expect(screen.getByRole("button", { name: q }).getAttribute("aria-pressed")).toBe("false");
    expect(await screen.findByText("EUR 55.0 m")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Staged" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("queue=staged"))).toBe(true));
  });

  it("stages an inclusion, then shows the four-eyes refusal verbatim", async () => {
    await choose();
    const stageBtn = screen.getByRole("button", { name: "Stage review" }) as HTMLButtonElement;
    expect(stageBtn.disabled).toBe(true);
    fireEvent.change(screen.getAllByLabelText("Decision")[1], { target: { value: "INCLUDE" } });
    fireEvent.change(screen.getByLabelText("Decision memo"), { target: { value: "High exposure" } });
    fireEvent.click(stageBtn);
    expect(await screen.findByText("Needs a second person to ratify")).toBeTruthy();
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.body).toMatchObject({ actions: [{ programme_id: "climate", action: "INCLUDE", exit_reason_code: null }], rationale_memo: "High exposure" });
    fireEvent.click(screen.getByRole("button", { name: "Ratify" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Four-eyes rule: selection ratification needs an approver who is not an author");
  });

  it("needs a rationale to decline and ratifies a non-four-eyes review into history", async () => {
    await choose();
    fireEvent.change(screen.getAllByLabelText("Decision")[0], { target: { value: "DECLINE_MONITOR" } });
    const stageBtn = screen.getByRole("button", { name: "Stage review" }) as HTMLButtonElement;
    expect(stageBtn.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Rationale"), { target: { value: "Low exposure" } });
    fireEvent.click(stageBtn);
    const panel = await screen.findByLabelText("Open review");
    fireEvent.click(within(panel).getByRole("button", { name: "Ratify" }));
    expect(await screen.findByText("2026-11-29 · AI · DECLINE_MONITOR · dev")).toBeTruthy();
    expect(screen.queryByLabelText("Open review")).toBeNull();
  });

  it("offers an exit reason only for Terminate", () => {
    expect(allowedActions(true)).toEqual(["CONTINUE", "TERMINATE"]);
    expect(allowedActions(false)).toEqual(["INCLUDE", "DECLINE_MONITOR"]);
    expect(formatExposure(1_250_000)).toBe("EUR 1.3 m");
    expect(historyLine({ lifecycle_event_id: "x", programme_id: "climate", action: "TERMINATE", exit_reason_code: "objectives_met", actor_id: "ana", validator_id: "bo", review_id: null, effective_at: "2026-11-29T23:30:00+00:00" }, { climate: "Climate" }))
      .toBe("2026-11-29 · Climate · TERMINATE · ana · validated by bo");
  });

  it("records an assessment", async () => {
    await choose();
    fireEvent.change(screen.getByLabelText("Record assessment for Published responsible AI policy"), { target: { value: "Gap" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);
    await waitFor(() => expect(calls.find((c) => c.url.endsWith("/assessments"))?.body).toEqual({ expectation_id: "exp_ai_policy", status: "Gap" }));
  });
});

describe("reviewType", () => {
  it("names the review after its decisions", async () => {
    const { reviewType } = await import("../src/features/stewardiq/selectionApi");
    const a = (action: "INCLUDE" | "CONTINUE" | "TERMINATE") => ({ programme_id: "x", action });
    expect(reviewType([a("TERMINATE")])).toBe("termination_review");
    expect(reviewType([a("CONTINUE"), a("CONTINUE")])).toBe("periodic_continuation");
    expect(reviewType([a("CONTINUE"), a("INCLUDE")])).toBe("initial_inclusion");
  });
});
