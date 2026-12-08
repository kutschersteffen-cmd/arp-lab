// R&D Lab pages in the new layout (PR "R&D Lab pages in the new app layout"): the branches the restyle touched.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import { ThemeBuilder } from "../src/pages/ThemeBuilder";
import { ThemeDossiers } from "../src/pages/ThemeDossiers";
import { ThemeResearch } from "../src/pages/ThemeResearch";
import type { DossierItem } from "../src/types";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("R&D Lab pages in the Linear look", () => {
  it("Theme Builder: the universe card is wide and numbered 3 once a theme is drafted", async () => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    vi.spyOn(api, "decomposeTheme").mockResolvedValue({ name: "Grid", description: "d", activities: [] } as never);
    render(<ThemeBuilder />);
    expect(screen.getByRole("heading", { name: "2. Choose the company universe" }).closest("section")!.className).not.toContain("tb-wide");
    fireEvent.change(screen.getByLabelText("Macro theme name"), { target: { value: "Grid" } });
    fireEvent.click(screen.getByRole("button", { name: "Decompose into activities" }));
    const heading = await screen.findByRole("heading", { name: "3. Choose the company universe" });
    expect(heading.closest("section")!.className).toContain("tb-wide");
  });

  it("Themes list: a candidate dossier without a step reads Emerging Themes and a dash", async () => {
    const item: DossierItem = { dossier_id: "d9", name: "Cand", status: "active", origin: "candidate", run_id: null, theme_id: null, current_step: null, created_at: "2026-11-30T10:00:00Z" } as unknown as DossierItem;
    vi.spyOn(api, "listDossiers").mockResolvedValue({ items: [item] });
    vi.spyOn(api, "getDossier").mockRejectedValue(new Error("none"));
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    render(<ThemeDossiers params={[]} onFindCompanies={() => {}} />);
    const row = (await screen.findByRole("link", { name: "Cand" })).closest("tr")!;
    expect(row.querySelector('td[data-label="Origin"]')!.textContent).toBe("Emerging Themes");
    expect(row.querySelector('td[data-label="Current step"]')!.textContent).toBe("—");
  });

  it("Theme research: a failed first load shows the error inside the page root, with the way back", async () => {
    vi.spyOn(api, "getResearch").mockRejectedValue(new Error("boom"));
    vi.spyOn(api, "getDossier").mockRejectedValue(new Error("none"));
    const { container } = render(<ThemeResearch id="d1" />);
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("boom"));
    expect(container.querySelector(".page.scr-page")).not.toBeNull();
    expect(screen.getByRole("link", { name: "Back to the dossier" })).toBeTruthy();
  });
});
