// Argus target state, slice 10 (spec argus-target-state): step 3 of a flow handed over from a Research Desk answer.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { ArgusSchema } from "../src/pages/ArgusSchema";
import type { ArgusFlow } from "../src/types";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const flow = (desk: unknown) => ({
  flow_id: "f1", step: 3, companies: [], files: [], repeat: {}, repeat_rows: [], schema_choice: null, desk_chat: desk,
  settings: { mode: "normal", batch: false, evidence_passages: null, profile: null, overrides: {} },
}) as unknown as ArgusFlow;

function step3(f: ArgusFlow) {
  vi.spyOn(api, "listSchemas").mockResolvedValue([]);
  vi.spyOn(api, "listPresets").mockResolvedValue([]);
  vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "a", name: "a", role: "analyst" } as never);
  vi.spyOn(api, "getTransitionPlanIndicators").mockResolvedValue([] as never);
  vi.spyOn(api, "listArgusProfiles").mockResolvedValue([]);
  vi.spyOn(api, "getExtractionPipeline").mockResolvedValue({ modes: {} } as never);
  render(<ArgusSchema flow={f} busy={false} act={vi.fn()} />);
}

describe("Step 3 of a flow from the Research Desk", () => {
  it("says where the fields come from and links back to the chat (AC-78)", async () => {
    step3(flow({ chat_id: 7, title: "Green capex share", fields: 4 }));
    const banner = await screen.findByRole("region", { name: "From Research Desk" });
    expect(banner.textContent).toContain("FROM RESEARCH DESK");
    expect(banner.textContent).toContain('Started from the chat "Green capex share". 4 fields were taken over from that answer.');
    expect(within(banner).getByRole("link", { name: "Back to the chat" }).getAttribute("href")).toBe("#/argus/desk/7");
  });

  it("has no banner on a flow that did not start there", async () => {
    step3(flow(null));
    await screen.findByRole("region", { name: "What to extract" });
    expect(screen.queryByRole("region", { name: "From Research Desk" })).toBeNull();
  });
});
