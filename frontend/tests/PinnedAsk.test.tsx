// Ask ARP pinned beside a page, on agent turns (spec agent-panel): context, thread, skill picker, errors.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import { PinnedAsk } from "../src/components/PinnedAsk";
import type { AgentSkill } from "../src/types";
import { turn } from "./agentTurn";

const SKILLS: AgentSkill[] = ["disclosure-pipeline", "engagement-dossier", "theme-deep-dive"].map((id) => ({ id, description: id, routes: ["read"], capabilities: [] }));
const CONTEXT = { workspace: "argus" } as const;

beforeEach(() => {
  vi.spyOn(api, "listAgentSkills").mockResolvedValue([]);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const ask = (q: string, about = "Argus") => {
  fireEvent.change(screen.getByLabelText(`Ask about ${about}`), { target: { value: q } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
};

describe("PinnedAsk", () => {
  it("shows the answer window before anything is asked, and a suggestion asks it", async () => {
    const post = vi.spyOn(api, "postAgentTurn").mockResolvedValue(turn({ question: "Which companies are open?" }));
    render(<PinnedAsk about="Argus" canAsk suggestions={["Which companies are open?"]} context={CONTEXT} />);
    expect(screen.getByRole("log", { name: "Answers" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Which companies are open?" }));
    expect(await screen.findByText("Seven companies.")).toBeTruthy();
    expect(post).toHaveBeenCalledWith({ question: "Which companies are open?", context: CONTEXT, thread_id: undefined, skill: undefined });
  });

  it("sends the page's context, then the thread of the last answer, and has no Open thread link", async () => {
    const post = vi.spyOn(api, "postAgentTurn")
      .mockResolvedValueOnce(turn({ turn_id: "u1", thread_id: "T", question: "First?" }))
      .mockResolvedValueOnce(turn({ turn_id: "u2", thread_id: "T", question: "Second?", result: { answer_text: "Eight values." } }));
    render(<PinnedAsk about="Argus" canAsk suggestions={[]} context={{ workspace: "argus", run_id: "R", company_id: "C" }} />);
    ask("First?");
    expect(await screen.findByText("Seven companies.")).toBeTruthy();
    ask("Second?");
    expect(await screen.findByText("Eight values.")).toBeTruthy();
    expect(JSON.parse(JSON.stringify(post.mock.calls[0][0]))).toEqual({ question: "First?", context: { workspace: "argus", run_id: "R", company_id: "C" } });
    expect(JSON.parse(JSON.stringify(post.mock.calls[1][0]))).toMatchObject({ question: "Second?", thread_id: "T" });
    expect(screen.queryByRole("link", { name: "Open thread" })).toBeNull();
  });

  it("offers the skills after No skill, sends the chosen one, and sends none for No skill", async () => {
    vi.spyOn(api, "listAgentSkills").mockResolvedValue(SKILLS);
    const post = vi.spyOn(api, "postAgentTurn").mockResolvedValue(turn());
    render(<PinnedAsk about="Argus" canAsk suggestions={[]} context={CONTEXT} />);
    const select = (await screen.findByLabelText("Skill")) as HTMLSelectElement;
    expect([...select.options].map((o) => o.textContent)).toEqual(["No skill", "disclosure-pipeline", "engagement-dossier", "theme-deep-dive"]);
    fireEvent.change(select, { target: { value: "theme-deep-dive" } });
    ask("Q?");
    await screen.findByText("Seven companies.");
    expect(JSON.parse(JSON.stringify(post.mock.calls[0][0])).skill).toBe("theme-deep-dive");
    fireEvent.change(select, { target: { value: "" } });
    ask("Q2?");
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(JSON.stringify(post.mock.calls[1][0])).not.toContain("skill");
  });

  it("shows no Skill select when the skills request fails, and the question box stays enabled", async () => {
    const skills = vi.spyOn(api, "listAgentSkills").mockRejectedValue(new Error("500: boom"));
    render(<PinnedAsk about="Argus" canAsk suggestions={[]} context={CONTEXT} />);
    await waitFor(() => expect(skills).toHaveBeenCalled());
    expect(screen.queryByLabelText("Skill")).toBeNull();
    expect((screen.getByLabelText("Ask about Argus") as HTMLInputElement).disabled).toBe(false);
  });

  it("says so when the request fails, shows the question, and keeps the question box usable", async () => {
    vi.spyOn(api, "postAgentTurn").mockRejectedValue(new Error("500: boom"));
    render(<PinnedAsk about="Argus" canAsk suggestions={[]} context={CONTEXT} />);
    ask("Q?");
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    expect(screen.getByText("Q?", { selector: "p.ask-question" })).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toBe("boom");
    expect((screen.getByLabelText("Ask about Argus") as HTMLInputElement).disabled).toBe(false);
  });

  it("is read-only for a role that cannot ask: no suggestions, no skills request, no Skill select", () => {
    const skills = vi.spyOn(api, "listAgentSkills").mockResolvedValue(SKILLS);
    render(<PinnedAsk about="Argus" canAsk={false} suggestions={["x"]} context={CONTEXT} />);
    expect((screen.getByLabelText("Ask about Argus") as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "x" })).toBeNull();
    expect(skills).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("Skill")).toBeNull();
  });

  it("puts a prefilled question into the box", async () => {
    render(<PinnedAsk about="Argus" canAsk suggestions={[]} prefill={{ text: "About this: " }} context={CONTEXT} />);
    expect((screen.getByLabelText("Ask about Argus") as HTMLInputElement).value).toBe("About this: ");
  });
});
