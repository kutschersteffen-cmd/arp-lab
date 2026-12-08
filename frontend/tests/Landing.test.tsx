// Landing in the Linear layout (spec landing-linear): the pill, the "Needs you" count, the signed-in name, the workspace row.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render } from "@testing-library/react";
import type { RunManifest } from "../src/types";

const hub = vi.hoisted(() => ({ runs: null as RunManifest[] | null, waiting: null as number | null, me: null as { name: string } | null }));
vi.mock("../src/lib/hubData", () => ({ useRuns: () => ({ runs: hub.runs }), useWaitingTotal: () => hub.waiting }));
vi.mock("../src/lib/reviewer", () => ({ useMe: () => hub.me }));
vi.mock("../src/components/Orb", () => ({ Orb: ({ speaking }: { speaking?: boolean }) => <div data-testid="orb" data-speaking={String(!!speaking)} /> }));
import { Landing } from "../src/pages/Landing";

const run = (status: string) => ({ run_id: status, status }) as unknown as RunManifest;
const norm = (el: Element | null) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();

afterEach(() => {
  cleanup();
  hub.runs = null;
  hub.waiting = null;
  hub.me = null;
});

describe("Landing", () => {
  it("shows the pill and the Needs you count from the runs and the waiting total (AC-17, AC-17c)", () => {
    hub.runs = [run("running"), run("pending"), run("done")];
    hub.waiting = 267;
    const { container } = render(<Landing />);
    expect(norm(container.querySelector(".landing-pill"))).toBe("2 agents at work · 267 items need you");
    expect(norm(container.querySelector(".landing-needs"))).toBe("Needs you 267");
  });

  it("leaves the pill out when nothing is known and shows a plain Needs you (AC-17d)", () => {
    const { container } = render(<Landing />);
    expect(container.querySelector(".landing-pill")).toBeNull();
    expect(norm(container.querySelector(".landing-needs"))).toBe("Needs you");
  });

  it("shows no count at 0 waiting, and the known running count alone while waiting is unknown (AC-17b)", () => {
    hub.runs = [run("running")];
    hub.waiting = 0;
    const first = render(<Landing />);
    expect(norm(first.container.querySelector(".landing-pill"))).toBe("1 agent at work · Nothing needs you");
    expect(norm(first.container.querySelector(".landing-needs"))).toBe("Needs you");
    first.unmount();
    hub.waiting = null;
    const second = render(<Landing />);
    expect(norm(second.container.querySelector(".landing-pill"))).toBe("1 agent at work");
  });

  it("names the signed-in user, but not the loopback dev user (AC-10, AC-10b)", () => {
    hub.me = { name: " analyst1 " };
    const first = render(<Landing />);
    expect(norm(first.container.querySelector("header"))).toContain("Signed in as analyst1");
    first.unmount();
    hub.me = { name: "dev" };
    const second = render(<Landing />);
    expect(norm(second.container.querySelector("header"))).not.toContain("Signed in as");
  });

  it("links the two entries and the five workspaces in order (AC-7, AC-8)", () => {
    const { container } = render(<Landing />);
    expect(container.querySelector(".landing-open")?.getAttribute("href")).toBe("#/home");
    expect(container.querySelector(".landing-needs")?.getAttribute("href")).toBe("#/review");
    const ws = [...container.querySelectorAll(".landing-ws a")];
    expect(ws.map((a) => [a.getAttribute("href"), norm(a)])).toEqual([
      ["#/argus", "Argus"],
      ["#/rdLab", "R&D Lab"],
      ["#/stewardiq", "StewardIQ"],
      ["#/transitionIntel", "Transition Intel"],
      ["#/dataHub", "Data Hub"],
    ]);
    expect(ws.every((a) => a.querySelectorAll('svg[aria-hidden="true"]').length === 1)).toBe(true);
  });

  it("opens each promise with its number (AC-11)", () => {
    const { container } = render(<Landing />);
    expect([...container.querySelectorAll(".landing-n")].map((e) => e.textContent)).toEqual(["01 · Plan", "02 · Cite", "03 · Approve"]);
  });

  it("makes the Orb speak while Open ARP is hovered or focused", () => {
    const { container, getByTestId } = render(<Landing />);
    const open = container.querySelector(".landing-open")!;
    const speaking = () => getByTestId("orb").getAttribute("data-speaking");
    expect(speaking()).toBe("false");
    fireEvent.pointerEnter(open);
    expect(speaking()).toBe("true");
    fireEvent.pointerLeave(open);
    expect(speaking()).toBe("false");
    fireEvent.focus(open);
    expect(speaking()).toBe("true");
    fireEvent.blur(open);
    expect(speaking()).toBe("false");
  });
});
