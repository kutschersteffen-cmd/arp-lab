// R&D Lab target state, slice 4 (spec rd-lab-target-state): the Themes banner and step bars, the Universe result card.
// AC-50 to AC-52, AC-55 to AC-57, AC-59, AC-73, AC-74 and the card of AC-60/AC-61.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/lib/queryClient";
import { api } from "../src/api/client";
import { stepSegments } from "../src/lib/dossiers";
import { universeCounts } from "../src/lib/radar";
import { ThemeDossiers } from "../src/pages/ThemeDossiers";
import type { Dossier, DossierItem, DossierStepState, RunManifest } from "../src/types";

const typed = vi.hoisted(() => ({ GET: vi.fn() }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: typed,
  unwrap: (r: { data?: unknown; error?: { detail?: string } }) => {
    if (r.error) throw new Error(`422: ${r.error.detail}`);
    return r.data;
  },
}));
const hub = vi.hoisted(() => ({ runs: [] as unknown[] }));
vi.mock("../src/pages/ProcessHub", () => ({
  ProcessFlow: () => <div data-testid="flow" />,
  useActivity: () => ({}),
  useHouseFlow: () => ({ flow: null }),
}));
vi.mock("../src/lib/hubData", () => ({ useRuns: () => ({ runs: hub.runs }) }));
import { DesignStrategy } from "../src/pages/DesignStrategy";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  typed.GET.mockReset();
  hub.runs = [];
  window.location.hash = "";
});

const step = (title: string, state: DossierStepState, detail = "") => ({ title, state, detail });
const STEPS = ["Spot", "Define", "Research", "Find companies"];
const states = (...s: DossierStepState[]) => s.map((state, i) => step(STEPS[i], state, state === "waiting" ? "ratify v1" : ""));

describe("stepSegments (D12)", () => {
  it("folds skipped into done, waiting into active, and names the third step and who it waits on", () => {  // AC-55
    const r = stepSegments(states("done", "skipped", "waiting", "not_started"));
    expect(r).toEqual({ segments: ["done", "done", "active", "open"], current: "Research", waitingOn: "you · ratify v1" });
  });
  it("reads Done and nobody when every step is done", () => {  // AC-56
    expect(stepSegments(states("done", "done", "done", "done"))).toEqual({ segments: ["done", "done", "done", "done"], current: "Done", waitingOn: "nobody" });
  });
  it("shows a failed step as active but waits on nobody", () => {  // AC-57
    const r = stepSegments(states("done", "done", "failed", "not_started"));
    expect(r.segments).toEqual(["done", "done", "active", "open"]);
    expect(r.waitingOn).toBe("nobody");
  });
  it("counts running as active and not_built as open", () => {
    expect(stepSegments(states("running", "not_built", "not_started", "not_started")).segments).toEqual(["active", "open", "open", "open"]);
  });
});

describe("universeCounts (D13)", () => {
  it("splits exposed from excluded and counts unclear across both", () => {  // AC-59
    const rows = [
      ...Array.from({ length: 3 }, () => ({ tier: "out", needs_check: false })),
      { tier: "high", needs_check: true }, { tier: "high", needs_check: false }, { tier: "medium", needs_check: false }, { tier: "low", needs_check: false },
      { tier: "out", needs_check: true },
    ];
    expect(universeCounts(rows)).toEqual({ screened: 8, exposed: 4, excluded: 4, unclear: 2 });
  });
});

const item = (id: string, name: string): DossierItem => ({ dossier_id: id, name, status: "active", origin: "topic", run_id: null, theme_id: null, current_step: 2, created_at: "2026-11-30T10:00:00Z" });
const dossier = (id: string, name: string, steps: ReturnType<typeof states>): Dossier =>
  ({ ...item(id, name), created_by: "ana", taxonomy_id: null, steps: steps.map((s, i) => ({ ...s, number: i + 1, href: null })) }) as unknown as Dossier;

function mockList(items: DossierItem[], dossiers: Record<string, Dossier | Error> = {}) {
  vi.spyOn(api, "listDossiers").mockResolvedValue({ items });
  vi.spyOn(api, "getDossier").mockImplementation((id: string) => {
    const d = dossiers[id];
    return d instanceof Error || d === undefined ? Promise.reject(d ?? new Error("none")) : Promise.resolve(d);
  });
  vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
}

describe("Themes list: step bars (D12)", () => {
  it("gives each row a Steps cell with four segments and a Waiting on cell", async () => {  // AC-74
    mockList([item("d1", "Hydrogen")], { d1: dossier("d1", "Hydrogen", states("done", "waiting", "not_started", "not_started")) });
    render(<ThemeDossiers params={[]} onFindCompanies={() => {}} />);
    const row = (await screen.findByRole("link", { name: "Hydrogen" })).closest("tr")!;
    const steps = await waitFor(() => {
      const cell = row.querySelector<HTMLElement>('td[data-label="Steps"]')!;
      expect(cell.querySelectorAll("[data-state]")).toHaveLength(4);
      return cell;
    });
    expect(Array.from(steps.querySelectorAll("[data-state]")).map((e) => e.getAttribute("data-state"))).toEqual(["done", "active", "open", "open"]);
    expect(within(steps).getByRole("img", { name: "Define: active" })).toBeTruthy();
    expect(steps.textContent).toBe("Define");
    expect(row.querySelector('td[data-label="Waiting on"]')!.textContent).toBe("you · ratify v1");
    expect(screen.getByRole("columnheader", { name: "Steps" })).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Waiting on" })).toBeTruthy();
  });

  it("leaves the two cells empty when the dossier does not load", async () => {
    mockList([item("d1", "Hydrogen")], { d1: new Error("500") });
    render(<ThemeDossiers params={[]} onFindCompanies={() => {}} />);
    const row = (await screen.findByRole("link", { name: "Hydrogen" })).closest("tr")!;
    await waitFor(() => expect(api.getDossier).toHaveBeenCalled());
    expect(row.querySelector('td[data-label="Steps"]')!.textContent).toBe("");
    expect(row.querySelector('td[data-label="Waiting on"]')!.textContent).toBe("");
  });

  it("keeps the empty message", async () => {  // AC-58
    mockList([]);
    render(<ThemeDossiers params={[]} onFindCompanies={() => {}} />);
    expect(await screen.findByText("No dossiers yet. Create one above, or promote an Emerging Themes candidate.")).toBeTruthy();
  });
});

