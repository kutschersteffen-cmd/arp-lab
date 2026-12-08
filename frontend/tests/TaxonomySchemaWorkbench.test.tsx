import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { TaxonomySchemaLine } from "../src/components/TaxonomySchemaLine";
import type { DataPointSchema, Taxonomy } from "../src/types";

vi.mock("../src/lib/reviewer", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/reviewer")>(),
  useMe: () => ({ user_id: "analyst", name: "Analyst", role: "analyst" }),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("edits source routing of a released field and saves a draft revision", async () => {
  const schema: DataPointSchema = {
    schema_id: "sch_grid_v1", name: "Grid", description: "", created_at: "2026-01-01",
    version: 1, release_flag: true,
    fields: [{
      field_id: "grid_revenue", version: 1, status: "released", name: "Grid revenue", description: "Reported revenue",
      data_type: "currency_amount", extraction_instructions: "Use segment sales", unit: "USD",
      seed_keywords: ["grid"], source_doc_types: [], required: false,
    }],
  };
  vi.spyOn(api, "getTaxonomySchema").mockResolvedValue(schema);
  const save = vi.spyOn(api, "registerSchema").mockImplementation(async (draft) => ({
    ...draft, version: 2, release_flag: false,
  }));
  const taxonomy = { taxonomy_id: "grid", version: 1, status: "ratified" } as Taxonomy;
  render(<TaxonomySchemaLine taxonomy={taxonomy} />);
  fireEvent.click(await screen.findByRole("button", { name: "Schema Workbench" }));
  const bench = within(screen.getByRole("region", { name: "Schema Workbench" }));
  fireEvent.click(bench.getByRole("button", { name: "Edit fields" }));
  fireEvent.click(bench.getByText("Source routing"));
  fireEvent.click(bench.getByLabelText("Set document and section preferences"));
  fireEvent.change(bench.getByLabelText("Add preferred document type"), { target: { value: "10-K" } });
  fireEvent.change(bench.getByLabelText("Preferred section headings (comma-separated)"), { target: { value: "Segment Information" } });
  fireEvent.click(bench.getByRole("button", { name: "Save new draft version" }));
  await waitFor(() => expect(save).toHaveBeenCalledWith(expect.objectContaining({
    fields: [expect.objectContaining({
      field_id: "grid_revenue", version: 2, status: "draft",
      document_routing: { doc_types: ["10-K"], sections: ["Segment Information"], fallback: true },
    })],
  }), 1));
  expect(await bench.findByText("Grid · schema v2 · draft")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Release schema" })).toBeNull();
});
