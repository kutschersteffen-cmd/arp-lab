// R&D Lab Overview radar card (spec theme-radar-screen, slice 3, AC-81 to AC-85, changed 2026-12-07): the momentum map and its top-10 list.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/lib/queryClient";
import { api } from "../src/api/client";
import { typedApi } from "../src/api/typedClient";
import { RdLabOverview } from "../src/components/RdLabOverview";
import type { RadarResponse, RadarTheme } from "../src/types";

const hist = (n: number) => [{ period: "2026-W45", mention_count: n, share: 0.1, burst: 5 }];
const theme = (id: string, flag: RadarTheme["flag"], over: Partial<RadarTheme> = {}): RadarTheme => ({
  radar_id: id, label: `Theme ${id}`, flag, burst: 5, share: 0.1, baseline_share: 0.05, first_period: "2026-W45", last_period: "2026-W45", status: "none",
  candidate: null, source_mix: { news: 4 }, company_count: 3, labels: [], history: hist(20 + id.length), ...over,
});
const radar = (themes: RadarTheme[]): RadarResponse => ({ periods: ["2026-W44", "2026-W45"], companies: [], themes });
const many = (n: number) => Array.from({ length: n }, (_, i) => theme(`m${i}`, i === 0 ? "accelerating" : "rising", { label: `Name ${i}`, burst: 20 - i, history: hist(5 + i) }));

function setup(response: RadarResponse | Error, props: { link?: boolean } = {}) {
  vi.spyOn(api, "getEmergingThemesRadar").mockImplementation(() => (response instanceof Error ? Promise.reject(response) : Promise.resolve(response)));
  return render(<QueryClientProvider client={createQueryClient()}><RdLabOverview {...props} /></QueryClientProvider>);
}
const dots = () => document.querySelectorAll("svg[aria-label='Theme Radar chart'] circle[data-radar-id]");

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.location.hash = "";
});

describe("R&D Lab Overview radar card", () => {
  it("numbers the ten strongest themes on the map and lists them beside it", async () => {  // AC-81, AC-82
    setup(radar(many(12)));
    expect(await screen.findByRole("heading", { name: "What is gaining momentum" })).toBeTruthy();
    const list = within(await screen.findByRole("list", { name: "Top 10 themes" }));
    const rows = list.getAllByRole("listitem");
    expect(rows).toHaveLength(10);
    expect(rows[0].textContent).toBe("1Name 05 · 20.0");
    expect(rows[9].textContent).toContain("Name 9");
    expect(screen.queryByText("Name 10")).toBeNull();
    expect(dots()).toHaveLength(12);
    expect(Array.from(document.querySelectorAll("text.rdlab-num")).map((n) => n.textContent)).toEqual(["10", "9", "8", "7", "6", "5", "4", "3", "2", "1"]);
    expect(screen.getByText("+ 2 more themes, the grey dots")).toBeTruthy();
    expect(screen.getByText("12 themes in the latest scan (2026-W45). The 10 strongest are numbered.")).toBeTruthy();
    expect(screen.getByText("Breaking out")).toBeTruthy();
    expect(screen.queryByText("Who is putting money behind the rising themes")).toBeNull();
  });

  it("shows the Open Theme Radar link unless the page has its own button", async () => {  // AC-82
    setup(radar(many(3)));
    expect((await screen.findByRole("link", { name: "Open Theme Radar" })).getAttribute("href")).toBe("#/emergingThemes");
    cleanup();
    setup(radar(many(3)), { link: false });
    await screen.findByRole("heading", { name: "What is gaining momentum" });
    expect(screen.queryByRole("link", { name: "Open Theme Radar" })).toBeNull();
    expect(screen.queryByText(/more themes/)).toBeNull();
  });

  it("opens a theme from its dot and from its list row", async () => {  // AC-83
    setup(radar(many(3)));
    await screen.findByRole("heading", { name: "What is gaining momentum" });
    await waitFor(() => expect(document.querySelector("circle[data-radar-id=m1]")).not.toBeNull());
    fireEvent.click(document.querySelector("circle[data-radar-id=m1]")!);
    expect(window.location.hash).toBe("#/emergingThemes/m1");
    expect(screen.getByRole("link", { name: /Name 2/ }).getAttribute("href")).toBe("#/emergingThemes/m2");
  });

  it("lights a theme in the map and in the list while the pointer is on either", async () => {
    setup(radar(many(3)));
    const row = (await screen.findByRole("link", { name: /Name 1/ })).closest("li")!;
    const group = document.querySelector("circle[data-radar-id=m1]")!.closest("g")!;
    fireEvent.mouseEnter(row);
    expect(row.hasAttribute("data-on")).toBe(true);
    expect(group.hasAttribute("data-on")).toBe(true);
    expect(document.querySelector("[data-hl]")).not.toBeNull();
    fireEvent.mouseLeave(row);
    expect(group.hasAttribute("data-on")).toBe(false);
    fireEvent.mouseEnter(group);
    expect(row.hasAttribute("data-on")).toBe(true);
  });

  it("says once when the radar cannot load, and when there is no scan", async () => {  // AC-84, AC-85
    setup(new Error("500: boom"));
    expect((await screen.findByRole("alert")).textContent).toBe("The radar could not be loaded: boom");
    cleanup();
    setup({ periods: [], themes: [], companies: [] });
    expect(await screen.findByText("No scans yet.")).toBeTruthy();
  });

  it("shows only the radar card, without a statistics row or a company table", async () => {
    const get = vi.spyOn(typedApi, "GET");
    setup(radar(many(2)));
    await screen.findByRole("heading", { name: "What is gaining momentum" });
    expect(screen.queryByRole("group", { name: "R&D Lab at a glance" })).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
    expect(get).not.toHaveBeenCalled();
  });
});
