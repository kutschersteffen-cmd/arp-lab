// Rating Builder 2, slice 3 (spec rating-builder-2): the ratings list and the Boards builder screen.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { createQueryClient } from "../src/lib/queryClient";
import { RatingsList, RatingsRoute } from "../src/pages/Ratings";
import { pendingRatingName, setPendingRatingName, type RatingField, type RatingSummary, type PreviewResult } from "../src/lib/ratingBoard";

const FIELDS: RatingField[] = [
  { field_id: "f_bool", name: "Net-zero target", data_type: "boolean", unit: null, allowed_values: null, companies_with_value: 3, suggested_rule: { type: "yes_no" } },
  { field_id: "f_pct", name: "Green CapEx share", data_type: "percentage", unit: "%", allowed_values: null, companies_with_value: 3, suggested_rule: { type: "scale", bands: [] } },
  { field_id: "f_num", name: "Scope 1+2 intensity", data_type: "number", unit: "t/m€", allowed_values: null, companies_with_value: 2, suggested_rule: { type: "scale", bands: [] } },
  { field_id: "f_year", name: "Target year", data_type: "number", unit: null, allowed_values: null, companies_with_value: 3, suggested_rule: { type: "scale", bands: [] } },
  { field_id: "f_enum", name: "SBTi status", data_type: "enum", unit: null, allowed_values: ["committed", "validated"], companies_with_value: 3, suggested_rule: { type: "enum", map: { committed: 1, validated: 2 } } },
];

const COMPANIES = ["Ørsted", "Enel", "BASF"];

/** A preview the way the API answers: every company with the values of the metrics in the definition; with two metrics Enel gets a better letter. */
function preview(_name: string, def: unknown): Promise<PreviewResult> {
  const d = def as { pillars: { themes: { metrics: { field_id: string }[] }[] }[]; rules: unknown[] };
  const ids = d.pillars.flatMap((p) => p.themes.flatMap((t) => t.metrics.map((m) => m.field_id)));
  const value = (id: string, i: number) => (id === "f_bool" ? i !== 2 : id === "f_enum" ? (i === 0 ? "validated" : i === 1 ? "committed" : null) : id === "f_pct" ? [40, 20, 5][i] : id === "f_year" ? 2030 + i * 10 : [3, 9][i] ?? null);
  const better = ids.length > 1;
  const ruled = d.rules.length > 0;
  return Promise.resolve({
    companies: COMPANIES.map((company, i) => {
      const letter = i === 1 ? (better ? "AA" : "A") : i === 0 ? (ruled ? "BB" : "AAA") : "BB";
      return {
        issuer_ref: `i${i}`, company, score: [90, 60, 30][i], letter, calc_letter: "AAA", coverage_pct: 100, provisional: false,
        pillars: { P1: { score: 70, themes: { T1: 70 } } },
        rules_applied: ruled && i === 0 ? [{ rule: 1, type: "cap", from: "AAA", to: "BB" }] : [],
        indicators: Object.fromEntries(ids.map((id) => [id, { value: value(id, i), points: 2, max_points: 3, missing: value(id, i) == null }])),
      };
    }),
  });
}

const format2 = (over: Record<string, unknown> = {}) => ({
  pillars: [{ id: "P1", name: "Pillar 1", weight: 100, combine: "weighted", themes: [{ id: "T1", name: "Theme 1", weight: 100, combine: "weighted",
    metrics: [{ field_id: "f_bool", weight: 1, missing_policy: "reweight", rule: { type: "yes_no" } }] }] }],
  rules: [], rating_scale: "7_band", provisional_below: 50, ...over,
});
const rating = (status: "draft" | "ratified", definition: Record<string, unknown> = format2()): RatingSummary => ({
  id: "rt_1", name: "Climate credibility", version: 1, status,
  versions: [{ version: 1, status, definition, created_by: "a", ratified_by: status === "ratified" ? "b" : null }],
});

