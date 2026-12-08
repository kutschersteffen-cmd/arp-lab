// The shared parts of the new layout (spec app-layout-linear, slice 1, items 1.8 and 1.9): the workspace icon,
// the workspace head and the decision panel.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { DecisionPanel } from "../src/components/DecisionPanel";
import { WorkspaceHead } from "../src/components/WorkspaceHead";
import { WorkspaceIcon } from "../src/components/WorkspaceIcon";
import { createQueryClient } from "../src/lib/queryClient";
import { itemTitle } from "../src/lib/itemTitle";
import { WORKSPACES } from "../src/lib/processes";
import type { ReviewItem } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const item = (o: Partial<ReviewItem> = {}): ReviewItem => ({ run_id: "R1", run_type: "extraction", kind: "value", item_key: "k1", state: "pending", escalated: false, high_risk: false, decision: null,
  payload: { name: "RWE AG", field_id: "scope1" }, ...o });
const context = (o: Record<string, unknown> = {}) => ({ item: item(), field_definition: null, value: { field_id: "scope1", field_name: "Scope 1", value: "61.0", citations: [] },
  evidence: [{ doc_id: "d1", doc_type: "annual", title: "Annual report 2025", source_filename: null, page: 12, quote: "Scope 1 emissions were 61 Mt." }],
  route_reasons: ["verifier_disagrees", "check:units"], etag: "E1", ...o });

let posted: { url: string; body: Record<string, unknown> }[] = [];
function stub(ctx: unknown = context(), decide: () => Response = () => json({ state: "final", snapshot_id: "s", second_reasons: [] })) {
  posted = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    if (url.endsWith("/decision")) {
      posted.push({ url, body: JSON.parse(String(init?.body)) });
      return decide();
    }
    if (url.endsWith("/context")) return json(ctx);
    return json({});
  }));
}
const panel = (i: ReviewItem, props: { onDecided?: () => void; onClose?: () => void } = {}) =>
  render(<QueryClientProvider client={createQueryClient()}><DecisionPanel item={i} {...props} /></QueryClientProvider>);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("WorkspaceIcon", () => {
  it("AC-27: the highlighted piece is amber when hot, else a faint copy of the outline", () => {
    const { container, rerender } = render(<WorkspaceIcon id="argus" hot />);
    const piece = () => container.querySelector("[data-hot]")!;
    expect(piece().getAttribute("fill")).toBe("var(--arp-amberDot)");
    expect(piece().getAttribute("opacity")).toBeNull();
    rerender(<WorkspaceIcon id="rdLab" hot={false} />);
    expect(piece().getAttribute("fill")).toBe("currentColor");
    expect(piece().getAttribute("opacity")).toBe("0.35");
    expect(container.querySelector("svg")!.getAttribute("aria-hidden")).toBe("true");
  });
  it("draws all five workspaces", () => {
    for (const w of WORKSPACES) expect(render(<WorkspaceIcon id={w.id} hot />).container.querySelectorAll("path")).toHaveLength(2);
  });
});

