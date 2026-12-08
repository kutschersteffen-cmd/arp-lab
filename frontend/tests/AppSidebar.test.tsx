// The sidebar (spec app-layout-linear, slice 1): AC-8 to AC-10, AC-13 to AC-19, AC-23 to AC-25, AC-27.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { AppSidebar } from "../src/components/AppSidebar";
import { createQueryClient } from "../src/lib/queryClient";
import { sidebarGroups } from "../src/lib/sidebar";
import { WORKSPACES } from "../src/lib/processes";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const run = (o: Record<string, unknown>) => ({ run_id: "R", run_type: "extraction", status: "running", created_at: "2026-12-06T10:00:00Z", updated_at: "2026-12-06T10:05:00Z", params: { schema_name: "S" },
  company_count: 4, completed_count: 1, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0, ...o });
const item = (run_type: string) => ({ run_id: "R", run_type, kind: "value", item_key: "k", state: "pending", escalated: false, high_risk: false, decision: null, payload: {} });

function stub(data: { runs?: unknown[]; items?: unknown[] } = {}) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const path = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x").pathname;
    if (path === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
    if (path === "/api/runs") return json({ runs: data.runs ?? [] });
    if (path === "/api/review/items") return json({ items: data.items ?? [] });
    return json({});
  }));
}
function mount(hash: string, needsYou: number | null = null, onSearch = () => {}) {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <AppSidebar hash={hash} needsYou={needsYou} onSearch={onSearch} />
    </QueryClientProvider>,
  );
}
const nav = () => screen.getByRole("navigation", { name: "Main", hidden: true });
const hrefs = () => within(nav()).getAllByRole("link", { hidden: true }).map((a) => a.getAttribute("href"));

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("sidebar links", () => {
  it("AC-8 and AC-9: lockup, Home, Needs you, the Argus screens, then the other workspaces", () => {
    stub();
    mount("#/home");
    expect(nav().querySelector('a svg[aria-label="ARP"]')).toBeTruthy();
    expect(hrefs()).toEqual(["#/home", "#/home", "#/review", "#/argus", "#/argus/new", "#/argus/monitor", "#/argus/review", "#/argus/inspector", "#/argus/desk", "#/argus/ledger", "#/argus/ratings",
      "#/rdLab", "#/stewardiq", "#/transitionIntel", "#/dataHub"]);
    expect(within(nav()).getAllByRole("link", { hidden: true }).map((a) => a.textContent).slice(3, 4)).toEqual(["Overview"]);
  });

  it("AC-10: another workspace shows its own groups, then Argus and the rest", () => {
    stub();
    mount("#/rdLab");
    const own = sidebarGroups(WORKSPACES.find((w) => w.id === "rdLab")!).flatMap((g) => g.links.map(([h]) => h));
    expect(hrefs().slice(3)).toEqual([...own, "#/argus", "#/stewardiq", "#/transitionIntel", "#/dataHub"]);
  });

  it("every screen link of every workspace has its own icon, not the generic list", () => {
    stub();
    for (const hash of ["#/argus", "#/rdLab", "#/stewardiq", "#/transitionIntel", "#/dataHub"]) {
      const { unmount } = mount(hash);
      const screens = [...nav().querySelectorAll(".app-group")].slice(0, -1).flatMap((g) => [...g.querySelectorAll<HTMLElement>(".app-row > a")]).filter((a) => a.getAttribute("href") !== hash);
      const paths = screens.map((a) => a.querySelector("path")?.getAttribute("d"));
      expect(paths.filter((d) => d === "M3 4h10M3 8h10M3 12h6"), hash).toEqual([]);
      expect(new Set(paths).size, hash).toBe(paths.length);
      unmount();
    }
  });

  it("AC-13 and AC-14: exactly one current link", () => {
    stub();
    for (const [hash, name] of [["#/argus/new", "New extraction"], ["#/argus/desk", "Research Desk"], ["#/argus/F/2", "New extraction"], ["#/home", "Home"]]) {
      const { unmount } = mount(hash);
      const current = within(nav()).getAllByRole("link", { hidden: true }).filter((a) => a.getAttribute("aria-current") === "page");
      expect(current.map((a) => a.textContent), hash).toEqual([name]);
      unmount();
    }
    mount("#/theme");
    expect(nav().querySelector('a[aria-current="page"]')?.getAttribute("href")).toBe("#/theme");
  });

  it("AC-88: nothing links to the retired Argus screens", () => {
    stub();
    mount("#/home");
    expect(hrefs()).not.toContain("#/argus/settings");
    expect(hrefs()).not.toContain("#/argusWalkthrough");
  });
});