function setup(role: "analyst" | "viewer" | "approver" = "analyst") {
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role });
  vi.spyOn(api, "ratingFields").mockResolvedValue(FIELDS);
  vi.spyOn(api, "previewRating").mockImplementation(preview);
}
const renderRoute = (params: string[]) => render(<QueryClientProvider client={createQueryClient()}><RatingsRoute params={params} /></QueryClientProvider>);
const renderList = () => render(<QueryClientProvider client={createQueryClient()}><RatingsList /></QueryClientProvider>);
const pick = (label: string, text: string) => {
  const select = screen.getByLabelText(label) as HTMLSelectElement;
  const option = [...select.options].find((o) => o.textContent === text)!;
  fireEvent.change(select, { target: { value: option.value } });
};
const dt = { setData: () => undefined, effectAllowed: "" };
const drag = (from: HTMLElement, to: HTMLElement) => {
  fireEvent.dragStart(from, { dataTransfer: dt });
  fireEvent.dragOver(to, { dataTransfer: dt });
  fireEvent.drop(to, { dataTransfer: dt });
};
const chip = (name: string) => screen.getByText(name, { selector: ".rb-chip-name" }).closest(".rb-chip") as HTMLElement;
const addVia = async (name: string, target = "Pillar 1 › Theme 1") => {
  await screen.findByRole("complementary", { name: "Building blocks" });
  pick(`Add ${name} to…`, target);
};
const themes = () => [...document.querySelectorAll(".rb-theme")];
const now = (label: string) => screen.getByRole("slider", { name: label }).getAttribute("aria-valuenow");

beforeEach(() => { window.location.hash = "#/argus/ratings"; });
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  setPendingRatingName("");
});

