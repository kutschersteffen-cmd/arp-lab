// A page head asks for a drawing that hugs its art (fit), so it can be sized to the title's capital letters.
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { WorkspaceDrawing } from "../src/components/WorkspaceDrawing";

afterEach(() => {
  cleanup();
  delete (SVGElement.prototype as { getBBox?: unknown }).getBBox;
});

describe("WorkspaceDrawing fit", () => {
  it("keeps the default box without fit", () => {
    const { container } = render(<WorkspaceDrawing id="argus" accent={null} />);
    expect(container.querySelector("svg")?.getAttribute("viewBox")).toBe("-6 -30 212 190");
  });

  it("takes the measured art, one unit of air around it, as its viewBox", () => {
    (SVGElement.prototype as { getBBox?: unknown }).getBBox = () => ({ x: 10, y: 20, width: 100, height: 50 });
    const { container } = render(<WorkspaceDrawing id="argus" accent={null} fit />);
    expect(container.querySelector("svg")?.getAttribute("viewBox")).toBe("9 19 102 52");
  });

  it("keeps the default box where the browser cannot measure", () => {
    const { container } = render(<WorkspaceDrawing id="argus" accent={null} fit />);
    expect(container.querySelector("svg")?.getAttribute("viewBox")).toBe("-6 -30 212 190");
  });
});
