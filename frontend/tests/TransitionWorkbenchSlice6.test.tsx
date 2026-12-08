// Transition Intel workbench, slice 6: Scorecard Builder, Assessments & Rankings and Extraction Schemas against a
// stubbed API, plus the pure helpers in lib/transitionScorecard.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import {
  contributions, distribution, parseBands, parseMap, schemaErrors, templateDefinition, weightError,
  type Definition, type StudioSchema,
} from "../src/lib/transitionScorecard";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const INDICATORS = [
  { id: "tp_a_ambition_4", identifier: "A_ambition_4", category: "target", classification: "walk", data_type: "boolean", status: "bundled", has_bundled: true },
  { id: "tp_g_1", identifier: "G_1", category: "governance", classification: "talk", data_type: "boolean", status: "bundled", has_bundled: true },
];
const DEF: Definition = {
  groups: [
    { id: "G1", weight: 60, normalisation: "pct_of_max", cap: null, indicators: [{ id: "tp_a_ambition_4", weight: 1, missing_policy: "score_0", rule: { type: "yes_no" } }] },
    { id: "G2", weight: 40, normalisation: "pct_of_max", cap: null, indicators: [{ id: "tp_g_1", weight: 1, missing_policy: "score_0", rule: { type: "yes_no" } }] },
  ],
  rating_scale: "7_band",
  gates: { redline_cap: true, flag_penalty: true, divergence_tag: true, provisional: true },
};
const result = (composite: number, letter: string, grade: string) => ({
  groups: { G1: { score: composite, indicators: { tp_a_ambition_4: { output: 1 } } }, G2: { score: composite, indicators: { tp_g_1: { output: null } } } },
  composite, letter_rating: letter, stewardiq_grade: grade, tags: [], provisional: false,
});
const company = (ref: string, name: string, rank: number, composite: number, letter: string, over: Record<string, unknown> = {}) => ({
  ...result(composite, letter, "B"), rank, issuer_ref: ref, company: name, sector: "Power & Utilities", abatement_on_l_or_m_tech_pct: 60,
  coverage_pct: 80, override_status: null, computed_letter_rating: letter, overrides: [], levers: [], ...over,
});

let role = "analyst";
let scorecards: unknown[];
let assessments: unknown[];
let assessment: Record<string, unknown>;
const bodies: Record<string, unknown> = {};
const calls: string[] = [];