describe("counts", () => {
  it("AC-15 and AC-16: the Needs you count shows from 1 up", () => {
    stub();
    mount("#/home", 267);
    expect(screen.getByRole("link", { name: /Needs you/, hidden: true }).textContent).toBe("Needs you267");
    cleanup();
    mount("#/home", 0);
    expect(screen.getByRole("link", { name: /Needs you/, hidden: true }).textContent).toBe("Needs you");
  });

  it("AC-17 and AC-18: Monitor counts running extraction runs; the footer shows the newest one", async () => {
    stub({ runs: [run({}), run({ run_id: "Q", created_at: "2026-12-06T09:00:00Z", params: { schema_name: "Old" }, completed_count: 0 })] });
    mount("#/home");
    await waitFor(() => expect(screen.getByRole("link", { name: /^Monitor/, hidden: true }).textContent).toBe("Monitor2"));
    const foot = nav().querySelector<HTMLAnchorElement>(".app-run")!;
    expect(foot.textContent).toBe("2 runs · S25 %");
    expect(foot.getAttribute("href")).toBe("#/argus/monitor/R");
    expect(foot.querySelector<HTMLElement>(".app-run-bar i")!.style.width).toBe("25%");
  });

  it("AC-18: a run that is not an extraction links to its history entry", async () => {
    stub({ runs: [run({ run_type: "theme", company_count: 0, run_id: "abcdefgh12" })] });
    mount("#/home");
    await waitFor(() => expect(nav().querySelector(".app-run")?.getAttribute("href")).toBe("#/history/abcdefgh12"));
    expect(nav().querySelector(".app-run")?.textContent).toBe("1 run · abcdefgh");
  });

  it("AC-19: no footer while nothing runs", async () => {
    stub({ runs: [run({ status: "completed" }), run({ run_id: "F", status: "failed" })] });
    mount("#/home");
    await waitFor(() => expect(globalThis.fetch).toHaveBeenCalled());
    expect(nav().querySelector(".app-run")).toBeNull();
  });

  it("counts open review items on Review and on each workspace; the icon lights while items are open (AC-27)", async () => {
    stub({ items: [item("extraction"), item("extraction"), item("theme")] });
    mount("#/argus");
    await waitFor(() => expect(screen.getByRole("link", { name: /^Review/, hidden: true }).textContent).toBe("Review2"));
    expect(screen.getByRole("link", { name: /^R&D Lab/, hidden: true }).textContent).toBe("R&D Lab1");
    const hot = (name: RegExp) => screen.getByRole("link", { name, hidden: true }).querySelector("[data-hot]")!;
    expect(hot(/^R&D Lab/).getAttribute("fill")).toBe("var(--arp-amberDot)");
    expect(hot(/^StewardIQ/).getAttribute("opacity")).toBe("0.35");
    cleanup();
    mount("#/rdLab");
    expect(screen.getByRole("link", { name: /^Argus/, hidden: true })).toBeTruthy();
  });
});

describe("controls", () => {
  it("AC-20: the search button opens the palette handler", () => {
    stub();
    const onSearch = vi.fn();
    mount("#/home", null, onSearch);
    fireEvent.click(screen.getByRole("button", { name: "Search or ask (Ctrl K)", hidden: true }));
    expect(onSearch).toHaveBeenCalled();
  });

  it("AC-21: the theme button switches and stores the theme", () => {
    stub();
    mount("#/home");
    fireEvent.click(screen.getByRole("button", { name: "Switch to light theme", hidden: true }));
    expect(document.documentElement.dataset.theme).toBe("light");
    fireEvent.click(screen.getByRole("button", { name: "Switch to dark theme", hidden: true }));
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("AC-23: every link has a tooltip holding its name for the compact sidebar", () => {
    stub();
    mount("#/home");
    const tips = within(nav()).getAllByRole("tooltip", { hidden: true }).map((t) => t.textContent);
    expect(tips).toContain("Monitor");
    expect(tips).toHaveLength(hrefs().length - 1);
  });

  it("AC-24 and AC-25: the phone drawer opens as a dialog, takes focus, and Escape or a link closes it", async () => {
    stub();
    mount("#/home");
    const phone = document.querySelector("header.app-phonebar")!;
    expect(phone.textContent).toBe("Argus / Home");
    const button = screen.getByRole("button", { name: "Open navigation" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(button);
    const dialog = screen.getByRole("dialog");
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(dialog.contains(document.activeElement)).toBe(true);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(button);
    fireEvent.click(button);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("link", { name: "Data Hub" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(button);
    fireEvent.click(button);
    act(() => void window.dispatchEvent(new HashChangeEvent("hashchange")));
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(button);
    fireEvent.click(document.querySelector(".app-scrim")!);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
