// #/argus/settings and the profile select of step 3 (argus-target-state slice 8, AC-64 to AC-66).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { ArgusSettings } from "../src/pages/ArgusSettings";
import { ArgusSchema } from "../src/pages/ArgusSchema";
import type { ArgusFlow, ArgusProfile, ArgusProfileSettings } from "../src/types";

const base: ArgusProfileSettings = { mode: "normal", passages_per_field: 12, batch_size: 0, send_below_score: 0.6, model: null, ocr: "auto", cost_limit_usd: 25, run_review: true };
const PROFILES: ArgusProfile[] = [
  { name: "Standard", default: true, settings: base },
  { name: "Quick", default: false, settings: { ...base, mode: "cheap", passages_per_field: 3 } },
  { name: "Thorough", default: false, settings: { ...base, mode: "max", passages_per_field: 20 } },
];
const runs = [{ params: { settings_profile: "Standard" } }, { params: { settings_profile: "Standard (changed)" } }, { params: { settings_profile: "Standard" } }, { params: { settings_profile: "Standard" } }, { params: {} }];

const MODES = {
  cheap: { evidence_max_chunks: 8, extraction_group_size: 5, confidence_review_threshold: 0.5 },
  normal: { evidence_max_chunks: 12, extraction_group_size: 0, confidence_review_threshold: 0.6 },
  max: { evidence_max_chunks: 20, extraction_group_size: 0, confidence_review_threshold: 0.8 },
};
const pipeline = () => vi.spyOn(api, "getExtractionPipeline").mockResolvedValue({ modes: MODES } as never);

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function settingsPage(role = "analyst") {
  vi.spyOn(api, "listArgusProfiles").mockResolvedValue(PROFILES);
  vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "a", name: "a", role } as never);
  vi.spyOn(api, "listRuns").mockResolvedValue({ runs } as never);
  pipeline();
  render(<ArgusSettings />);
}