describe("WorkspaceHead", () => {
  it("shows the breadcrumb, pill, drawing, name, purpose and buttons", () => {
    const w = WORKSPACES.find((x) => x.id === "transitionIntel")!;
    const { container } = render(<WorkspaceHead id="transitionIntel" pill="4 items need you"><button type="button">Run</button></WorkspaceHead>);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(w.name);
    expect(container.querySelector(".wk-head-crumb")!.textContent).toBe("Transition Intel / Overview");
    expect(screen.getByText(w.purpose)).toBeTruthy();
    expect(container.querySelector(".wk-head-pill")!.textContent).toBe("4 items need you");
    expect(container.querySelector(".wk-head-drawing svg")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Run" })).toBeTruthy();
  });
  it("leaves out the pill and the button row when there are none", () => {
    const { container } = render(<WorkspaceHead id="argus" />);
    expect(container.querySelector(".wk-head-pill")).toBeNull();
    expect(container.querySelector(".wk-head-actions")).toBeNull();
  });
});

describe("DecisionPanel", () => {
  it("titles an item by its company and field, else by its kind", () => {
    expect(itemTitle(item())).toBe("RWE AG · scope1");
    expect(itemTitle(item({ payload: { name: "RWE AG" } }))).toBe("value");
    // a theme match has no field id: its title is the company and the activity it was screened against
    const match = item({ run_type: "theme", kind: "other", payload: { name: "Sunfire GmbH", activity_id: "act_electrolyser_making", activity_name: "Electrolyser manufacturing" } });
    expect(itemTitle(match)).toBe("Sunfire GmbH · Electrolyser manufacturing");
    expect(itemTitle(item({ kind: "other", payload: { name: "Sunfire GmbH", activity_id: "act_x" } }))).toBe("other");
  });

  it("AC-33: shows the value, why it is flagged and the quoted passage", async () => {
    stub();
    panel(item());
    const region = screen.getByRole("region", { name: "Decision" });
    expect(await within(region).findByText("61.0")).toBeTruthy();
    expect(within(region).getByText("The verifier disagrees with the extracted value.")).toBeTruthy();
    expect(region.querySelector("blockquote")!.textContent).toBe("Scope 1 emissions were 61 Mt.Annual report 2025 · p. 12");
    expect(within(region).getByRole("link", { name: "Open →" }).getAttribute("href")).toBe("#/argus/review/R1/k1");
  });

  it("falls back to the payload's value, then to a dash", async () => {
    stub(context({ value: null, evidence: [], route_reasons: [] }));
    const { unmount } = panel(item({ payload: { name: "A", field_id: "f", field: { value: 7 } } }));
    expect(await screen.findByText("7")).toBeTruthy();
    unmount();
    const { unmount: unmountMatch } = panel(item({ run_type: "theme", kind: "other", payload: { name: "Sunfire GmbH", activity_name: "Electrolyser manufacturing", verdict: "include" } }));
    expect(await screen.findByText("include")).toBeTruthy(); // a theme match shows its verdict
    unmountMatch();
    panel(item({ payload: {} }));
    expect(await screen.findByText("—")).toBeTruthy();
  });

  it("AC-34 and AC-35: Approve sends one decision, announces it and keeps a note for 8 s", async () => {
    stub();
    const onDecided = vi.fn();
    const decided = vi.fn();
    window.addEventListener("arp:decided", decided);
    panel(item(), { onDecided });
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() => expect(onDecided).toHaveBeenCalled());
    expect(posted).toHaveLength(1);
    expect(posted[0].url).toContain("/api/review/runs/R1/items/k1/decision");
    expect(posted[0].body).toMatchObject({ decision: "approve", reason_code: "confirmed", context_etag: "E1" });
    const note = screen.getByText(/Approved: RWE AG · scope1/);
    expect(note.closest("[aria-live]")!.getAttribute("aria-live")).toBe("polite");
    expect(within(note.closest("p")!).getByRole("link", { name: "Open in Review" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(decided).toHaveBeenCalled();
    window.removeEventListener("arp:decided", decided);
  });

  it("the note goes after 8 seconds", async () => {
    stub();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      panel(item());
      fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
      await screen.findByText(/Approved:/);
      await act(() => vi.advanceTimersByTimeAsync(8100));
      expect(screen.queryByText(/Approved:/)).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("AC-36: Send back rejects with reason other", async () => {
    stub();
    panel(item());
    fireEvent.click(await screen.findByRole("button", { name: "Send back" }));
    await screen.findByText(/Sent back: /);
    expect(posted[0].body).toMatchObject({ decision: "reject", reason_code: "other", context_etag: "E1" });
  });

  it("shows why a decision failed and keeps the buttons", async () => {
    stub(context(), () => json({ detail: "stale" }, 409));
    panel(item());
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    expect((await screen.findByRole("alert")).textContent).toBeTruthy();
    expect(screen.getByRole("button", { name: "Approve" })).toBeTruthy();
  });

  it("items that need more than approve or reject only link to Review", async () => {
    stub();
    panel(item({ kind: "conflict", run_type: "theme" }));
    await screen.findByText("61.0");
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.getByRole("link", { name: "Open →" }).getAttribute("href")).toBe("#/review");
  });

  it("Escape closes it; a failed load says so", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ detail: "gone" }, 404)));
    const onClose = vi.fn();
    panel(item(), { onClose });
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
    expect((await screen.findByRole("alert")).textContent).toBe("Could not load this item.");
  });
});
