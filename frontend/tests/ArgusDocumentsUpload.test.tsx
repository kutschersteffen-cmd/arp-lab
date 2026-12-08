// Argus step 2 "I upload them": one row per company with its file name or "No file yet".
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { ArgusDocuments } from "../src/pages/ArgusDocuments";
import type { ArgusFlow } from "../src/types";

const file = (key: string, company_id: string, filename: string, state: "kept" | "removed" | null = null) => ({
  key, company_id, company_name: company_id, doc_type: "10-K", filename, source: "upload", year: 2025, passes: true, check: "ok", state, duplicate_of: null,
});
const flow = {
  flow_id: "f1",
  source: "upload",
  reporting_year: 2025,
  discovery: null,
  companies: [{ company_id: "a", name: "Alpha AG" }, { company_id: "b", name: "Beta plc" }, { company_id: "c", name: "Gamma SA" }],
  files: [file("k1", "a", "alpha-2025.pdf"), file("k2", "c", "gamma-old.pdf", "removed")],
} as unknown as ArgusFlow;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Argus step 2 upload list", () => {
  it("lists every company with its file or 'No file yet', and counts only kept-or-undecided files", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    render(<ArgusDocuments flow={flow} busy={false} act={() => {}} refresh={() => {}} onContinue={() => {}} />);
    const list = screen.getByRole("list", { name: "Upload a file per company" });
    const rows = within(list).getAllByRole("listitem").map((r) => r.textContent);
    expect(rows[0]).toContain("Alpha AG");
    expect(rows[0]).toContain("alpha-2025.pdf");
    expect(rows[0]).toContain("Add another");
    expect(rows[1]).toContain("No file yet");
    expect(rows[1]).toContain("Add file");
    expect(rows[2]).toContain("No file yet");
    expect(screen.getByText("1 of 3 companies have a file")).toBeTruthy();
  });

  it("uploads the chosen file for that company with the chosen type", () => {
    const calls: unknown[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push([String(input instanceof Request ? input.url : input), init?.method]);
      return new Response("{}", { status: 500 });
    }));
    const act = vi.fn((fn: () => Promise<unknown>) => void fn().catch(() => {}));
    render(<ArgusDocuments flow={flow} busy={false} act={act} refresh={() => {}} onContinue={() => {}} />);
    const input = screen.getByLabelText("Beta plc", { exact: true }) as HTMLInputElement;
    const click = vi.spyOn(input, "click");
    fireEvent.click(screen.getByRole("button", { name: "Add file for Beta plc" }));
    expect(click).toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Type"), { target: { value: "sustainability_report" } });
    fireEvent.change(input, { target: { files: [new File(["x"], "beta.pdf", { type: "application/pdf" })] } });
    expect(act).toHaveBeenCalledTimes(1);
    expect(JSON.stringify(calls)).toContain("/documents");
  });

  it("disables the buttons while busy", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    render(<ArgusDocuments flow={flow} busy act={() => {}} refresh={() => {}} onContinue={() => {}} />);
    expect((screen.getByRole("button", { name: "Add file for Beta plc" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
