"""theme-catalog slice 1: the catalog record, matching, `import` (CSV, --from-taxonomies, --from-radar) and `list`
(rows AC-1 to AC-12, AC-40 to AC-44). Real Postgres, the `arp theme-catalog` commands through typer's CliRunner."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from arp.cli.theme_catalog import theme_catalog_app
from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.theme_catalog import NAMESPACE, Catalog, Row
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore

HEADER = "name,description,source,source_url,wikidata_id\n"


@pytest.fixture
def run(pg, tmp_path):
    """`run("import", csv_text)` writes the text to a file and imports it; any other call passes its args on."""
    runner = CliRunner()
    files = iter(range(1000))

    def call(*args: str, csv: str | None = None):
        args = list(args)
        if csv is not None:
            path = tmp_path / f"f{next(files)}.csv"
            path.write_text(csv, encoding="utf-8")
            args.append(str(path))
        result = runner.invoke(theme_catalog_app, args)
        return result.exit_code, [line for line in result.output.splitlines() if line]

    return call


def csv_of(*rows: str) -> str:
    return HEADER + "".join(r + "\n" for r in rows)


def imported(run, *rows: str):
    return run("import", csv=csv_of(*rows))


def first_line(run, name: str, *args: str) -> str:
    return next(line for line in run("list", *args)[1] if f"  {name}  (" in line)


def test_import_counts_new_candidates_ac1(run):
    code, out = imported(run, "Hydrogen,,S1,,", "Clean Energy,,S1,,", "Water,,S1,,")
    assert (code, out) == (0, ["imported 3 rows: 3 new, 0 added to existing"])
    assert run("list")[1][-1] == "3 candidates"


def test_row_matching_by_normalised_name_adds_a_source_ac2_ac3(run):
    imported(run, "Hydrogen,,S1,,", "Clean Energy,,S1,,", "Water,,S1,,")
    assert imported(run, "clean  energy!,,S2,https://u2,")[1] == ["imported 1 rows: 0 new, 1 added to existing"]
    assert run("list")[1][-1] == "3 candidates"
    assert "(2 sources)" in first_line(run, "Clean Energy")
    assert imported(run, '"Robotics & AI",,S1,,', "robotics and ai,,S1,,")[1] == ["imported 2 rows: 1 new, 1 added to existing"]


def test_same_wikidata_id_matches_whatever_the_name_ac4_ac5_ac40(run):
    imported(run, "Hydrogen,,S1,,Q11410")
    assert imported(run, "H2 economy,,S2,,Q11410")[1] == ["imported 1 rows: 0 new, 1 added to existing"]
    assert run("list")[1][-1] == "1 candidates"

    imported(run, "Water,,S1,,", "H2,,S1,,Q1")  # a name match without a Wikidata id picks the id up
    imported(run, "water,,S2,,Q283")
    assert imported(run, "Other,,S3,,Q283")[1] == ["imported 1 rows: 0 new, 1 added to existing"]
    assert imported(run, "Hydrogen,,S4,,Q1")[1] == ["imported 1 rows: 0 new, 1 added to existing"]
    assert "(2 sources)" in first_line(run, "H2")  # the Wikidata match wins over the name match


def test_different_wikidata_ids_are_two_themes_ac41(run):
    imported(run, "Water,,S1,,Q283")
    assert imported(run, "water,,S1,,Q999")[1] == ["imported 1 rows: 1 new, 0 added to existing"]


def test_a_bad_row_writes_nothing_ac6_ac7(run):
    assert imported(run, "Good,,S1,,", "Bad,,,,") == (1, ["row 2: missing source"])
    assert run("list")[1] == ["0 candidates"]
    assert imported(run, "Bad,,S1,,X12") == (1, ["row 1: bad wikidata id"])
    assert imported(run, ",,S1,,") == (1, ["row 1: missing name"])


def test_the_same_row_again_adds_no_source_ac8(run):
    imported(run, "Hydrogen,,S1,https://u1,")
    assert imported(run, "Hydrogen,,S1,https://u1,")[1] == ["imported 1 rows: 0 new, 1 added to existing"]
    assert "(1 sources)" in first_line(run, "Hydrogen")


def test_header_must_match_and_a_header_only_file_is_fine_ac43_ac44(run):
    assert run("import", csv="name,source\nA,S\n") == (1, ["bad header"])
    assert run("import", csv=HEADER) == (0, ["imported 0 rows: 0 new, 0 added to existing"])
    assert run("import", csv="﻿" + csv_of("A,,S,,"))[1] == ["imported 1 rows: 1 new, 0 added to existing"]


def test_import_needs_exactly_one_source_of_rows(run):
    assert run("import") == (1, ["give exactly one of a CSV file, --seed, --from-taxonomies or --from-radar"])


def make_taxonomy(store: TaxonomyStore, name: str) -> str:
    theme = ThemeDefinition(name=name, description=f"About {name}.")
    return store.create(name, theme, DerivationMethod.MANUAL).taxonomy_id


@pytest.fixture
def taxonomies(tmp_path, monkeypatch):
    store = TaxonomyStore(tmp_path / "tax")
    monkeypatch.setattr("arp.cli.theme_catalog._taxonomy_store", lambda: store)
    return store


def test_import_from_taxonomies_ac9_ac10(run, taxonomies):
    imported(run, "Water,,S1,,")
    water, _ = make_taxonomy(taxonomies, "water"), make_taxonomy(taxonomies, "Alpha")
    assert run("import", "--from-taxonomies")[1] == ["imported 2 rows: 1 new, 1 added to existing"]
    code, out = run("list", "--status", "drafted")
    assert out[-1] == "2 candidates"
    assert next(line for line in out if "Water" in line).endswith(f"-> {water}")


def test_two_taxonomies_with_one_name_keep_the_first_ac42(run, taxonomies):
    make_taxonomy(taxonomies, "Water")
    make_taxonomy(taxonomies, "water")
    order = [t.taxonomy_id for t in taxonomies.list_all()]
    assert run("import", "--from-taxonomies")[1] == ["imported 2 rows: 1 new, 1 added to existing"]
    assert run("list")[1][0].endswith(f"-> {order[0]}")


def test_import_from_radar_ac11(run, monkeypatch):
    assert run("import", "--from-radar") == (1, ["no radar"])
    monkeypatch.setattr("arp.cli.theme_catalog.TopicStateStore.list_periods", lambda self: ["2026-W01"])
    monkeypatch.setattr("arp.cli.theme_catalog.build_radar", lambda *_: {"themes": [{"label": "Solid-state batteries"}]})
    assert run("import", "--from-radar")[1] == ["imported 1 rows: 1 new, 0 added to existing"]
    assert "Solid-state batteries" in run("list")[1][0]


def test_list_filters_by_status_and_sorts_by_name_ac12(run, taxonomies):
    imported(run, "b,,S1,,", "c,,S1,,")
    make_taxonomy(taxonomies, "A")
    run("import", "--from-taxonomies")
    code, out = run("list", "--status", "candidate")
    assert [line.split("  ")[2] for line in out[:-1]] == ["b", "c"] and out[-1] == "2 candidates"
    assert run("list")[1][0].split("  ")[2] == "A"


def test_a_row_naming_a_merged_candidate_goes_to_the_one_it_merged_into():
    def record(cid, name, **more):
        return {"candidate_id": cid, "name": name, "wikidata_id": None, "sources": [], "status": "candidate",
                "merged_into": None, **more}

    catalog = Catalog({"tc_a": record("tc_a", "Alpha"), "tc_b": record("tc_b", "Beta", status="merged", merged_into="tc_a")})
    assert catalog.add(Row("beta", "S3")) is False
    assert catalog.records["tc_a"]["sources"] == [{"source": "S3", "url": ""}]
    assert catalog.records["tc_b"]["sources"] == [] and set(catalog.applied) == {"tc_a"}


def test_nul_bytes_in_a_cell_are_dropped_so_the_write_cannot_fail(run):
    assert imported(run, "Hy\x00drogen,,S\x001,,")[1] == ["imported 1 rows: 1 new, 0 added to existing"]
    assert "  Hydrogen  (1 sources)" in run("list")[1][0]


def test_import_keeps_a_record_changed_since_it_was_read(run, monkeypatch):
    imported(run, "Hydrogen,,S1,,")
    repo = JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE)
    stale = dict(repo.list_items())  # what the import reads
    (cid, record), = stale.items()
    repo.put(cid, {**record, "status": "drafted", "taxonomy_id": "tax_x"})  # a draft finishes meanwhile
    monkeypatch.setattr(JsonDocumentRepo, "list_items", lambda self: list(stale.items()))
    imported(run, "Hydrogen,,S2,,")
    stored = repo.get(cid)
    assert (stored["status"], stored["taxonomy_id"], len(stored["sources"])) == ("drafted", "tax_x", 2)


def test_a_row_that_changes_nothing_writes_nothing(run):
    imported(run, "Hydrogen,,S1,https://u1,")
    repo = JsonDocumentRepo(get_settings().postgres_dsn, NAMESPACE)
    (cid,) = repo.list_keys()
    version = repo.get_with_version(cid)[1]
    imported(run, "Hydrogen,,S1,https://u1,")
    assert repo.get_with_version(cid)[1] == version


def test_merged_candidates_pointing_at_each_other_do_not_hang_the_import():
    def record(cid, name, other):
        return {"candidate_id": cid, "name": name, "wikidata_id": None, "sources": [], "status": "merged", "merged_into": other}

    catalog = Catalog({"tc_a": record("tc_a", "Alpha", "tc_b"), "tc_b": record("tc_b", "Beta", "tc_a")})
    assert catalog.add(Row("alpha", "S1")) is False