describe("Extraction settings page", () => {
  it("lists the profiles, the default with how many runs used it, and the editor's sections (AC-64)", async () => {
    settingsPage();
    const list = await screen.findByRole("region", { name: "Profiles" });
    expect(within(list).getAllByRole("button").map((b) => b.textContent)).toEqual(["Standard", "Quick", "Thorough"]);
    expect(within(list).getByText("Default · used by 4 runs")).toBeTruthy();
    const editor = screen.getByRole("region", { name: "Settings of Standard" });
    expect([...editor.querySelectorAll("legend")].map((l) => l.textContent)).toEqual(["READING", "FINDING AND EXTRACTING", "CHECKING", "LIMITS"]);
    expect(editor.querySelectorAll("input, select")).toHaveLength(8);
    expect(["Duplicate", "Make default", "Save"].map((n) => within(editor).getByRole("button", { name: n }))).toHaveLength(3);
  });

  it("saves the changed settings with one PUT of all eight keys (AC-65)", async () => {
    settingsPage();
    const put = vi.spyOn(api, "updateArgusProfile").mockResolvedValue(PROFILES[0]);
    const editor = await screen.findByRole("region", { name: "Settings of Standard" });
    const save = within(editor).getByRole("button", { name: "Save" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(editor.querySelector("#profile-evidence")!, { target: { value: "7" } });
    expect(save.disabled).toBe(false);
    fireEvent.click(save);
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect(put).toHaveBeenCalledWith("Standard", { ...base, passages_per_field: 7 });
    expect(Object.keys(put.mock.calls[0][1])).toHaveLength(8);
  });

  it("shows another profile's settings when it is chosen", async () => {
    settingsPage();
    fireEvent.click(await screen.findByRole("button", { name: "Quick" }));
    const editor = screen.getByRole("region", { name: "Settings of Quick" });
    expect((editor.querySelector("#profile-mode") as HTMLSelectElement).value).toBe("cheap");
    expect((editor.querySelector("#profile-evidence") as HTMLInputElement).value).toBe("3");
    expect((within(editor).getByRole("button", { name: "Make default" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("makes a copy under a new name", async () => {
    settingsPage();
    const create = vi.spyOn(api, "createArgusProfile").mockResolvedValue({ name: "Standard copy", default: false, settings: base });
    fireEvent.click(await screen.findByRole("button", { name: "Duplicate" }));
    expect((screen.getByLabelText("Name of the copy") as HTMLInputElement).value).toBe("Standard copy");
    fireEvent.click(screen.getByRole("button", { name: "Create profile" }));
    await waitFor(() => expect(create).toHaveBeenCalledWith("Standard copy", base));
  });

  it("fills the quality's own numbers when the quality changes", async () => {
    settingsPage();
    const editor = await screen.findByRole("region", { name: "Settings of Standard" });
    await waitFor(() => expect(vi.mocked(api.getExtractionPipeline)).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 0));
    fireEvent.change(editor.querySelector("#profile-mode")!, { target: { value: "max" } });
    expect((editor.querySelector("#profile-evidence") as HTMLInputElement).value).toBe("20");
    expect((editor.querySelector("#profile-score") as HTMLInputElement).value).toBe("0.8");
  });

  it("is read-only for a viewer", async () => {
    settingsPage("viewer");
    const editor = await screen.findByRole("region", { name: "Settings of Standard" });
    await waitFor(() => expect((within(editor).getByRole("button", { name: "Duplicate" }) as HTMLButtonElement).disabled).toBe(true));
    expect((editor.querySelector("#profile-evidence") as HTMLInputElement).disabled).toBe(true);
  });
});

describe("Step 3 profile select", () => {
  const flow = (settings: Partial<ArgusFlow["settings"]> = {}) => ({
    flow_id: "f1", step: 3, companies: [], files: [], repeat: {}, repeat_rows: [], schema_choice: null,
    settings: { mode: "normal", batch: false, evidence_passages: null, profile: null, overrides: { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, run_review: null }, ...settings },
  }) as unknown as ArgusFlow;
  function step3(f: ArgusFlow) {
    vi.spyOn(api, "listSchemas").mockResolvedValue([]);
    vi.spyOn(api, "listPresets").mockResolvedValue([]);
    vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "a", name: "a", role: "analyst" } as never);
    vi.spyOn(api, "getTransitionPlanIndicators").mockResolvedValue([] as never);
    vi.spyOn(api, "listArgusProfiles").mockResolvedValue(PROFILES);
    pipeline();
    const act = vi.fn();
    render(<ArgusSchema flow={f} busy={false} act={act} />);
    return act;
  }

  it("shows the default profile, its settings and the note (AC-66)", async () => {
    step3(flow());
    const select = (await screen.findByLabelText("PROFILE")) as HTMLSelectElement;
    expect(select.value).toBe("Standard");
    expect(screen.getByText("Saved in Extraction settings. Changes here apply to this run only.")).toBeTruthy();
    expect((document.querySelector("#argus-evidence") as HTMLInputElement).value).toBe("12");
  });

  it("changes the settings rows when another profile is chosen, and saves that choice on the flow (AC-66)", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow({ profile: "Quick" }));
    const act = step3(flow({ profile: "Quick" }));
    expect(((await screen.findByLabelText("PROFILE")) as HTMLSelectElement).value).toBe("Quick");
    expect((document.querySelector("#argus-evidence") as HTMLInputElement).value).toBe("3");
    expect((document.querySelector("#argus-mode") as HTMLSelectElement).value).toBe("cheap");
    fireEvent.change(screen.getByLabelText("PROFILE"), { target: { value: "Thorough" } });
    expect(act).toHaveBeenCalledTimes(1);
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Thorough" }) });
  });

  it("a change in a row is an override for this run only", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = step3(flow({ profile: "Quick" }));
    await screen.findByLabelText("PROFILE");
    const input = screen.getByLabelText(/Evidence passages/) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "5" } });
    fireEvent.blur(input);
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Quick", overrides: expect.objectContaining({ passages_per_field: 5, mode: null }) }) });
  });

  it("choosing the quality Max alone takes Max's evidence count and review score", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = step3(flow());
    await screen.findByLabelText("PROFILE");
    await waitFor(() => expect(vi.mocked(api.getExtractionPipeline)).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 0));
    fireEvent.change(document.querySelector("#argus-mode")!, { target: { value: "max" } });
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Standard", overrides: expect.objectContaining({ mode: "max", passages_per_field: 20, send_below_score: 0.8 }) }) });
  });

  it("a flow that chose a quality before profiles keeps it as an override", async () => {
    step3(flow({ mode: "cheap", evidence_passages: 4 }));
    await screen.findByLabelText("PROFILE");
    // the three fields are filled one render after the other: wait for each, not only the first
    await waitFor(() => expect((document.querySelector("#argus-mode") as HTMLSelectElement).value).toBe("cheap"));
    await waitFor(() => expect((document.querySelector("#argus-evidence") as HTMLInputElement).value).toBe("4"));
    await waitFor(() => expect((document.querySelector("#argus-score") as HTMLInputElement).value).toBe("0.5"));
  });
});
