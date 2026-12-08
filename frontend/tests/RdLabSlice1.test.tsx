// R&D Lab target state, slice 1 (spec rd-lab-target-state): AC-3, AC-7, AC-14, AC-66, AC-75.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { RdLabHead } from "../src/components/RdLabHead";
import { HUBS } from "../src/lib/nav";
import { createQueryClient } from "../src/lib/queryClient";
import { WORKSPACES, rowLinks } from "../src/lib/processes";
import { EmergingThemesDetector } from "../src/pages/EmergingThemesDetector";
import { TaxonomyLibrary } from "../src/pages/TaxonomyLibrary";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("R&D Lab row and hubs", () => {
  it("AC-3: the row, More and labels of the rdLab workspace", () => {
    const w = WORKSPACES.find((x) => x.id === "rdLab")!;
    expect(w.row).toEqual(["#/emergingThemes", "#/theme", "#/argus/desk", "#/taxonomy"]);
    expect(w.more).toEqual(["#/themes", "#/designStrategy", "#/valueChain"]);
    expect(w.screens.find(([h]) => h === "#/emergingThemes")![1]).toBe("Theme Radar");
    expect(rowLinks(w)[0]).toEqual(["#/rdLab", "Overview"]);
    expect(w.name).toBe("R&D Lab");
    expect(w.short).toBeUndefined();
  });

  it("AC-7: no Themes hub; the Runs hub is unchanged", () => {
    expect(HUBS.some((h) => h.label === "Themes")).toBe(false);
    expect(HUBS.find((h) => h.label === "Runs")!.tabs.map(([, l]) => l)).toEqual(["Run history", "Agent", "Standing agents"]);
  });
});

describe("shared R&D Lab head", () => {
  it("AC-66: title, purpose, actions, and the drawing before the h1", () => {
    const { container } = render(<RdLabHead title="X" purpose="Y" actions={<button>Z</button>} />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("X");
    expect(screen.getByText("Y")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Z" })).toBeTruthy();
    const drawings = container.querySelectorAll('[data-workspace-drawing="rdLab"]');
    expect(drawings).toHaveLength(1);
    expect(drawings[0].compareDocumentPosition(container.querySelector("h1")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("Taxonomies Ask ARP panel", () => {
  it("AC-14: canAsk false disables the input and says why", async () => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    render(<TaxonomyLibrary canAsk={false} />);
    expect((screen.getByLabelText("Ask about Taxonomies") as HTMLInputElement).disabled).toBe(true);
    expect(screen.getByText("Your role can read answers but not ask questions.")).toBeTruthy();
  });

  it("with canAsk, the panel offers the two suggestions in order", async () => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    render(<TaxonomyLibrary canAsk />);
    const aside = screen.getByRole("complementary", { name: "Ask ARP" });
    expect(Array.from(aside.querySelectorAll("li button")).map((b) => b.textContent)).toEqual([
      "Which taxonomies still need ratifying?",
      "Which theme uses which taxonomy?",
    ]);
  });
});

describe("Theme Radar head", () => {
  it("AC-75: the radar page has the drawing before its h1", async () => {
    vi.spyOn(api, "getEmergingThemesSchedule").mockResolvedValue({ enabled: false, interval_hours: 168, universe_path: null });
    vi.spyOn(api, "getEmergingThemesRadar").mockResolvedValue({ periods: [], companies: [], themes: [] } as never);
    vi.spyOn(api, "getEmergingThemesCandidates").mockResolvedValue({ total: 0, candidates: [] } as never);
    vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [] } as never);
    vi.spyOn(api, "listDossiers").mockResolvedValue({ items: [] } as never);
    const { container } = render(<QueryClientProvider client={createQueryClient()}><EmergingThemesDetector radarId="r1" /></QueryClientProvider>);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Theme Radar");
    expect(container.querySelectorAll('[data-workspace-drawing="rdLab"]')).toHaveLength(1);
  });
});
