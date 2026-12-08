// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ThemeToggle } from "../src/components/AppSidebar";

beforeEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
  vi.stubGlobal("fetch", () => Promise.reject(new Error("offline")));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const bar = () => render(<ThemeToggle />);

describe("Theme toggle in the sidebar", () => {
  it("starts dark with no stored choice and switches to light and back, storing each choice", () => {
    bar();
    fireEvent.click(screen.getByRole("button", { name: "Switch to light theme" }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem("arp.theme")).toBe("light");
    fireEvent.click(screen.getByRole("button", { name: "Switch to dark theme" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(localStorage.getItem("arp.theme")).toBe("dark");
  });

  it("offers the dark theme when the page was set light before first paint", () => {
    document.documentElement.dataset.theme = "light";
    bar();
    expect(screen.getByRole("button", { name: "Switch to dark theme" })).toBeTruthy();
  });
});