describe("Ratings list", () => {
  it("lists the ratings with version and status as links to the version", async () => {
    setup();
    vi.spyOn(api, "listRatings").mockResolvedValue([rating("draft"), { ...rating("ratified"), id: "rt_2", name: "Second", version: 3 }]);
    renderList();
    const table = await screen.findByRole("table", { name: "Ratings" });
    expect(within(table).getByRole("link", { name: "Climate credibility" }).getAttribute("href")).toBe("#/argus/ratings/rt_1/v/1");
    expect(within(table).getByRole("link", { name: "Second" }).getAttribute("href")).toBe("#/argus/ratings/rt_2/v/3");
    expect(within(table).getByText("Draft")).toBeTruthy();
    expect(within(table).getByText("Ratified")).toBeTruthy();
  });

  it("says so when there is no rating, and offers a name form that opens an unsaved board", async () => {
    setup();
    vi.spyOn(api, "listRatings").mockResolvedValue([]);
    renderList();
    expect(await screen.findByText("No rating yet.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "New rating" }));
    fireEvent.change(screen.getByLabelText(/Rating name/), { target: { value: " Water risk " } });
    fireEvent.click(screen.getByRole("button", { name: "Create" }));
    expect(window.location.hash).toBe("#/argus/ratings/new");
    expect(pendingRatingName()).toBe("Water risk");
  });

  it("closes the name form again with Cancel", async () => {
    setup();
    vi.spyOn(api, "listRatings").mockResolvedValue([]);
    renderList();
    fireEvent.click(await screen.findByRole("button", { name: "New rating" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: "New rating" })).toBeTruthy();
  });

  it("gives a viewer the list without New rating", async () => {
    setup("viewer");
    vi.spyOn(api, "listRatings").mockResolvedValue([rating("draft")]);
    renderList();
    await screen.findByRole("table", { name: "Ratings" });
    expect(screen.queryByRole("button", { name: "New rating" })).toBeNull();
  });

  it("shows Loading first and the error when the list cannot be loaded", async () => {
    setup();
    vi.spyOn(api, "listRatings").mockRejectedValue(new Error("boom"));
    renderList();
    expect(screen.getByRole("status").textContent).toBe("Loading…");
    expect((await screen.findByRole("alert")).textContent).toContain("boom");
  });
});

describe("Rating routes", () => {
  it("answers an unknown path with a way back", () => {
    setup();
    renderRoute(["x", "y"]);
    expect(screen.getByRole("link", { name: "Back to Ratings" }).getAttribute("href")).toBe("#/argus/ratings");
  });

  it("shows the list for no path", async () => {
    setup();
    vi.spyOn(api, "listRatings").mockResolvedValue([]);
    renderRoute([]);
    expect(await screen.findByText("No rating yet.")).toBeTruthy();
  });
});

describe("Boards builder: building", () => {
  it("starts with the name typed on the list, an empty board and the reason Save is off (AC-34, AC-41)", async () => {
    setup();
    setPendingRatingName("Water risk");
    renderRoute(["new"]);
    await screen.findByRole("complementary", { name: "Building blocks" });
    expect((screen.getByLabelText("Rating name") as HTMLInputElement).value).toBe("Water risk");
    expect(screen.getByText("Drag a field onto a theme to add the first metric.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Save draft" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Drop a field here.")).toBeTruthy();
  });

  it("filters the palette by name or field id and says when nothing matches (AC-35)", async () => {
    setup();
    renderRoute(["new"]);
    const palette = await screen.findByRole("complementary", { name: "Building blocks" });
    expect(within(palette).getAllByRole("group").map((g) => g.getAttribute("aria-label"))).toEqual(["Yes / no", "Percentages", "Numbers and amounts", "Lists"]);
    fireEvent.change(screen.getByLabelText("Search fields"), { target: { value: "sbti" } });
    expect(within(palette).getAllByRole("group").map((g) => g.getAttribute("aria-label"))).toEqual(["Lists"]);
    fireEvent.change(screen.getByLabelText("Search fields"), { target: { value: "f_num" } });
    expect(within(palette).getByText("Scope 1+2 intensity")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search fields"), { target: { value: "zzz" } });
    expect(within(palette).getByText(/No field matches/)).toBeTruthy();
  });

  it("adds a yes/no field with its Add to… menu: a card, a live result and the followed company (AC-36, AC-46)", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Net-zero target");
    expect(within(screen.getByRole("group", { name: "Theme Theme 1" })).getByText("Net-zero target")).toBeTruthy();
    const result = await screen.findByRole("complementary", { name: "Live result" });
    await within(result).findByText("Ørsted");
    expect(within(result).getAllByRole("button", { pressed: true })[0].textContent).toContain("Ørsted");
    fireEvent.click(within(result).getByRole("button", { name: /Enel/ }));
    expect(within(result).getByRole("button", { name: /Enel/ }).getAttribute("aria-pressed")).toBe("true");
  });

  it("takes a field dropped onto a theme, a new theme and a new pillar (AC-37, AC-38)", async () => {
    setup();
    renderRoute(["new"]);
    await screen.findByRole("complementary", { name: "Building blocks" });
    drag(chip("Net-zero target"), screen.getByRole("group", { name: "Theme Theme 1" }));
    expect(within(screen.getByRole("group", { name: "Theme Theme 1" })).getByText("Net-zero target")).toBeTruthy();
    drag(chip("SBTi status"), screen.getByText(/\+ theme/));
    expect(themes()).toHaveLength(2);
    drag(chip("Scope 1+2 intensity"), screen.getByText(/\+ pillar/));
    expect(screen.getAllByRole("region", { name: /^Pillar / })).toHaveLength(2);
    expect(screen.getByRole("group", { name: "Pillar weights" })).toBeTruthy();
    // a field that is on the board has no Add to… menu any more
    expect(screen.queryByLabelText("Add Net-zero target to…")).toBeNull();
  });

  it("moves a card by menu, takes it out with Remove, and drops a dragged card in the bin (AC-39)", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Net-zero target");
    await addVia("SBTi status");
    pick("Move Net-zero target to…", "New theme in Pillar 1");
    expect(themes()).toHaveLength(2);
    const card = screen.getByText("Net-zero target", { selector: ".rb-mcard-name" }).closest(".rb-mcard") as HTMLElement;
    expect(screen.queryByText("Drop here to remove")).toBeNull();
    fireEvent.dragStart(card, { dataTransfer: dt });
    const bin = await screen.findByText("Drop here to remove");
    fireEvent.dragOver(bin, { dataTransfer: dt });
    fireEvent.drop(bin, { dataTransfer: dt });
    expect(screen.queryByText("Net-zero target", { selector: ".rb-mcard-name" })).toBeNull();
    expect(screen.queryByText("Drop here to remove")).toBeNull();
    pick("Move SBTi status to…", "Remove");
    expect(screen.queryByText("SBTi status", { selector: ".rb-mcard-name" })).toBeNull();
  });

  it("keeps each level at 100 in whole numbers: a divider moves with the arrow keys (AC-40)", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Net-zero target");
    pick("Add SBTi status to…", "New pillar");
    const divider = "Weight between Pillar 1 and Pillar 2";
    expect(now(divider)).toBe("80");
    fireEvent.keyDown(screen.getByRole("slider", { name: divider }), { key: "ArrowLeft" });
    expect(now(divider)).toBe("79");
    fireEvent.keyDown(screen.getByRole("slider", { name: divider }), { key: "ArrowRight", shiftKey: true });
    expect(now(divider)).toBe("89");
    fireEvent.keyDown(screen.getByRole("slider", { name: divider }), { key: "a" });
    expect(now(divider)).toBe("89");
  });

  it("drags a weight number with the pointer, as one undo step", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Net-zero target");
    const label = "Weight of Net-zero target";
    expect(now(label)).toBe("1");
    const scrub = screen.getByRole("slider", { name: label });
    fireEvent.pointerDown(scrub, { clientX: 100, button: 0, pointerId: 1 });
    fireEvent.pointerMove(scrub, { clientX: 130, pointerId: 1 });
    fireEvent.pointerMove(scrub, { clientX: 140, pointerId: 1 });
    expect(now(label)).toBe("5");
    fireEvent.pointerUp(scrub);
    fireEvent.pointerMove(scrub, { clientX: 300 });
    expect(now(label)).toBe("5");
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(now(label)).toBe("1");
  });

  it("renames pillars and themes and switches how they combine", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Net-zero target");
    const nameBox = screen.getByLabelText("Theme name");
    fireEvent.change(nameBox, { target: { value: "Targets" } });
    fireEvent.blur(nameBox);
    expect(screen.getByRole("group", { name: "Theme Targets" })).toBeTruthy();
    const pillarBox = screen.getByLabelText("Pillar name");
    fireEvent.change(pillarBox, { target: { value: "Strategy" } });
    fireEvent.keyDown(pillarBox, { key: "Enter" });
    fireEvent.blur(pillarBox);
    expect(screen.getByRole("region", { name: "Pillar Strategy" })).toBeTruthy();
    const metrics = screen.getByRole("group", { name: "Targets: how metrics combine" });
    fireEvent.click(within(metrics).getByRole("button", { name: "staircase" }));
    expect(within(screen.getByRole("group", { name: "Targets: how metrics combine" })).getByRole("button", { name: "staircase" }).getAttribute("aria-pressed")).toBe("true");
    const themes = screen.getByRole("group", { name: "Strategy: how themes combine" });
    fireEvent.click(within(themes).getByRole("button", { name: "weakest" }));
    expect(within(screen.getByRole("group", { name: "Strategy: how themes combine" })).getByRole("button", { name: "weakest" }).getAttribute("aria-pressed")).toBe("true");
    // an unchanged name is not a change
    fireEvent.blur(screen.getByLabelText("Pillar name"));
    expect(screen.getByRole("region", { name: "Pillar Strategy" })).toBeTruthy();
  });
});

