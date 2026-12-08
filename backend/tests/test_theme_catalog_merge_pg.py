"""theme-catalog slice 3: `suggest-merges` and `merge` (rows AC-16 to AC-21, AC-45, AC-55). Real Postgres, the
`arp theme-catalog` commands through typer's CliRunner, a stand-in model."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from arp.cli.theme_catalog import theme_catalog_app
from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.theme_catalog import NAMESPACE, CatalogError, merge_candidates

HEADER = "name,description,source,source_url,wikidata_id\n"


@pytest.fixture
def run(pg):
    runner = CliRunner()

    def call(*args: str):
        result = runner.invoke(theme_catalog_app, list(args))
        return result.exit_code, [line for line in result.output.splitlines() if line]

    return call


@pytest.fixture
def ids(run, tmp_path):
    """Imports `Alpha` (2 sources), `Beta` (1 other source), `Gamma`; returns their ids by name."""
    path = tmp_path / "c.csv"
    path.write_text(HEADER + "Alpha,,S1,,\nAlpha,,S2,,\nBeta,,S3,,\nGamma,,S1,,\n", encoding="utf-8")
    run("import", str(path))
    return {line.split("  ")[2]: line.split("  ")[0] for line in run("list")[1][:-1]}


def stand_in(monkeypatch, tmp_path, pairs):
    folder = tmp_path / "standins"
    (folder / "model").mkdir(parents=True)
    (folder / "model" / "CatalogMergeSuggestions.json").write_text(json.dumps({"output": {"pairs": pairs}}))
    monkeypatch.setenv("ARP_STANDINS_DIR", str(folder))
    get_settings.cache_clear()


def line_of(run, name: str) -> str:
    return next(line for line in run("list")[1] if f"  {name}  (" in line)


def test_suggest_merges_prints_sorted_valid_pairs_and_writes_nothing_ac16(run, ids, monkeypatch, tmp_path):
    a, b = sorted((ids["Alpha"], ids["Beta"]))
    names = {ids["Alpha"]: "Alpha", ids["Beta"]: "Beta"}
    stand_in(monkeypatch, tmp_path, [
        {"a": b, "b": a, "reason": "same"},
        {"a": a, "b": "tc_000000000000", "reason": "x"},
        {"a": a, "b": a, "reason": "self"},
    ])
    before = run("list")
    assert run("suggest-merges") == (0, [f'merge? {a} "{names[a]}" + {b} "{names[b]}": same', "1 suggestions"])
    assert run("list") == before


def test_a_reason_with_line_breaks_stays_on_one_line(run, ids, monkeypatch, tmp_path):
    stand_in(monkeypatch, tmp_path, [{"a": ids["Alpha"], "b": ids["Beta"], "reason": "same\n theme,\r\nsame  words"}])
    out = run("suggest-merges")[1]
    assert len(out) == 2 and out[0].endswith(": same theme, same words")


def test_a_pair_named_both_ways_keeps_the_first_reason_ac55(run, ids, monkeypatch, tmp_path):
    a, b = ids["Alpha"], ids["Beta"]
    stand_in(monkeypatch, tmp_path, [{"a": a, "b": b, "reason": "x"}, {"a": b, "b": a, "reason": "y"}])
    out = run("suggest-merges")[1]
    assert len(out) == 2 and out[0].endswith(": x") and out[1] == "1 suggestions"


def test_suggest_merges_asks_about_open_candidates_only(run, ids, monkeypatch, tmp_path):
    run("merge", ids["Alpha"], ids["Beta"])
    stand_in(monkeypatch, tmp_path, [{"a": ids["Alpha"], "b": ids["Beta"], "reason": "x"}])  # Beta is merged: not in the batch
    assert run("suggest-merges") == (0, ["0 suggestions"])


def test_merge_moves_sources_and_marks_the_dropped_candidate_ac17(run, ids):
    assert run("merge", ids["Alpha"], ids["Beta"]) == (0, [f"merged {ids['Beta']} into {ids['Alpha']}"])
    assert "(3 sources)" in line_of(run, "Alpha")
    assert f"{ids['Beta']}  merged  Beta" in line_of(run, "Beta")
    stored = JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE).get(ids["Beta"])
    assert stored["merged_into"] == ids["Alpha"]


def test_an_import_naming_a_merged_candidate_goes_to_its_target_ac18(run, ids, tmp_path):
    run("merge", ids["Alpha"], ids["Beta"])
    beta_line = line_of(run, "Beta")
    path = tmp_path / "again.csv"
    path.write_text(HEADER + "beta,,S9,,\n", encoding="utf-8")
    assert run("import", str(path))[1] == ["imported 1 rows: 0 new, 1 added to existing"]
    assert "(4 sources)" in line_of(run, "Alpha")
    assert line_of(run, "Beta") == beta_line


def test_merge_refuses_what_the_spec_lists_ac19_ac20_ac21_ac45(run, ids):
    alpha, beta, gamma = ids["Alpha"], ids["Beta"], ids["Gamma"]
    before = run("list")
    assert run("merge", alpha, alpha) == (1, ["same candidate"])
    assert run("list") == before  # a refused merge writes nothing
    assert run("merge", alpha, "tc_000000000000") == (1, ["unknown candidate tc_000000000000"])
    repo = JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE)
    repo.update(gamma, lambda r: {**r, "status": "drafted", "taxonomy_id": "tax_x"})
    assert run("merge", alpha, gamma) == (1, ["cannot merge a drafted candidate"])
    run("merge", alpha, beta)
    assert run("merge", gamma, beta) == (1, ["already merged"])
    assert run("merge", beta, gamma) == (1, ["cannot merge into a merged candidate"])
    assert "(3 sources)" in line_of(run, "Alpha")


def test_merge_rechecks_the_stored_drop_candidate(run, ids, monkeypatch):
    dsn = get_settings().postgres_dsn
    repo = JsonDocumentRepo(dsn, NAMESPACE)
    stale = repo.get(ids["Beta"])  # what `merge` reads, before a draft finishes
    repo.update(ids["Beta"], lambda r: {**r, "status": "drafted", "taxonomy_id": "tax_x"})
    real_get = JsonDocumentRepo.get
    monkeypatch.setattr(JsonDocumentRepo, "get", lambda self, key: stale if key == ids["Beta"] else real_get(self, key))
    with pytest.raises(CatalogError, match="cannot merge a drafted candidate"):
        merge_candidates(dsn, ids["Alpha"], ids["Beta"])
    assert real_get(repo, ids["Beta"])["status"] == "drafted"
