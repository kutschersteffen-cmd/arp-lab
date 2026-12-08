"""theme-catalog slice 4: `arp theme-catalog draft` (rows AC-22 to AC-29, AC-46 to AC-48, AC-52 to AC-54, AC-56).
Real Postgres, the commands through typer's CliRunner, model calls answered by ARP_STANDINS_DIR files."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from arp.cli import taxonomy as taxonomy_cli
from arp.cli.theme_catalog import theme_catalog_app
from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab import theme_catalog_draft
from arp.domains.rd_lab.theme_catalog import NAMESPACE
from arp.domains.rd_lab.theme_graph import init_graph, read_graph
from arp.schemas.taxonomy import DerivationMethod
from arp.storage.taxonomy_store import TaxonomyStore

HEADER = "name,description,source,source_url,wikidata_id\n"

def activities(n: int, sector: str = "") -> dict:
    return {"activities": [
        {"name": f"Activity {i}", "in_scope_description": "in", "out_of_scope_description": "out",
         "seed_keywords": ["k"], "core_sectors": [sector] if sector else []} for i in range(n)
    ]}


@pytest.fixture
def standins(pg, tmp_path, monkeypatch):
    """`put(model, entries)` writes model/<model>.json; the store is the Postgres taxonomy library."""
    folder = tmp_path / "standins"
    (folder / "model").mkdir(parents=True)
    monkeypatch.setenv("ARP_STANDINS_DIR", str(folder))
    monkeypatch.delenv("ARP_VALUE_CHAIN_DIR", raising=False)
    get_settings.cache_clear()
    monkeypatch.setattr("arp.cli.theme_catalog._taxonomy_store", lambda: TaxonomyStore(dsn=pg))

    def put(model: str, entries) -> None:
        (folder / "model" / f"{model}.json").write_text(json.dumps(entries))

    return put


@pytest.fixture
def run(pg, tmp_path):
    runner = CliRunner()

    def call(*args: str, csv: str | None = None):
        args = list(args)
        if csv is not None:
            path = tmp_path / "f.csv"
            path.write_text(HEADER + csv, encoding="utf-8")
            args.append(str(path))
        result = runner.invoke(theme_catalog_app, args)
        return result.exit_code, [line for line in result.output.splitlines() if line]

    return call


def ids_in_list_order(run) -> list[str]:
    return [line.split("  ")[0] for line in run("list")[1][:-1]]


def test_draft_takes_candidates_in_list_order_up_to_the_limit_ac22_ac24(run, standins):
    standins("_AnchoredActivityDraftList", {"output": activities(2)})
    run("import", csv="A,,S,,\nB,,S,,\nC,,S,,\n")
    first, second, third = ids_in_list_order(run)
    code, out = run("draft", "--limit", "2")
    assert code == 0 and len(out) == 3
    for line, cid in zip(out, (first, second), strict=False):
        assert line.startswith(f"drafted {cid} -> tax_") and line.endswith("(2 activities)")
    assert out[-1] == "drafted 2, failed 0, left 1"
    code, out = run("draft")
    assert out[0].startswith(f"drafted {third} -> ") and out[1:] == ["drafted 1, failed 0, left 0"]


def test_a_drafted_taxonomy_is_a_draft_with_notes_and_a_graph_ac23_ac52(run, standins, pg):
    standins("_AnchoredActivityDraftList", {"output": activities(2)})
    run("import", csv="A,,S1,,\n")
    run("import", csv="A,,S2,,\n")
    run("draft")
    (cid,) = ids_in_list_order(run)
    record = JsonDocumentRepo(pg, NAMESPACE).get(cid)
    taxonomy = TaxonomyStore(dsn=pg).get(record["taxonomy_id"])
    assert (record["status"], record["error"]) == ("drafted", None)
    assert (taxonomy.status.value, taxonomy.derivation_method) == ("draft", DerivationMethod.INDUSTRY_ANCHORED)
    assert taxonomy.source_notes == f"From theme catalog {cid}; sources: S1, S2"
    graph = read_graph(taxonomy)
    kinds = sorted((n.kind, n.status) for n in graph.nodes)
    assert kinds == [("BusinessActivity", "proposed")] * 2 + [("Theme", "approved")]


def test_a_failing_candidate_does_not_stop_the_batch_and_can_be_retried_ac25_ac26_ac47(run, standins):
    standins("_AnchoredActivityDraftList", [{"output": activities(2)}, {"error": "boom"}, {"output": activities(2)}])
    run("import", csv="A,,S,,\nB,,S,,\nC,,S,,\n")
    id1, id2, id3 = ids_in_list_order(run)
    code, out = run("draft", "--limit", "3")
    assert code == 0
    assert out[0].startswith(f"drafted {id1} ") and out[1] == f"failed {id2}: boom" and out[2].startswith(f"drafted {id3} ")
    assert out[3] == "drafted 2, failed 1, left 0"
    assert run("list", "--status", "failed")[1][0].startswith(id2)

    assert run("draft")[1] == ["drafted 0, failed 0, left 0"]
    standins("_AnchoredActivityDraftList", {"output": activities(2)})
    out = run("draft", "--retry-failed")[1]
    assert out[0].startswith(f"drafted {id2} -> tax_") and out[1:] == ["drafted 1, failed 0, left 0"]


def test_limit_must_be_1_to_50_ac46(run, standins):
    assert run("draft", "--limit", "51") == (1, ["limit must be 1..50"])
    assert run("draft", "--limit", "0") == (1, ["limit must be 1..50"])


def test_the_error_is_cut_to_300_characters_ac48(run, standins):
    standins("_AnchoredActivityDraftList", [{"error": "x" * 400}])
    run("import", csv="A,,S,,\n")
    line = run("draft", "--limit", "1")[1][0]
    assert line.startswith("failed tc_") and len(line.split(": ", 1)[1]) == 300


def test_a_failed_graph_keeps_the_created_taxonomy_and_the_retry_only_starts_the_graph_ac27_ac54(run, standins, pg, monkeypatch):
    standins("_AnchoredActivityDraftList", {"output": activities(2)})
    run("import", csv="A,,S,,\n")

    def fail(taxonomy, created_by):
        raise RuntimeError("graph down")

    monkeypatch.setattr(theme_catalog_draft, "init_graph", fail)
    assert run("draft", "--limit", "1")[1][0].endswith(": graph down")
    (cid,) = ids_in_list_order(run)
    repo = JsonDocumentRepo(pg, NAMESPACE)
    record = repo.get(cid)
    assert record["status"] == "failed" and record["taxonomy_id"].startswith("tax_")
    created = record["taxonomy_id"]

    monkeypatch.setattr(theme_catalog_draft, "init_graph", init_graph)
    out = run("draft", "--retry-failed")[1]
    assert out[0] == f"drafted {cid} -> {created} (2 activities)"
    record = repo.get(cid)
    assert (record["status"], record["taxonomy_id"], record["error"]) == ("drafted", created, None)
    assert len(TaxonomyStore(dsn=pg).list_all()) == 1
    assert read_graph(TaxonomyStore(dsn=pg).get(created)).nodes


def test_a_retry_whose_graph_already_exists_counts_as_drafted_ac56(run, standins, pg, monkeypatch):
    standins("_AnchoredActivityDraftList", {"output": activities(2)})
    run("import", csv="A,,S,,\n")
    real_init = init_graph

    def init_then_fail(taxonomy, created_by):
        real_init(taxonomy, created_by)
        raise RuntimeError("late failure")

    monkeypatch.setattr(theme_catalog_draft, "init_graph", init_then_fail)
    run("draft", "--limit", "1")
    (cid,) = ids_in_list_order(run)
    created = JsonDocumentRepo(pg, NAMESPACE).get(cid)["taxonomy_id"]

    monkeypatch.setattr(theme_catalog_draft, "init_graph", real_init)
    assert run("draft", "--retry-failed")[1][0] == f"drafted {cid} -> {created} (2 activities)"
    assert JsonDocumentRepo(pg, NAMESPACE).get(cid)["error"] is None


def test_without_a_value_chain_the_activities_are_anchored_on_the_sample_sectors_ac28(run, standins, pg):
    sample = Path(theme_catalog_draft.__file__).parents[2] / "research/indirect_exposure/sample_data/nodes.csv"
    sectors = {row["sector"] for row in csv.DictReader(sample.open(encoding="utf-8"))}
    sector = next(s for s in sorted(sectors) if "(" not in s)  # nodes.csv also holds suffixed names the anchor list lacks
    outside = "Not an industry of the reference list"
    two = activities(2, sector=sector)
    two["activities"][1]["core_sectors"] = [sector, outside]
    standins("_AnchoredActivityDraftList", {"output": two})
    run("import", csv="A,,S,,\n")
    run("draft", "--limit", "1")
    (taxonomy,) = TaxonomyStore(dsn=pg).list_all()
    assert [a.core_sectors for a in taxonomy.theme.activities] == [[sector], [sector]]  # the entry outside the list is dropped
    assert {sector} <= sectors


def test_a_candidate_merged_while_it_drafts_stays_merged_ac22(run, standins, pg, monkeypatch):
    standins("_AnchoredActivityDraftList", {"output": activities(2)})
    run("import", csv="A,,S,,\n")
    real = theme_catalog_draft.draft_one

    async def merged_meanwhile(record, drafter):
        result = await real(record, drafter)
        JsonDocumentRepo(pg, NAMESPACE).update(record["candidate_id"], lambda s: {**s, "status": "merged", "merged_into": "tc_other"})
        return result

    monkeypatch.setattr(theme_catalog_draft, "draft_one", merged_meanwhile)
    run("draft", "--limit", "1")
    (cid,) = ids_in_list_order(run)
    record = JsonDocumentRepo(pg, NAMESPACE).get(cid)
    assert (record["status"], record["merged_into"]) == ("merged", "tc_other") and record["taxonomy_id"].startswith("tax_")


def test_llm_draft_method_is_recorded_ac29(run, standins, pg):
    standins("_ActivityDraftList", {"output": activities(2)})
    run("import", csv="A,,S,,\n")
    assert run("draft", "--limit", "1", "--method", "llm_draft")[1][0].endswith("(2 activities)")
    (taxonomy,) = TaxonomyStore(dsn=pg).list_all()
    assert taxonomy.derivation_method == DerivationMethod.LLM_DRAFT


def test_taxonomy_create_still_prints_its_two_lines_ac53(standins):
    standins("_AnchoredActivityDraftList", {"output": activities(2)})
    result = CliRunner().invoke(taxonomy_cli.taxonomy_app, ["create", "X", "--method", "industry_anchored", "--use-sample-io"])
    lines = result.output.splitlines()
    assert result.exit_code == 0
    assert lines[0].endswith("v1 (industry_anchored) with 2 activities.") and lines[0].startswith("Created taxonomy tax_")
    assert lines[1].startswith("Anchored against ")