describe("Boards builder: thresholds", () => {
  async function withPercentage() {
    setup();
    renderRoute(["new"]);
    await addVia("Green CapEx share");
    return screen.findByRole("region", { name: "Metric Green CapEx share" });
  }

  it("has no threshold of its own: says so, keeps Save off and shows no result (AC-41, AC-73)", async () => {
    const detail = await withPercentage();
    await within(detail).findByText("Click the strip where a threshold should go. The system never invents one.");
    expect(screen.getByText(/Set thresholds for Green CapEx share/)).toBeTruthy();
    expect(screen.getByText("A numeric metric still needs a threshold.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Save draft" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Review & ratify" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: /Enel/ })).toBeNull();
  });

  it("adds a threshold where the strip is clicked, and the board then has a result (AC-42)", async () => {
    const detail = await withPercentage();
    await within(detail).findByText(/Click the strip/);
    fireEvent.click(detail.querySelector(".rb-strip") as HTMLElement);
    const threshold = await within(detail).findByRole("slider", { name: "Threshold 1" });
    expect(Number(threshold.getAttribute("aria-valuenow"))).toBeGreaterThan(0);
    expect(within(detail).getByText(/Drag a threshold/)).toBeTruthy();
    await screen.findByRole("button", { name: /Enel/ });
    expect((screen.getByRole("button", { name: "Save draft" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("moves a threshold by arrow keys in whole steps, changes its points, removes it (AC-49)", async () => {
    const detail = await withPercentage();
    await within(detail).findByText(/Click the strip/);
    fireEvent.click(within(detail).getByRole("button", { name: "Add threshold" }));
    const first = Number((await within(detail).findByRole("slider", { name: "Threshold 1" })).getAttribute("aria-valuenow"));
    fireEvent.keyDown(within(detail).getByRole("slider", { name: "Threshold 1" }), { key: "ArrowRight" });
    expect(Number(within(detail).getByRole("slider", { name: "Threshold 1" }).getAttribute("aria-valuenow"))).toBe(first + 1);
    fireEvent.keyDown(within(detail).getByRole("slider", { name: "Threshold 1" }), { key: "ArrowLeft", shiftKey: true });
    expect(Number(within(detail).getByRole("slider", { name: "Threshold 1" }).getAttribute("aria-valuenow"))).toBe(first - 9);
    const before = Number(within(detail).getByRole("slider", { name: "Points at threshold 1" }).getAttribute("aria-valuenow"));
    fireEvent.keyDown(within(detail).getByRole("slider", { name: "Points at threshold 1" }), { key: "ArrowUp" });
    expect(Number(within(detail).getByRole("slider", { name: "Points at threshold 1" }).getAttribute("aria-valuenow"))).toBe(before + 1);
    fireEvent.click(within(detail).getByRole("button", { name: "Add threshold" }));
    expect(within(detail).getAllByRole("slider", { name: /^Threshold \d$/ })).toHaveLength(2);
    fireEvent.click(within(detail).getByRole("button", { name: "Remove threshold 1" }));
    expect(within(detail).getAllByRole("slider", { name: /^Threshold \d$/ })).toHaveLength(1);
  });

  it("flips which direction is better, switches to rank and back, and sets the missing-value policy", async () => {
    const detail = await withPercentage();
    await within(detail).findByText(/Click the strip/);
    fireEvent.click(within(detail).getByRole("button", { name: "Add threshold" }));
    await within(detail).findByRole("slider", { name: "Threshold 1" });
    fireEvent.click(within(detail).getByRole("button", { name: "lower is better" }));
    expect(within(detail).getByRole("button", { name: "lower is better" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(within(detail).getByRole("button", { name: "Rank among companies" }));
    expect(within(detail).getByText(/Points = rank among the companies/)).toBeTruthy();
    fireEvent.click(within(detail).getByRole("button", { name: "lower is better" }));
    expect(within(detail).getByRole("button", { name: "lower is better" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(within(detail).getByRole("button", { name: "higher is better" }));
    fireEvent.change(within(detail).getByLabelText("Missing value"), { target: { value: "score_0" } });
    expect((within(detail).getByLabelText("Missing value") as HTMLSelectElement).value).toBe("score_0");
    fireEvent.click(within(detail).getByRole("button", { name: "Thresholds" }));
    expect(within(detail).getByText(/Click the strip|Loading/)).toBeTruthy();
  });

  it("shows a list metric as buckets with the companies in them; its points move", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("SBTi status");
    const detail = await screen.findByRole("region", { name: "Metric SBTi status" });
    await within(detail).findByText("Ørsted", { selector: ".rb-cdot" });
    const before = Number(within(detail).getByRole("slider", { name: "Points for validated" }).getAttribute("aria-valuenow"));
    fireEvent.keyDown(within(detail).getByRole("slider", { name: "Points for validated" }), { key: "ArrowUp" });
    expect(Number(within(detail).getByRole("slider", { name: "Points for validated" }).getAttribute("aria-valuenow"))).toBe(before + 1);
    expect(within(detail).getByText(/No value: BASF/)).toBeTruthy();
  });

  it("shows a yes/no metric with its two buckets, and a card opens and closes its detail", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Net-zero target");
    const detail = await screen.findByRole("region", { name: "Metric Net-zero target" });
    await within(detail).findByText("Ørsted", { selector: ".rb-cdot" });
    expect(within(detail).getAllByText(/→/)).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: /Net-zero target/ }));
    expect(screen.queryByRole("region", { name: "Metric Net-zero target" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Net-zero target/ }));
    expect(screen.getByRole("region", { name: "Metric Net-zero target" })).toBeTruthy();
  });

  it("fits the strip to the values when they are far from 0, as for years", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Target year");
    const detail = await screen.findByRole("region", { name: "Metric Target year" });
    await within(detail).findByText(/Click the strip/);
    const axis = detail.querySelector(".rb-axis")!;
    expect(Number(axis.children[0].textContent)).toBeGreaterThan(1900);
    expect(Number(axis.children[2].textContent)).toBeGreaterThan(2050);
  });

  it("names the unit of a number field on its strip", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Scope 1+2 intensity");
    const detail = await screen.findByRole("region", { name: "Metric Scope 1+2 intensity" });
    expect(within(detail).getByText(/Scope 1\+2 intensity \(t\/m€\)/)).toBeTruthy();
  });
});

describe("Boards builder: rules, bands, undo", () => {
  it("adds a cap rule from the Add rule menu, fills it and counts the companies it hit (AC-44, AC-76)", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Net-zero target");
    await screen.findByRole("button", { name: /Enel/ });
    fireEvent.click(screen.getByRole("button", { name: "Add rule" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Cap" }));
    const rule = screen.getByRole("group", { name: "Cap rule 1" });
    expect(screen.getByText("A rule still needs its field and value.")).toBeTruthy();
    fireEvent.change(within(rule).getByLabelText("Choose field"), { target: { value: "f_bool" } });
    fireEvent.change(within(rule).getByLabelText("At most band"), { target: { value: "A" } });
    await waitFor(() => expect(within(screen.getByRole("group", { name: "Cap rule 1" })).getByText("1 company hit")).toBeTruthy());
    fireEvent.change(within(rule).getByLabelText("Rule value"), { target: { value: "true" } });
    fireEvent.click(within(rule).getByRole("button", { name: "Remove" }));
    expect(screen.queryByRole("group", { name: "Cap rule 1" })).toBeNull();
  });

  it("builds notch rules on a list and a number field, and takes blocks and fields dropped on the lane (AC-44)", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Net-zero target");
    fireEvent.click(screen.getByRole("button", { name: "Add rule" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Notch" }));
    const rule = () => screen.getByRole("group", { name: "Notch rule 1" });
    fireEvent.change(within(rule()).getByLabelText("Choose field"), { target: { value: "f_enum" } });
    fireEvent.change(within(rule()).getByLabelText("Rule value"), { target: { value: "committed" } });
    fireEvent.change(within(rule()).getByLabelText("Bands down"), { target: { value: "2" } });
    expect(within(rule()).getByText(/bands/)).toBeTruthy();
    fireEvent.change(within(rule()).getByLabelText("Choose field"), { target: { value: "f_num" } });
    fireEvent.change(within(rule()).getByLabelText("Rule comparison"), { target: { value: ">" } });
    fireEvent.change(within(rule()).getByLabelText("Rule value"), { target: { value: "5" } });
    expect((within(rule()).getByLabelText("Rule value") as HTMLInputElement).value).toBe("5");
    fireEvent.change(within(rule()).getByLabelText("Rule value"), { target: { value: "" } });
    expect((within(rule()).getByLabelText("Rule value") as HTMLInputElement).value).toBe("");
    const lane = screen.getByText(/Drop a rule block here/);
    drag(screen.getByText(/Cap · at most a band/), lane);
    drag(screen.getByText(/Notch · down n bands/), lane);
    drag(chip("Net-zero target"), lane);
    expect(screen.getAllByRole("group", { name: /rule \d$/ })).toHaveLength(4);
    // a field dropped into a rule's slot fills it
    const slot = within(screen.getByRole("group", { name: "Cap rule 2" })).getByLabelText("Choose field").parentElement!;
    drag(chip("SBTi status"), slot);
    expect((within(screen.getByRole("group", { name: "Cap rule 2" })).getByLabelText("Choose field") as HTMLSelectElement).value).toBe("f_enum");
    // a rule's grip dropped on the bin takes it out
    fireEvent.dragStart(within(screen.getByRole("group", { name: "Notch rule 3" })).getByText("⋮⋮"), { dataTransfer: dt });
    const bin = await screen.findByText("Drop here to remove");
    fireEvent.drop(bin, { dataTransfer: dt });
    expect(screen.getAllByRole("group", { name: /rule \d$/ })).toHaveLength(3);
  });

  it("moves a band boundary with the keyboard (AC-45)", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Net-zero target");
    const label = "Minimum score for AA";
    expect(now(label)).toBe("70");
    fireEvent.keyDown(screen.getByRole("slider", { name: label }), { key: "ArrowLeft", shiftKey: true });
    expect(now(label)).toBe("60");
    for (let i = 0; i < 3; i++) fireEvent.keyDown(screen.getByRole("slider", { name: label }), { key: "ArrowDown", shiftKey: true });
    expect(now(label)).toBe("56"); // never below the boundary under it
  });

  it("says who the last change moved, and undoes it with the button and with Ctrl+Z (AC-46, AC-47)", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Net-zero target");
    await screen.findByRole("button", { name: /Enel/ });
    expect(screen.getByText("Change something and see who moves.")).toBeTruthy();
    await addVia("SBTi status");
    expect(await screen.findByText(/Last change moved 1: Enel A → AA/)).toBeTruthy();
    expect(screen.getByLabelText("moved up")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(screen.queryByText("SBTi status", { selector: ".rb-mcard-name" })).toBeNull();
    await addVia("SBTi status");
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    expect(screen.queryByText("SBTi status", { selector: ".rb-mcard-name" })).toBeNull();
    // inside a text box it is the box's own undo; other keys do nothing
    await addVia("SBTi status");
    fireEvent.keyDown(screen.getByLabelText("Search fields"), { key: "z", ctrlKey: true });
    fireEvent.keyDown(window, { key: "z", ctrlKey: true, shiftKey: true });
    fireEvent.keyDown(window, { key: "q", ctrlKey: true });
    fireEvent.keyDown(window, { key: "z" });
    expect(screen.getByText("SBTi status", { selector: ".rb-mcard-name" })).toBeTruthy();
  });

  it("says no company moved when the last change changes no letter", async () => {
    setup();
    renderRoute(["new"]);
    await addVia("Net-zero target");
    await screen.findByRole("button", { name: /Enel/ });
    fireEvent.keyDown(screen.getByRole("slider", { name: "Weight of Net-zero target" }), { key: "ArrowUp" });
    expect(await screen.findByText("Last change moved no company.")).toBeTruthy();
  });

  it("shows the preview's error", async () => {
    setup();
    vi.spyOn(api, "previewRating").mockRejectedValue(new Error("preview broke"));
    renderRoute(["new"]);
    await addVia("Net-zero target");
    expect((await screen.findByText(/preview broke/)).closest("[role=alert]")).toBeTruthy();
  });
});

describe("Boards builder: saving and versions", () => {
  it("creates the rating on Save draft and moves to its first version (AC-70)", async () => {
    setup();
    const create = vi.spyOn(api, "createRating").mockResolvedValue(rating("draft"));
    vi.spyOn(api, "listRatings").mockResolvedValue([]);
    setPendingRatingName("Climate credibility");
    renderRoute(["new"]);
    await addVia("Net-zero target");
    await screen.findByRole("button", { name: /Enel/ });
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create.mock.calls[0][0]).toBe("Climate credibility");
    expect(JSON.stringify(create.mock.calls[0][1])).toContain("f_bool");
    await waitFor(() => expect(window.location.hash).toBe("#/argus/ratings/rt_1/v/1"));
    expect(pendingRatingName()).toBe("Untitled rating");
  });

  it("shows why saving failed and keeps the board", async () => {
    setup();
    vi.spyOn(api, "createRating").mockRejectedValue(new Error("422 no good"));
    renderRoute(["new"]);
    await addVia("Net-zero target");
    await screen.findByRole("button", { name: /Enel/ });
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    expect((await screen.findByRole("alert")).textContent).toContain("no good");
    expect(screen.getByText("Net-zero target", { selector: ".rb-mcard-name" })).toBeTruthy();
  });

  it("saves a stored draft in place and reads Saved when nothing is left to save", async () => {
    setup();
    vi.spyOn(api, "getRating").mockResolvedValue(rating("draft"));
    const save = vi.spyOn(api, "saveRatingVersion").mockResolvedValue(rating("draft").versions[0]);
    renderRoute(["rt_1", "v", "1"]);
    await screen.findByRole("complementary", { name: "Building blocks" });
    expect(screen.getByText("v1", { selector: ".rb-pill" })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Saved" }) as HTMLButtonElement).disabled).toBe(true);
    await addVia("SBTi status");
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
    expect(save.mock.calls[0].slice(0, 3)).toEqual(["rt_1", 1, "Climate credibility"]);
    await waitFor(() => expect(screen.getByRole("button", { name: "Saved" })).toBeTruthy());
  });

  it("goes straight to approval from Review & ratify when nothing changed", async () => {
    setup();
    vi.spyOn(api, "getRating").mockResolvedValue(rating("draft"));
    const save = vi.spyOn(api, "saveRatingVersion").mockResolvedValue(rating("draft").versions[0]);
    renderRoute(["rt_1", "v", "1"]);
    await screen.findByRole("complementary", { name: "Building blocks" });
    fireEvent.click(screen.getByRole("button", { name: "Review & ratify" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/ratings/rt_1/v/1/approve"));
    expect(save).not.toHaveBeenCalled();
  });

  it("saves first, then goes to approval, when the board changed", async () => {
    setup();
    vi.spyOn(api, "getRating").mockResolvedValue(rating("draft"));
    const save = vi.spyOn(api, "saveRatingVersion").mockResolvedValue(rating("draft").versions[0]);
    renderRoute(["rt_1", "v", "1"]);
    await addVia("SBTi status");
    fireEvent.click(screen.getByRole("button", { name: "Review & ratify" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/ratings/rt_1/v/1/approve"));
    expect(save).toHaveBeenCalledTimes(1);
  });

  it("stays on the board when ratify's save fails", async () => {
    setup();
    vi.spyOn(api, "getRating").mockResolvedValue(rating("draft"));
    vi.spyOn(api, "saveRatingVersion").mockRejectedValue(new Error("nope"));
    renderRoute(["rt_1", "v", "1"]);
    await addVia("SBTi status");
    fireEvent.click(screen.getByRole("button", { name: "Review & ratify" }));
    expect((await screen.findByRole("alert")).textContent).toContain("nope");
    expect(window.location.hash).toBe("#/argus/ratings");
  });

  it("downloads the results as CSV, and shows when it cannot (AC-71)", async () => {
    setup();
    vi.spyOn(api, "getRating").mockResolvedValue(rating("draft"));
    const csv = vi.spyOn(api, "downloadRatingCsv").mockResolvedValueOnce(undefined as never).mockRejectedValueOnce(new Error("no csv"));
    renderRoute(["rt_1", "v", "1"]);
    await screen.findByRole("complementary", { name: "Building blocks" });
    fireEvent.click(screen.getByRole("button", { name: "CSV" }));
    expect(csv).toHaveBeenCalledWith("rt_1", 1);
    fireEvent.click(screen.getByRole("button", { name: "CSV" }));
    expect((await screen.findByRole("alert")).textContent).toContain("no csv");
  });

  it("opens a ratified version read-only and starts a new version (AC-69, AC-62)", async () => {
    setup();
    vi.spyOn(api, "getRating").mockResolvedValue(rating("ratified"));
    const next = vi.spyOn(api, "newRatingVersion").mockResolvedValue({ ...rating("draft").versions[0], version: 2 });
    renderRoute(["rt_1", "v", "1"]);
    await screen.findByRole("complementary", { name: "Building blocks" });
    expect(screen.getByText(/ratified and read-only/)).toBeTruthy();
    expect(screen.getByText("Ratified", { selector: ".rb-pill" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Save draft" })).toBeNull();
    expect(screen.queryByLabelText("Add SBTi status to…")).toBeNull();
    expect((screen.getByLabelText("Rating name") as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "New version" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/ratings/rt_1/v/2"));
    expect(next).toHaveBeenCalledWith("rt_1");
  });

  it("shows why a new version could not be made", async () => {
    setup();
    vi.spyOn(api, "getRating").mockResolvedValue(rating("ratified"));
    vi.spyOn(api, "newRatingVersion").mockRejectedValue(new Error("a draft exists"));
    renderRoute(["rt_1", "v", "1"]);
    await screen.findByRole("complementary", { name: "Building blocks" });
    fireEvent.click(screen.getByRole("button", { name: "New version" }));
    expect((await screen.findByRole("alert")).textContent).toContain("a draft exists");
  });

  it("lets a viewer look but not change a draft (AC-77)", async () => {
    setup("viewer");
    vi.spyOn(api, "getRating").mockResolvedValue(rating("draft"));
    renderRoute(["rt_1", "v", "1"]);
    await screen.findByRole("complementary", { name: "Building blocks" });
    expect(screen.getByText("You can look at this rating but not change it.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Review & ratify" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Add rule" })).toBeNull();
    expect(screen.queryByLabelText("Move Net-zero target to…")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Net-zero target/ }));
    expect(await screen.findByRole("region", { name: "Metric Net-zero target" })).toBeTruthy();
  });

  it("gives a viewer a ratified version without New version", async () => {
    setup("viewer");
    vi.spyOn(api, "getRating").mockResolvedValue(rating("ratified"));
    renderRoute(["rt_1", "v", "1"]);
    await screen.findByRole("complementary", { name: "Building blocks" });
    expect(screen.queryByRole("button", { name: "New version" })).toBeNull();
  });

  it("opens a stored version with rules and a custom scale", async () => {
    setup();
    const def = format2({
      rules: [{ type: "cap", field_id: "f_bool", op: "=", value: false, at_most: "BB" }, { type: "notch", field_id: "f_num", op: ">", value: 5, bands: 2 }],
      rating_scale: { bands: [{ letter: "Hi", min: 50, stewardiq_grade: "A" }, { letter: "Lo", min: null, stewardiq_grade: "E" }] },
    });
    vi.spyOn(api, "getRating").mockResolvedValue(rating("draft", def));
    renderRoute(["rt_1", "v", "1"]);
    await screen.findByRole("group", { name: "Cap rule 1" });
    expect(screen.getByRole("group", { name: "Notch rule 2" })).toBeTruthy();
    expect(now("Minimum score for Hi")).toBe("50");
  });
});

describe("Boards builder: other saved states", () => {
  it("shows the older single-level format as a notice with its CSV (AC-72)", async () => {
    setup();
    vi.spyOn(api, "getRating").mockResolvedValue(rating("draft", { groups: [], rating_scale: "7_band" }));
    const csv = vi.spyOn(api, "downloadRatingCsv").mockResolvedValue(undefined as never);
    renderRoute(["rt_1", "v", "1"]);
    expect(await screen.findByText(/older single-level format/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "CSV" }));
    expect(csv).toHaveBeenCalledWith("rt_1", 1);
  });

  it("says when the version does not exist", async () => {
    setup();
    vi.spyOn(api, "getRating").mockResolvedValue(rating("draft"));
    renderRoute(["rt_1", "v", "7"]);
    expect((await screen.findByRole("alert")).textContent).toContain("no version 7");
  });

  it("says when the rating cannot be loaded, with a way back, and shows Loading before", async () => {
    setup();
    vi.spyOn(api, "getRating").mockRejectedValue(new Error("gone"));
    renderRoute(["rt_1", "v", "1"]);
    expect(screen.getByRole("status").textContent).toBe("Loading…");
    expect((await screen.findByRole("alert")).textContent).toContain("gone");
    expect(screen.getByRole("link", { name: "Back to Ratings" })).toBeTruthy();
  });
});
