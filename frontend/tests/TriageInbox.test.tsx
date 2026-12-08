// Triage Inbox page (spec stewardiq-triage-inbox-design, D7).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { TriageInbox } from "../src/features/stewardiq/triage/TriageInbox";
import { shortcut, triageApi, type TriageItem, type TriageQueue } from "../src/features/stewardiq/triage/triage";

const item = (id: string, category_label: string, title: string, proposed_by: string | null, status: "pending" | "ratified" = "pending"): TriageItem => ({
  id, category: "voice_l3_validation", category_label, status, title, issuer_name: "Triage Steel AG", engagement_id: "e", proposed_by,
  ratified_by: status === "ratified" ? "approver2" : null,
});
const ITEMS = [
  item("voice:a", "VOICE L3+ validation", "VOICE L3 validation: Asked for a dated plan", "approver1"),
  item("e6:b", "E6 advocacy outreach", "Advocacy outreach: Letter", "analyst1"),
  item("capture:c", "PM voice capture", "PM voice capture: Capex slips", null),
  item("commitment:d", "Broken commitment", "Broken commitment: Publish a target", "analyst1"),
];
const queue = (items: TriageItem[]): TriageQueue => {
  const pending = items.filter((i) => i.status === "pending").length;
  return { status: "all", count: items.length, pending_count: pending, ratified_count: items.length - pending, items };
};

function setup(items: TriageItem[], me = { user_id: "approver1", name: "approver1", role: "approver" as const }) {
  vi.spyOn(reviewer, "useMe").mockReturnValue(me);
  vi.spyOn(triageApi, "queue").mockResolvedValue(queue(items));
  const ratify = vi.spyOn(triageApi, "ratify").mockImplementation((id) =>
    Promise.resolve({ ...items.find((i) => i.id === id)!, status: "ratified", ratified_by: me.user_id }),
  );
  render(<QueryClientProvider client={createQueryClient()}><TriageInbox /></QueryClientProvider>);
  return ratify;
}
const rows = () => screen.getAllByRole("listitem");
const current = () => rows().findIndex((r) => r.getAttribute("aria-current") === "true");

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Triage Inbox", () => {
  it("shows tabs with counts and one row per pending item", async () => {
    setup([...ITEMS, item("voice:z", "VOICE L3+ validation", "VOICE L4 validation: Done", "analyst1", "ratified")]);
    expect(await screen.findByRole("tab", { name: "Needs ratification (4)" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Ratified (1)" })).toBeTruthy();
    expect(rows()).toHaveLength(4);
    expect(rows()[2].textContent).toContain("Proposed by unknown");
  });

  it("disables Ratify for the proposer and for non-approvers", async () => {
    setup(ITEMS);
    await screen.findByText("Asked for a dated plan");
    const buttons = screen.getAllByRole("button", { name: "Ratify" }) as HTMLButtonElement[];
    expect([buttons[0].disabled, buttons[0].title]).toEqual([true, "Four-eyes rule: you proposed this item"]);
    expect(buttons[1].disabled).toBe(false);
    cleanup();
    setup(ITEMS, { user_id: "analyst1", name: "analyst1", role: "analyst" as never });
    await screen.findByText("Letter");
    expect((screen.getAllByRole("button", { name: "Ratify" }) as HTMLButtonElement[]).map((b) => b.title)).toEqual(Array(4).fill("Requires role 'approver'"));
  });

  it("filters by category and says when a category is empty", async () => {
    setup(ITEMS);
    await screen.findByText("Letter");
    fireEvent.change(screen.getByLabelText("Category"), { target: { value: "Broken commitment" } });
    expect(rows().map((r) => r.textContent?.includes("Publish a target"))).toEqual([true]);
    fireEvent.click(screen.getByRole("tab", { name: "Ratified (0)" }));
    expect(screen.getByText("No items in this category.")).toBeTruthy();
  });

  it("ratifies on click: status line, counts, row moves to Ratified", async () => {
    const ratify = setup(ITEMS);
    fireEvent.click((await screen.findAllByRole("button", { name: "Ratify" }))[2]);
    expect(await screen.findByText("Ratified: PM voice capture: Capex slips")).toBeTruthy();
    expect(ratify).toHaveBeenCalledWith("capture:c");
    expect(screen.getByRole("tab", { name: "Needs ratification (3)" })).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Ratified (1)" }));
    expect(rows()[0].textContent).toContain("Ratified by approver1");
  });

  it("shows the server's detail when ratifying fails", async () => {
    setup(ITEMS);
    vi.spyOn(triageApi, "ratify").mockRejectedValue(new Error("409: Triage item e6:b is already ratified"));
    fireEvent.click((await screen.findAllByRole("button", { name: "Ratify" }))[1]);
    expect(await screen.findByText("Triage item e6:b is already ratified")).toBeTruthy();
    await waitFor(() => expect(triageApi.queue).toHaveBeenCalledTimes(2));
  });

  it("J/K move the selection, A ratifies it, modifiers and form controls are ignored", async () => {
    const ratify = setup(ITEMS);
    await screen.findByText("Letter");
    expect(current()).toBe(0);
    fireEvent.keyDown(window, { key: "j" });
    fireEvent.keyDown(window, { key: "J" });
    fireEvent.keyDown(window, { key: "k" });
    expect(current()).toBe(1);
    fireEvent.keyDown(window, { key: "a", ctrlKey: true });
    expect(ratify).not.toHaveBeenCalled();
    fireEvent.keyDown(screen.getByLabelText("Category"), { key: "j" });
    expect(current()).toBe(1);
    fireEvent.keyDown(window, { key: "A" });
    await waitFor(() => expect(ratify).toHaveBeenCalledWith("e6:b"));
    await screen.findByText("Ratified: Advocacy outreach: Letter");
    expect(current()).toBe(1);
    expect(rows()[1].textContent).toContain("Capex slips");
  });

  it("shows Inbox zero when nothing is pending", async () => {
    setup([item("voice:z", "VOICE L3+ validation", "VOICE L4 validation: Done", "analyst1", "ratified")]);
    expect(await screen.findByText("Inbox zero")).toBeTruthy();
    expect(screen.getByText("All four-eyes checkpoints are cleared.")).toBeTruthy();
  });

  it("shortcut ignores form controls", () => {
    expect([shortcut("j", "SELECT"), shortcut("J", "BODY"), shortcut("x", "BODY")]).toEqual([null, "next", null]);
  });
});

describe("Triage Inbox, tech-look F4", () => {
  it("drops the category from the title, keeps the full title as a tooltip, and fills Ratify only on the selected row", async () => {
    setup(ITEMS);
    const title = await screen.findByText("Letter");
    expect(title.getAttribute("title")).toBe("Advocacy outreach: Letter");
    const buttons = screen.getAllByRole("button", { name: "Ratify" });
    expect(buttons.map((b) => b.className)).toEqual(["", "secondary", "secondary", "secondary"]);
  });
});