function renderAt(path: string) {
  setToken(`t_${role}_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <AppEntry />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  role = "analyst";
  scorecards = [];
  assessments = [];
  calls.length = 0;
  for (const k of Object.keys(bodies)) delete bodies[k];
  assessment = {
    assessment_id: "asm_1", scorecard_id: "sc_1", scorecard_version: 1, created_at: "2026-11-29T10:00:00", created_by: "analyst1",
    groups: ["G1", "G2"], definition: DEF,
    companies: [company("iss_g", "Gamma", 1, 90, "AAA"), company("iss_a", "Alpha SA", 2, 70, "AA"), company("iss_b", "Beta AG", 3, 70, "AA", {
      override_status: "proposed", overrides: [{ override_id: "ovr_1", issuer_ref: "iss_b", letter_rating: "BBB", rationale: "Weak delivery", evidence_url: null, status: "proposed", proposed_by: "analyst1", ratified_by: null }],
    })],
  };
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.open = true; };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.open = false; };
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input);
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    const text = input instanceof Request ? await input.clone().text() : init?.body ? String(init.body) : "";
    const body = text ? JSON.parse(text) : null;
    calls.push(`${method} ${u.replace(/^https?:\/\/[^/]+/, "")}`);
    if (u.includes("/api/me")) return json({ user_id: role + "1", name: role, role });
    if (u.includes("/api/waiting")) return json({ total: 0, by_type: {} });
    if (u.includes("/api/runs")) return json({ runs: [] });
    if (u.endsWith("/indicators")) return json(INDICATORS);
    if (u.endsWith("/analysis")) return json({ tiles: {}, sectors: [], companies: [{ issuer_ref: "iss_g", company: "Gamma" }, { issuer_ref: "iss_a", company: "Alpha SA" }] });
    if (u.endsWith("/detail")) return json({ issuer_ref: u.includes("iss_g") ? "iss_g" : "iss_a", walk_talk_indicators: [{ id: "tp_a_ambition_4", answer: true }, { id: "tp_g_1", answer: null }] });
    if (u.endsWith("/scorecards/preview")) {
      bodies.preview = body;
      return json({ companies: { iss_g: result(90, "AAA", "A"), iss_a: result(70, "AA", "B") } });
    }
    if (u.endsWith("/scorecards") && method === "POST") {
      bodies.create = body;
      scorecards = [{ scorecard_id: "sc_1", name: body.name, version: 1, status: "draft", versions: [{ version: 1, status: "draft", definition: body.scorecard, created_by: "analyst1", ratified_by: null }] }];
      return json(scorecards[0], 201);
    }
    if (u.endsWith("/scorecards")) return json(scorecards);
    if (u.endsWith("/versions/1/ratify")) {
      if (role !== "approver") return json({ detail: "Requires role 'approver' or higher" }, 403);
      const sc = scorecards[0] as { versions: { status: string }[]; status: string };
      sc.versions[0].status = "ratified";
      sc.status = "ratified";
      return json({ ...sc.versions[0], version: 1 });
    }
    if (u.endsWith("/scorecards/sc_1/versions") && method === "POST") {
      bodies.newVersion = body;
      const sc = scorecards[0] as { versions: unknown[]; version: number; status: string };
      const v = { version: 2, status: "draft", definition: body.scorecard, created_by: "analyst1", ratified_by: null };
      sc.versions.push(v);
      sc.version = 2;
      sc.status = "draft";
      return json(v, 201);
    }
    if (u.endsWith("/assessments") && method === "POST") {
      if (!scorecards.length) return json({ detail: "no ratified scorecard" }, 409);
      assessments = [{ assessment_id: "asm_1", scorecard_id: "sc_1", scorecard_version: 1, created_at: "2026-11-29T10:00:00" }];
      return json(assessment, 201);
    }
    if (u.endsWith("/assessments")) return json(assessments);
    if (u.endsWith("/overrides/ovr_1/ratify")) return json({ detail: "four-eyes: the proposer cannot ratify their own override" }, 403);
    if (u.endsWith("/overrides")) { bodies.override = body; return json({ override_id: "ovr_2", status: "proposed" }, 201); }
    if (u.endsWith("/handoff/stewardship-grades")) return json({ handoff_id: "hof_1", grades: {} }, 201);
    if (u.endsWith("/handoff/stewardship-programme")) { bodies.programme = body; return json({ handoff_id: "hof_2", asks: { iss_b: ["a", "b", "c"] } }, 201); }
    if (u.endsWith("/assessments/asm_1")) return json(assessment);
    if (u.endsWith("/schemas/compose")) {
      return json({ schema_id: "sch_ti_climate_transition", name: "Transition Intel: Climate", description: "", version: 1, release_flag: false, fields: [
        { field_id: "tp_a_ambition_4", name: "A_ambition_4", description: "Net zero?", data_type: "boolean", required: false, extraction_instructions: "", seed_keywords: [], source_doc_types: [], xbrl_tags: [], auto_accept_min: 0.9, high_risk: true, rules: [] },
        { field_id: "tc_capex", name: "Capex", description: "Low-carbon capex", data_type: "percentage", required: false, extraction_instructions: "", seed_keywords: [], source_doc_types: [], xbrl_tags: [], auto_accept_min: 0.9, high_risk: false, rules: [] },
      ] });
    }
    if (u.endsWith("/api/extraction/schemas") && method === "POST") { bodies.registry = body; return json({ ...body, version: 2 }); }
    if (u.endsWith("/schemas/publish-preset")) { bodies.publish = body; return json({ preset_id: body.schema_id, registry_version: 3, schema: body }, 201); }
    if (u.endsWith("/api/argus/flows") && method === "POST") return json({ flow_id: "flw_9" }, 201);
    if (u.endsWith("/api/argus/flows/flw_9") && method === "PATCH") { bodies.flow = body; return json({ flow_id: "flw_9" }); }
    return json([]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("Scorecard Builder", () => {
  it("starts from the template, saves a draft, and the trace shows the previewed letter", async () => {
    renderAt("/transition/scorecard");
    expect(await screen.findByText("✎ Unsaved template")).toBeTruthy();
    expect(screen.getAllByLabelText("Indicator id").map((i) => (i as HTMLInputElement).value)).toEqual(["tp_a_ambition_4", "tp_g_1"]);
    expect(await screen.findByTestId("trace-letter")).toHaveProperty("textContent", "AAA");
    expect((bodies.preview as { values: Record<string, unknown> }).values).toEqual({ iss_g: { tp_a_ambition_4: true }, iss_a: { tp_a_ambition_4: true } });
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    expect(await screen.findByText("Saved as version 1 (✎ draft).")).toBeTruthy();
    expect((bodies.create as { scorecard: Definition }).scorecard.groups.map((g) => g.weight)).toEqual([50, 50]);
    expect(screen.queryByRole("button", { name: /Ratify/ })).toBeNull(); // analysts do not ratify
  });

  it("blocks saving while group weights do not sum to 100", async () => {
    renderAt("/transition/scorecard");
    await screen.findByText("✎ Unsaved template");
    fireEvent.change(screen.getAllByLabelText("Weight %")[0], { target: { value: "70" } });
    expect(screen.getByText("group weights sum to 120, must be 100")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Save draft" })).toHaveProperty("disabled", true);
  });

  it("lets an approver ratify, and a change to a ratified version saves as the next draft", async () => {
    role = "approver";
    scorecards = [{ scorecard_id: "sc_1", name: "House", version: 1, status: "draft", versions: [{ version: 1, status: "draft", definition: DEF, created_by: "analyst1", ratified_by: null }] }];
    renderAt("/transition/scorecard");
    fireEvent.click(await screen.findByRole("button", { name: "Ratify v1" }));
    expect(await screen.findByText(/Version 1 ratified/)).toBeTruthy();
    fireEvent.change(screen.getAllByLabelText("Weight %")[0], { target: { value: "50" } });
    fireEvent.change(screen.getAllByLabelText("Weight %")[1], { target: { value: "50" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as v2 draft" }));
    expect(await screen.findByText("Version 1 is ratified, so the change is saved as version 2 (✎ draft).")).toBeTruthy();
    expect((bodies.newVersion as { scorecard: Definition }).scorecard.groups.map((g) => g.weight)).toEqual([50, 50]);
  });
  it("keeps each rule's text with its row when a group is removed, and keeps typed text as typed", async () => {
    const two: Definition = { ...DEF, groups: [
      { ...DEF.groups[0], indicators: [{ id: "x1", weight: 1, missing_policy: "score_0", rule: { type: "scale", bands: [{ op: ">=", value: 10, score: 1 }] } }] },
      { ...DEF.groups[1], indicators: [{ id: "x2", weight: 1, missing_policy: "score_0", rule: { type: "enum", map: { Pilot: 0.4 } } }] },
    ] };
    scorecards = [{ scorecard_id: "sc_1", name: "House", version: 1, status: "draft", versions: [{ version: 1, status: "draft", definition: two, created_by: "analyst1", ratified_by: null }] }];
    renderAt("/transition/scorecard");
    const scale = await screen.findByLabelText(/Scale bands/);
    fireEvent.change(scale, { target: { value: ">= 10 -> 2" } });
    expect((screen.getByLabelText(/Scale bands/) as HTMLTextAreaElement).value).toBe(">= 10 -> 2"); // not rewritten to →
    fireEvent.click(screen.getAllByRole("button", { name: "Remove group" })[0]);
    expect(screen.queryByLabelText(/Scale bands/)).toBeNull();
    expect((screen.getByLabelText(/Category scores/) as HTMLTextAreaElement).value).toBe("Pilot = 0.4");
    expect(screen.getAllByLabelText("Indicator id").map((i) => (i as HTMLInputElement).value)).toEqual(["x2"]);
  });
});

describe("Assessments & Rankings", () => {
  it("explains a run without a ratified scorecard", async () => {
    renderAt("/transition/assessments");
    fireEvent.click(await screen.findByRole("button", { name: "Run assessment" }));
    expect(await screen.findByText(/no ratified scorecard/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ratify a scorecard first →" }).getAttribute("href")).toBe("#/transition/scorecard");
  });

  it("ranks companies, publishes live ratings and pushes a cohort", async () => {
    assessments = [{ assessment_id: "asm_1", scorecard_id: "sc_1", scorecard_version: 1, created_at: "2026-11-29T10:00:00" }];
    renderAt("/transition/assessments");
    const table = await screen.findByRole("table");
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getAllByRole("cell")[0].textContent)).toEqual(["1", "2", "3"]);
    expect(within(rows[2]).getByText("✎ Override Proposed")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Publish Live Ratings → StewardIQ" }));
    expect(await screen.findByText(/Published 3 live ratings/)).toBeTruthy();
    expect(calls).toContain("POST /api/transition-projects/climate_transition/assessments/asm_1/handoff/stewardship-grades");
    const cohort = screen.getByRole("group", { name: "Cohort" });
    fireEvent.click(within(cohort).getByLabelText(/Beta AG/));
    fireEvent.click(screen.getByRole("button", { name: "Push Selected Cohort → StewardIQ Programme" }));
    expect(await screen.findByText(/with 3 engagement asks/)).toBeTruthy();
    expect(bodies.programme).toEqual({ issuer_ids: ["iss_b"], programme_name: "Transition laggards" });
  });

  it("proposes an override and shows the four-eyes refusal", async () => {
    role = "approver";
    assessments = [{ assessment_id: "asm_1", scorecard_id: "sc_1", scorecard_version: 1, created_at: null }];
    renderAt("/transition/assessments");
    fireEvent.click(await screen.findByRole("button", { name: "Beta AG" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Ratify" }));
    expect(await within(dialog).findByText("403: four-eyes: the proposer cannot ratify their own override")).toBeTruthy();
    fireEvent.change(within(dialog).getByLabelText("Letter rating"), { target: { value: "BBB" } });
    fireEvent.change(within(dialog).getByLabelText("Rationale (required)"), { target: { value: "Delivery lags" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Propose override" }));
    await waitFor(() => expect(bodies.override).toEqual({ issuer_ref: "iss_b", letter_rating: "BBB", rationale: "Delivery lags", evidence_url: null }));
  });
  it("shows the proposer no Ratify button and blocks an override that keeps the letter", async () => {
    role = "analyst";
    assessments = [{ assessment_id: "asm_1", scorecard_id: "sc_1", scorecard_version: 1, created_at: null }];
    renderAt("/transition/assessments");
    fireEvent.click(await screen.findByRole("button", { name: "Beta AG" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).queryByRole("button", { name: "Ratify" })).toBeNull();
    expect(within(dialog).getByText("Waiting for a second approver")).toBeTruthy();
    fireEvent.change(within(dialog).getByLabelText("Rationale (required)"), { target: { value: "x" } });
    const propose = within(dialog).getByRole("button", { name: "Propose override" });
    expect(propose).toHaveProperty("disabled", true); // no letter chosen yet
    const current = within(dialog).getByRole("option", { name: "AA" }) as HTMLOptionElement;
    expect(current.disabled).toBe(true);
    fireEvent.change(within(dialog).getByLabelText("Letter rating"), { target: { value: "A" } });
    expect(propose).toHaveProperty("disabled", false);
  });
});

describe("Extraction Schemas", () => {
  it("flags derived_rule on a number field inline and disables publishing", async () => {
    renderAt("/transition/schemas");
    fireEvent.click(await screen.findByRole("button", { name: "tc_capex" }));
    fireEvent.change(screen.getByLabelText("data_type"), { target: { value: "number" } });
    fireEvent.change(screen.getByLabelText("derived_rule"), { target: { value: "all_of" } });
    fireEvent.change(screen.getByLabelText("derived from (boolean field_ids)"), { target: { value: "tp_a_ambition_4" } });
    fireEvent.blur(screen.getByLabelText("derived from (boolean field_ids)"));
    expect(await screen.findAllByText("derived_rule needs a boolean field")).toHaveLength(2); // atop the field and under the derived_rule select
    for (const name of ["Publish as Argus Preset", "Save & Launch Argus Extraction Flow", "Save to Schema Registry"]) {
      expect(screen.getByRole("button", { name })).toHaveProperty("disabled", true);
    }
  });

  it("publishes and opens a new Argus flow on that schema", async () => {
    renderAt("/transition/schemas");
    const id = await screen.findByLabelText("schema_id");
    fireEvent.change(id, { target: { value: "sch_ti_custom_1" } });
    fireEvent.click(screen.getByRole("button", { name: "Save & Launch Argus Extraction Flow" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/flw_9/1"));
    expect((bodies.publish as StudioSchema).schema_id).toBe("sch_ti_custom_1");
    expect(bodies.flow).toEqual({ schema_choice: { kind: "schema", schema_id: "sch_ti_custom_1", version: 3, profile: null } });
  });
  it("keeps the edited field open while its field_id is renamed onto another id's prefix", async () => {
    renderAt("/transition/schemas");
    fireEvent.click(await screen.findByRole("button", { name: "tc_capex" }));
    const id = screen.getByLabelText("field_id");
    fireEvent.change(id, { target: { value: "tp_a_ambition_4" } });
    expect(screen.getByLabelText("name")).toHaveProperty("value", "Capex");
    expect(screen.getAllByText("tp_a_ambition_4: field_id repeats").length).toBeGreaterThan(0);
  });
});

describe("helpers", () => {
  it("checks weights, parses bands and maps, and sums contributions", () => {
    expect(weightError([{ weight: 33.333 }, { weight: 66.667 }])).toBeNull();
    expect(weightError([{ weight: 40 }, { weight: 50 }])).toBe("group weights sum to 90, must be 100");
    expect(parseBands(">= 100 → 5\n< 20 -> 0\nnonsense")).toEqual([{ op: ">=", value: 100, score: 5 }, { op: "<", value: 20, score: 0 }]);
    expect(parseMap("FID Approved = 0.8\nDelayed = 0\nbad")).toEqual({ "FID Approved": 0.8, Delayed: 0 });
    expect(contributions(DEF, { ...result(80, "AA", "B"), groups: { G1: { score: 80, indicators: {} }, G2: { score: null, indicators: {} } } })).toEqual({ G1: 80, G2: null });
    expect(distribution(["AAA", "AA"], ["AA", "AA", null])).toEqual([{ letter: "AAA", count: 0 }, { letter: "AA", count: 2 }]);
    expect(templateDefinition([]).groups).toEqual([]);
    const t = templateDefinition([...INDICATORS, { ...INDICATORS[0], id: "x", category: "strategy" }, { ...INDICATORS[0], id: "y", category: "tracking", data_type: "percentage" }]);
    expect(t.groups.map((g) => [g.id, g.weight, g.indicators.length])).toEqual([["G1", 33.33, 1], ["G2", 33.33, 1], ["G3", 33.34, 1]]);
  });

  it("validates a schema as DataPointSchema does", () => {
    const f = (over: Record<string, unknown>) => ({ field_id: "a", name: "A", description: "", data_type: "boolean", required: false, extraction_instructions: "", seed_keywords: [], source_doc_types: [], xbrl_tags: [], auto_accept_min: 0.9, high_risk: false, ...over });
    const s = (fields: unknown[], schema_id = "sch_x") => ({ schema_id, name: "S", description: "", version: 1, release_flag: false, fields }) as StudioSchema;
    expect(schemaErrors(s([f({})]))).toEqual({});
    expect(schemaErrors(s([f({})], "sch_green_lowcarbon"))[""]).toEqual(["preset id sch_green_lowcarbon is bundled"]);
    expect(schemaErrors(s([f({}), f({ field_id: "b", derived_rule: { all_of: ["a", "c"], any_of: [], min_true: 3 } })])).b).toEqual([
      "min_true must be between 1 and 2", "derived_rule names unknown or self field_id c"]);
    expect(schemaErrors(s([f({ derived_rule: { all_of: [], any_of: [], min_true: null } })])).a).toEqual(["derived_rule: list the boolean field_ids it is derived from"]);
    expect(schemaErrors(s([f({ data_type: "number" }), f({ field_id: "b", derived_rule: { all_of: ["a"], any_of: [], min_true: null } })])).b).toEqual(["derived_rule input a is not a boolean field"]);
    expect(schemaErrors(s([f({ data_type: "enum" }), f({})])).a).toEqual(["a: field_id repeats", "an enum field needs allowed_values"]);
  });
});

describe("editing every part", () => {
  it("edits a schema field's whole specification and saves it to the registry", async () => {
    renderAt("/transition/schemas");
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "My schema" } });
    fireEvent.change(screen.getByLabelText("Description"), { target: { value: "For the demo" } });
    fireEvent.change(screen.getByLabelText("Version"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("Find a field"), { target: { value: "capex" } });
    expect(screen.queryByRole("button", { name: "tp_a_ambition_4" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Find a field"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "tc_capex" }));
    const text = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
    const list = (label: string | RegExp, value: string) => { const el = screen.getByLabelText(label); fireEvent.focus(el); fireEvent.change(el, { target: { value } }); fireEvent.blur(el); };
    text("name", "Capex share");
    text("unit", "%");
    fireEvent.click(screen.getByLabelText("required"));
    text("description", "Low-carbon capex share");
    text("extraction_instructions", "Use the capex table");
    list("seed_keywords", "capex, green");
    fireEvent.click(screen.getByLabelText("10-K"));
    list("document_routing.sections", "Capital expenditure");
    fireEvent.click(screen.getByLabelText("document_routing.fallback"));
    list("xbrl_tags", "us-gaap:Capex");
    list("sector_codes (ISIC Rev.4 prefixes)", "35");
    list("countries (ISO-2)", "DE");
    list("regimes (CSRD, SEC, ISSB)", "CSRD");
    text("min_value", "0");
    text("max_value", "100");
    text("prior_change_max", "0.3");
    text("cross_source_tolerance", "0.02");
    fireEvent.click(screen.getByLabelText("non_negative"));
    text("part_of", "tc_total");
    list("sum_of", "a, b");
    list("ratio_of (numerator, denominator)", "a, b");
    text("auto_accept_min", "0.8");
    fireEvent.click(screen.getByLabelText("high_risk"));
    text("status", "released");
    text("effective_from", "2026-01-01");
    text("planned_field_id", "tc_capex_planned");
    text(/^rules/, "not json");
    expect(screen.getByText("Rules must be a JSON list; the last valid list is kept.")).toBeTruthy();
    text(/^rules/, "[]");
    text("data_type", "enum");
    list("allowed_values (comma-separated)", "low, high");
    fireEvent.click(screen.getByLabelText(/Register as Argus preset/));
    fireEvent.click(screen.getByRole("button", { name: "Save to Schema Registry" }));
    expect(await screen.findByText(/Saved sch_ti_climate_transition v2 to the schema registry/)).toBeTruthy();
    const saved = (bodies.registry as StudioSchema);
    expect([saved.name, saved.description, saved.version]).toEqual(["My schema", "For the demo", 2]);
    const f = saved.fields[1];
    expect(f).toMatchObject({
      name: "Capex share", unit: "%", required: true, data_type: "enum", allowed_values: ["low", "high"], seed_keywords: ["capex", "green"],
      source_doc_types: ["10-K"], document_routing: { sections: ["Capital expenditure"], fallback: false }, xbrl_tags: ["us-gaap:Capex"],
      applicability_rules: { sector_codes: ["35"], countries: ["DE"], regimes: ["CSRD"] }, auto_accept_min: 0.8, high_risk: true, status: "released",
      effective_from: "2026-01-01", planned_field_id: "tc_capex_planned", rules: [],
    });
    expect(f.check_config).toMatchObject({ min_value: 0, max_value: 100, prior_change_max: 0.3, cross_source_tolerance: 0.02, non_negative: true, part_of: "tc_total", sum_of: ["a", "b"], ratio_of: ["a", "b"] });
    fireEvent.click(screen.getByRole("button", { name: "Publish as Argus Preset" }));
    expect(await screen.findByText(/as an Argus preset/)).toBeTruthy();
  });

  it("adds, derives with min_true and removes fields", async () => {
    renderAt("/transition/schemas");
    fireEvent.click(await screen.findByRole("button", { name: "+ Add Custom Field" }));
    expect(screen.getByLabelText("field_id")).toHaveProperty("value", "ti_custom_3");
    fireEvent.change(screen.getByLabelText("name"), { target: { value: "Derived" } });
    fireEvent.change(screen.getByLabelText("derived_rule"), { target: { value: "min_true" } });
    const from = screen.getByLabelText("derived from (boolean field_ids)");
    fireEvent.focus(from); fireEvent.change(from, { target: { value: "tp_a_ambition_4" } }); fireEvent.blur(from);
    fireEvent.change(screen.getByLabelText("min_true"), { target: { value: "2" } });
    expect(screen.getAllByText("min_true must be between 1 and 1").length).toBeGreaterThan(0);
    fireEvent.change(screen.getByLabelText("derived_rule"), { target: { value: "any_of" } });
    expect(screen.queryAllByText("min_true must be between 1 and 1")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Remove field" }));
    expect(screen.getByLabelText("field_id")).toHaveProperty("value", "tc_capex");
  });

  it("edits groups, rules, scale and gates of a scorecard", async () => {
    scorecards = [{ scorecard_id: "sc_1", name: "House", version: 1, status: "draft", versions: [{ version: 1, status: "draft", definition: DEF, created_by: "analyst1", ratified_by: null }] },
      { scorecard_id: "sc_2", name: "Other", version: 1, status: "draft", versions: [{ version: 1, status: "draft", definition: DEF, created_by: "analyst1", ratified_by: null }] }];
    renderAt("/transition/scorecard");
    fireEvent.change(await screen.findByLabelText("Scorecard"), { target: { value: "sc_1" } });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "House v" } });
    fireEvent.click(screen.getByRole("button", { name: "+ Add group" }));
    fireEvent.click(screen.getAllByRole("button", { name: "+ Add indicator" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "Remove tp_a_ambition_4" }));
    const ids = screen.getAllByLabelText("Group id");
    fireEvent.change(ids[2], { target: { value: "G9" } });
    fireEvent.change(screen.getAllByLabelText("Normalisation")[0], { target: { value: "peer_min_max" } });
    fireEvent.click(screen.getAllByLabelText("Conditional cap")[0]);
    fireEvent.change(screen.getByLabelText("THEN cap at"), { target: { value: "40" } });
    fireEvent.change(screen.getByLabelText("Condition (JSON AST)"), { target: { value: "{bad" } });
    expect(screen.getByText("Not valid JSON yet; the last valid condition is kept.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Condition (JSON AST)"), { target: { value: '{"op":"gt","args":[{"ref":"coverage_pct"},{"const":1}]}' } });
    fireEvent.change(screen.getAllByLabelText("Indicator weight")[0], { target: { value: "2" } });
    fireEvent.change(screen.getAllByLabelText("Missing-data policy")[0], { target: { value: "exclude" } });
    const types = () => screen.getAllByLabelText("Rule type");
    fireEvent.change(types()[0], { target: { value: "scale" } });
    fireEvent.change(types()[1], { target: { value: "enum" } });
    fireEvent.change(types()[2], { target: { value: "conditional" } });
    fireEvent.change(screen.getByLabelText(/Category scores/), { target: { value: "Done = 1" } });
    fireEvent.change(screen.getAllByLabelText("Indicator id")[1], { target: { value: "tp_g_1" } });
    fireEvent.change(screen.getByLabelText("Rating scale"), { target: { value: "custom" } });
    fireEvent.change(screen.getAllByLabelText("Band letter")[0], { target: { value: "TOP" } });
    fireEvent.change(screen.getAllByLabelText("Band lower bound")[6], { target: { value: "" } });
    fireEvent.change(screen.getAllByLabelText("StewardIQ grade")[0], { target: { value: "B" } });
    fireEvent.click(screen.getByLabelText(/consistency flag/));
    fireEvent.change(screen.getAllByLabelText("Weight %")[2], { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Reset to template" }));
    expect(screen.getAllByLabelText("Group id").map((i) => (i as HTMLInputElement).value)).toEqual(["G1", "G2"]);
    fireEvent.change(await screen.findByLabelText("Company"), { target: { value: "iss_a" } });
    await waitFor(() => expect(screen.getByTestId("trace-letter").textContent).toBe("AA"));
    fireEvent.click(screen.getByRole("button", { name: /G1 · Targets/ }));
    expect(screen.getAllByText("tp_a_ambition_4").length).toBeGreaterThan(0);
  });

  it("switches assessment runs and downloads the CSV", async () => {
    assessments = [{ assessment_id: "asm_1", scorecard_id: "sc_1", scorecard_version: 1, created_at: "2026-11-29T10:00:00" }, { assessment_id: "asm_0", scorecard_id: "sc_1", scorecard_version: 1, created_at: null }];
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }));
    renderAt("/transition/assessments");
    await screen.findByRole("table");
    fireEvent.change(screen.getByLabelText("Run"), { target: { value: "asm_1" } });
    fireEvent.click(screen.getByRole("link", { name: "Export CSV" }));
    await waitFor(() => expect(calls).toContain("GET /api/transition-projects/climate_transition/assessments/asm_1/export.csv"));
    fireEvent.click(screen.getByRole("button", { name: "Gamma" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Evidence link"), { target: { value: "https://x.example" } });
    fireEvent.click(within(dialog).getByText(/G1 · Targets/));
  });
});