describe("Themes list: Ask banner (D4)", () => {
  it("sends the trimmed text on Enter and nothing when empty", async () => {  // AC-50 to AC-52
    mockList([]);
    const onAsk = vi.fn();
    render(<ThemeDossiers params={[]} onFindCompanies={() => {}} onAsk={onAsk} />);
    expect(await screen.findByText("Ask ARP about your themes")).toBeTruthy();
    const input = screen.getByRole("textbox", { name: "Ask about Themes" });
    fireEvent.submit(input.closest("form")!);
    expect(onAsk).not.toHaveBeenCalled();
    fireEvent.change(input, { target: { value: "  Which themes wait on me?  " } });
    fireEvent.submit(input.closest("form")!);
    expect(onAsk).toHaveBeenCalledExactlyOnceWith("Which themes wait on me?");
  });

  it("is absent without onAsk", async () => {  // AC-73
    mockList([]);
    render(<ThemeDossiers params={[]} onFindCompanies={() => {}} />);
    await screen.findByText("No dossiers yet. Create one above, or promote an Emerging Themes candidate.");
    expect(screen.queryByRole("textbox", { name: "Ask about Themes" })).toBeNull();
    expect(screen.queryByText("Ask ARP about your themes")).toBeNull();
  });

  it("is absent on a dossier page", async () => {  // AC-53
    mockList([], { d1: dossier("d1", "Hydrogen", states("done", "not_started", "not_started", "not_started")) });
    render(<ThemeDossiers params={["d1"]} onFindCompanies={() => {}} onAsk={() => {}} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Hydrogen" })).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: "Ask about Themes" })).toBeNull();
  });
});

const run = (over: Partial<RunManifest>) => ({ run_id: "t1", run_type: "theme", status: "completed", created_at: "2026-11-29T10:00:00Z", params: {}, ...over }) as RunManifest;
const renderStrategy = () => render(<QueryClientProvider client={createQueryClient()}><DesignStrategy /></QueryClientProvider>);

describe("Universe result card (D13)", () => {
  it("shows the last theme run's numbers and a link to its review", async () => {  // AC-60
    hub.runs = [run({ run_id: "old", created_at: "2026-11-01T10:00:00Z" }), run({ run_id: "theme_8990bf15d12a" })];
    typed.GET.mockResolvedValue({ data: { rows: [{ tier: "out", needs_check: false }, { tier: "high", needs_check: true }, { tier: "low", needs_check: false }] } });
    renderStrategy();
    expect(await screen.findByRole("heading", { name: "What the last step produced" })).toBeTruthy();
    expect(await screen.findByText("3 screened · 2 exposed · 1 excluded · 1 unclear")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open the review" }).getAttribute("href")).toBe("#/review/theme/theme_8990bf15d12a");
    expect(typed.GET).toHaveBeenCalledWith("/api/themes/runs/{run_id}/exposure", { params: { path: { run_id: "theme_8990bf15d12a" } } });
  });

  it("is absent with no finished theme run", async () => {  // AC-61
    hub.runs = [run({ status: "running" }), run({ run_type: "argus" })];
    renderStrategy();
    await screen.findByRole("heading", { name: "Build a thematic universe" });
    expect(screen.queryByRole("heading", { name: "What the last step produced" })).toBeNull();
    expect(typed.GET).not.toHaveBeenCalled();
  });
});

describe("Themes list: R&D Lab head (D14)", () => {
  it("shows the drawing before the h1 and keeps the title and purpose line", async () => {  // AC-65, AC-66 for #/themes
    mockList([]);
    const { container } = render(<ThemeDossiers params={[]} onFindCompanies={() => {}} />);
    const h1 = await screen.findByRole("heading", { level: 1, name: "Theme dossiers" });
    const drawings = container.querySelectorAll('[data-workspace-drawing="rdLab"]');
    expect(drawings).toHaveLength(1);
    expect(drawings[0].compareDocumentPosition(h1) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText(/One record per theme/)).toBeTruthy();
  });

  it("leaves a dossier page without the R&D Lab drawing", async () => {  // D14: dossier pages keep their heads
    mockList([], { d1: dossier("d1", "Hydrogen", states("done", "not_started", "not_started", "not_started")) });
    const { container } = render(<ThemeDossiers params={["d1"]} onFindCompanies={() => {}} />);
    await screen.findByRole("heading", { level: 1, name: "Hydrogen" });
    expect(container.querySelector('[data-workspace-drawing="rdLab"]')).toBeNull();
  });
});
