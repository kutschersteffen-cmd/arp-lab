// Argus run review page (Argus target state, slice 9): tiles, summary, the list to look at, bulk approve of the clean values.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { ArgusResults } from "../src/pages/ArgusResults";
import { ArgusRunReview } from "../src/pages/ArgusRunReview";
import type { ArgusFlow, RunReview } from "../src/types";

const DONE: RunReview = {
  run_id: "run1", status: "done", values: 30, clean: 21, look_at: 6, not_reported: 3, settled: 0, summary: "Most values are clean.",
  template: "t", started_at: null, error: null,
  look_at_items: [
    { company: "Heidelberg", field: "Total capex", value: 1.31, why: "Awaiting review", item_key: "k1:capex:2025" },
    { company: "E.ON SE", field: "Green capex", value: null, why: "Awaiting review", item_key: "k2:green:2025" },
  ],
  clean_items: Array.from({ length: 21 }, (_, i) => ({ item_key: `c${i}`, context_etag: `e${i}` })),
} as RunReview;

function setup(review: Partial<RunReview> = {}, role: "viewer" | "analyst" = "analyst") {
  window.location.hash = "";
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role });
  vi.spyOn(api, "getArgusFlow").mockResolvedValue({ flow_id: "f1", run_id: "run1", schema_choice: null } as unknown as ArgusFlow);
  vi.spyOn(api, "getRunReview").mockResolvedValue({ ...DONE, ...review });
  render(<ArgusRunReview flowId="f1" />);
}
beforeEach(() => {
  HTMLDialogElement.prototype.showModal ||= function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close ||= function () { this.removeAttribute("open"); this.dispatchEvent(new Event("close")); };
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Argus run review", () => {
  it("shows the three tiles, the summary and the table of what to look at with a link per row", async () => {
    setup();
    await screen.findByText("Most values are clean.");
    const tiles = within(screen.getByRole("group", { name: "Run review" }));
    expect(tiles.getByText("CLEAN").nextSibling?.textContent).toBe("21");
    expect(tiles.getByText("LOOK AT").nextSibling?.textContent).toBe("6");
    expect(tiles.getByText("NOT REPORTED").nextSibling?.textContent).toBe("3");
    const table = within(screen.getByRole("table"));
    expect(table.getAllByRole("columnheader").map((h) => h.textContent).slice(0, 4)).toEqual(["COMPANY", "FIELD", "VALUE", "WHY"]);
    expect(screen.getByRole("region", { name: "6 to look at" })).toBeTruthy();
    const links = table.getAllByRole("link", { name: "Review →" });
    expect(links.map((a) => a.getAttribute("href"))).toEqual(["#/argus/f1/5/k1%3Acapex%3A2025", "#/argus/f1/5/k2%3Agreen%3A2025"]);
    expect(table.getByText("—")).toBeTruthy(); // a value of null
    expect(screen.getByRole("link", { name: "Back to Review" }).getAttribute("href")).toBe("#/argus/f1/5");
  });

  it("approves exactly the clean items after the dialog is confirmed, in chunks of 200", async () => {
    setup();
    const bulk = vi.spyOn(api, "bulkAcceptItems").mockResolvedValue({ accepted: 21, second_review: [] });
    const start = vi.spyOn(api, "startRunReview").mockResolvedValue({ ...DONE, status: "running" });
    fireEvent.click(await screen.findByRole("button", { name: "Approve the 21 clean values" }));
    const dialog = await screen.findByRole("dialog", { name: "Approve 21 values without opening them?", hidden: true });
    expect(bulk).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve 21 values", hidden: true }));
    await waitFor(() => expect(bulk).toHaveBeenCalledTimes(1));
    expect(bulk).toHaveBeenCalledWith("run1", DONE.clean_items);
    await waitFor(() => expect(start).toHaveBeenCalledWith("run1"));
    expect(await screen.findByText("Approved 21 values.")).toBeTruthy();
  });

  it("sends 450 clean items as three calls", async () => {
    const items = Array.from({ length: 450 }, (_, i) => ({ item_key: `c${i}`, context_etag: "e" }));
    setup({ clean: 450, clean_items: items });
    const bulk = vi.spyOn(api, "bulkAcceptItems").mockResolvedValue({ accepted: 150, second_review: [] });
    vi.spyOn(api, "startRunReview").mockResolvedValue({ ...DONE, status: "running" });
    fireEvent.click(await screen.findByRole("button", { name: "Approve the 450 clean values" }));
    fireEvent.click(await screen.findByRole("button", { name: "Approve 450 values", hidden: true }));
    await waitFor(() => expect(bulk).toHaveBeenCalledTimes(3));
    expect(bulk.mock.calls.map((c) => c[1].length)).toEqual([200, 200, 50]);
  });

  it("reports what was approved when a later chunk fails, and sorts again", async () => {
    const items = Array.from({ length: 250 }, (_, i) => ({ item_key: `c${i}`, context_etag: "e" }));
    setup({ clean: 250, clean_items: items });
    const bulk = vi.spyOn(api, "bulkAcceptItems").mockResolvedValueOnce({ accepted: 200, second_review: [] }).mockRejectedValueOnce(new Error("409: changed since you loaded it"));
    const start = vi.spyOn(api, "startRunReview").mockResolvedValue({ ...DONE, status: "running" });
    fireEvent.click(await screen.findByRole("button", { name: "Approve the 250 clean values" }));
    fireEvent.click(await screen.findByRole("button", { name: "Approve 250 values", hidden: true }));
    expect(await screen.findByText("Approved 200 values.")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("changed since you loaded it");
    expect(bulk).toHaveBeenCalledTimes(2);
    expect(start).toHaveBeenCalledWith("run1");
  });

  it("offers a viewer no approve button and no way to start the review", async () => {
    setup({}, "viewer");
    await screen.findByText("Most values are clean.");
    expect(screen.queryByRole("button", { name: /Approve the/ })).toBeNull();
    cleanup();
    setup({ status: "none" }, "viewer");
    expect(await screen.findByText("Starting the review needs the analyst role.")).toBeTruthy();
  });

  it("starts a review that never ran and polls while it runs", async () => {
    setup({ status: "none" });
    const start = vi.spyOn(api, "startRunReview").mockResolvedValue({ ...DONE, status: "running" });
    fireEvent.click(await screen.findByRole("button", { name: "Sort the values" }));
    await waitFor(() => expect(start).toHaveBeenCalledWith("run1"));
    expect(await screen.findByText("Sorting the values…")).toBeTruthy();
  });

  it("shows why a review failed and offers it again", async () => {
    setup({ status: "failed", error: "boom" });
    expect(await screen.findByText("The review did not finish: boom")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Run the review again" })).toBeTruthy();
  });
});

describe("Argus step 5 header", () => {
  it("links to the run review", async () => {
    Element.prototype.scrollIntoView = vi.fn();
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "analyst" });
    vi.spyOn(api, "getExtractionResults").mockResolvedValue({ total: 0, results: [] } as never);
    vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [] } as never);
    vi.spyOn(api, "getExtractionReviewDecisions").mockResolvedValue({ decisions: {} } as never);
    render(<ArgusResults flow={{ flow_id: "f9", run_id: "run1", companies: [], repeat: {}, repeat_rows: [], schema_choice: null } as unknown as ArgusFlow} />);
    expect((await screen.findByRole("link", { name: "Open the run review" })).getAttribute("href")).toBe("#/argus/f9/review");
  });
});
