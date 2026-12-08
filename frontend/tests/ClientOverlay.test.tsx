// StewardIQ slice 9 (spec stewardiq-client-overlay-design): the Client overlay page against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { ClientOverlay } from "../src/features/stewardiq/ClientOverlay";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);
const methodOf = (i: RequestInfo | URL, init?: RequestInit) => (i instanceof Request ? i.method : init?.method) ?? "GET";
const bodyOf = async (i: RequestInfo | URL, init?: RequestInit) => JSON.parse(i instanceof Request ? await i.clone().text() : String(init?.body));

const HOUSE = { mandate_id: "house", label: "House", kind: "house", portfolio_ids: ["p1", "p2"], aum_eur: 1550, company_count: 4 };
const NORDIC = { mandate_id: "nordic", label: "Nordic Sovereign", kind: "client", portfolio_ids: ["p1"], aum_eur: 1000, company_count: 2 };
const holding = (company_id: string, name: string, exposure_eur: number, open_issues: number, live = 0) => ({
  company_id, name, exposure_eur, weight_pct: exposure_eur / 10, engaged: open_issues > 0, open_issues, live_exceptions: live,
});

let role = "analyst";
let mandates: unknown[];
let exceptions: Record<string, unknown>[];

const overlayOf = (id: string) => {
  const m = id === "house" ? HOUSE : NORDIC;
  const live = exceptions.filter((e) => ["open", "active"].includes(String(e.status))).length;
  return {
    ...m, engaged_count: 1, live_exception_count: live, house_view_pct: live ? 50 : 100,
    holdings: [holding("c_a", "Alpha AG", 600, 1), holding("c_b", "Beta plc", 400, 0, live)],
    exceptions: id === "house" ? [] : exceptions,
  };
};

beforeEach(() => {
  role = "analyst";
  mandates = [HOUSE, NORDIC];
  exceptions = [];
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input);
    const method = methodOf(input, init);
    if (u.includes("/api/me")) return json({ user_id: `${role}1`, name: `${role}1`, role });
    if (u.endsWith("/api/stewardship/mandates")) return json({ mandates });
    if (u.endsWith("/exceptions") && method === "POST") {
      const b = await bodyOf(input, init);
      if (b.company_id === "c_a") return json({ detail: "Company c_a is not held by mandate nordic" }, 422);
      const e = { exception_id: "cexc_1", client_id: "nordic", company_id: b.company_id, exception_type: b.exception_type, theme: null,
        note: b.note, status: "open", decision: "pending", created_by: `${role}1`, decided_by: null, decided_at: null, created_at: "2026-11-29T12:00:00Z" };
      exceptions = [e];
      return json(e, 201);
    }
    if (u.endsWith("/decision")) {
      const b = await bodyOf(input, init);
      exceptions = exceptions.map((e) => ({ ...e, decision: b.decision, status: b.decision === "adopt" ? "active" : "dismissed", decided_by: `${role}1` }));
      return json(exceptions[0]);
    }
    const m = u.match(/\/mandates\/([^/]+)\/overlay$/);
    if (m) return json(overlayOf(m[1]));
    return json({}, 404);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

function renderAt(mandateId?: string) {
  setToken(`t_${role}_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <ClientOverlay mandateId={mandateId} />
    </QueryClientProvider>,
  );
}

describe("Client overlay", () => {
  it("shows the house with the pick-a-mandate line and switches by address", async () => {
    renderAt();
    const select = (await screen.findByLabelText("Mandate")) as HTMLSelectElement;
    await screen.findByText("€1,550");
    expect(select.value).toBe("house");
    expect(screen.getByRole("option", { name: "Nordic Sovereign · €1,000" })).toBeTruthy();
    expect(screen.getByText("Pick a client mandate to see where it departs from the house view.")).toBeTruthy();
    expect(screen.queryByText("Record exception")).toBeNull();
    fireEvent.change(select, { target: { value: "nordic" } });
    expect(window.location.hash).toBe("#/stewardship/mandates/nordic");
  });

  it("says how to add a mandate when there is none", async () => {
    mandates = [{ ...HOUSE, portfolio_ids: [], aum_eur: 0, company_count: 0 }];
    renderAt();
    await screen.findByText("No client mandates yet. Tag a portfolio with client:<id> to add one.");
  });

  it("shows a client's figures and holdings", async () => {
    renderAt("nordic");
    await screen.findByText("Follows house view");
    expect(screen.getByText("100.0%")).toBeTruthy();
    expect(screen.getByText("1 open issue")).toBeTruthy();
    expect(screen.getByText("Not engaged")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Alpha AG" }).getAttribute("href")).toBe("#/companies/c_a");
  });

  it("records an exception as an analyst and shows the server's refusal", async () => {
    renderAt("nordic");
    await screen.findByText("Record exception");
    fireEvent.change(screen.getByLabelText(/Note/), { target: { value: "Client excludes coal" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Company c_a is not held by mandate nordic");
    fireEvent.change(screen.getByLabelText(/Company/), { target: { value: "c_b" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText("recorded by analyst1");
    expect(screen.getByText("50.0%")).toBeTruthy();
    expect(screen.getByText("exclusion list", { selector: "td" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Adopt" })).toBeNull();
  });

  it("lets an approver adopt a pending exception", async () => {
    role = "approver";
    exceptions = [{ exception_id: "cexc_1", client_id: "nordic", company_id: "c_b", exception_type: "exclusion_list", theme: null,
      note: "n", status: "open", decision: "pending", created_by: "analyst1", decided_by: null, decided_at: null, created_at: null }];
    renderAt("nordic");
    fireEvent.click(await screen.findByRole("button", { name: "Adopt" }));
    await screen.findByText("decided by approver1");
    await waitFor(() => expect(screen.queryByRole("button", { name: "Adopt" })).toBeNull());
  });

  it("hides the form from a viewer", async () => {
    role = "viewer";
    renderAt("nordic");
    await screen.findByText("Follows house view");
    await waitFor(() => expect(screen.queryByText("Record exception")).toBeNull());
  });
});
