// Demo polish (design review, 2026-11-29): labelled engagement fields and Theme Builder step numbers.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { EngagementDashboard } from "../src/pages/EngagementDashboard";
import { ThemeBuilder } from "../src/pages/ThemeBuilder";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("demo polish", () => {
  it("labels every Open a new issue field with visible text", () => {
    vi.spyOn(api, "listEngagementRecords").mockResolvedValue({ records: [] } as never);
    render(<EngagementDashboard />);
    const form = within(screen.getByRole("heading", { name: "Open a new issue" }).closest("section")!);
    for (const name of ["Company ID", "Company name", "Sector (optional)", "Issue theme"]) {
      const field = form.getByRole("textbox", { name }) as HTMLInputElement;
      expect(field.closest("label")?.className).toBe("field-label");
      fireEvent.change(field, { target: { value: "x" } });
      expect(field.value).toBe("x");
    }
    const severity = form.getByRole("combobox", { name: "Severity" }) as HTMLSelectElement;
    expect(severity.closest("label")?.className).toBe("field-label");
    fireEvent.change(severity, { target: { value: "high" } });
    expect(severity.value).toBe("high");
  });

  it("numbers the Theme Builder steps without a gap before activities exist", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } })));
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [] } as never);
    vi.spyOn(api, "getThemeResults").mockResolvedValue({ results: [] } as never);
    render(<ThemeBuilder initialRunId="r1" />);
    expect(screen.getByRole("heading", { name: "2. Choose the company universe" })).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "3. Run progress" })).toBeTruthy();
  });
});
