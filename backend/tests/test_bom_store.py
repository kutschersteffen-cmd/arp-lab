"""The bill-of-materials store (spec strata-electrolyser-pilot, slice 2): `arp bom import|show`, the list and review
API and the table constraints. The graph comes from the slice 1 exporter, loaded with `arp theme-graph import`.

Real Postgres through the app's router, with a taxonomy on a file-backed TaxonomyStore (like test_theme_graph_pg).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from typer.testing import CliRunner

from arp.api import deps
from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.cli.bom import bom_app
from arp.cli.theme_graph import theme_graph_app
from arp.db.postgres_models import BomLineModel, BomModel
from arp.db.session import transaction
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore
from tests.conftest import PRINCIPAL

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/superpowers/specs/assets/strata-pilot"
PEM = "PEM water electrolyser"


@pytest.fixture(scope="module")
def exported(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("export") / "out"
    subprocess.run([
        sys.executable, str(ROOT / "backend/scripts/strata_theme_export.py"),
        "--pack", str(ASSETS / "strata-pack-02_green_hydrogen_electrolysers.json"),
        "--curation", str(ASSETS / "electrolyser-curation.json"),
        "--crosswalk", str(ROOT / "backend/arp/research/standards_mapping/reference/eurostat_nace2_nace21.csv"),
        "--out-dir", str(out)], check=True, capture_output=True)
    return out


@pytest.fixture
def elec(pg, tmp_path, monkeypatch):
    """A draft taxonomy with no graph; the CLI commands and the API use its store."""
    store = TaxonomyStore(tmp_path / "tax")
    taxonomy = store.create("Electrolysers", ThemeDefinition(name="Electrolysers", description="Water electrolysis.", activities=[]),
                            DerivationMethod.MANUAL)
    app.dependency_overrides.update({deps.get_taxonomy_store: lambda: store, current_user: lambda: PRINCIPAL})
    monkeypatch.setattr("arp.cli.theme_graph._taxonomy_store", lambda: store)
    monkeypatch.setattr("arp.cli.bom._taxonomy_store", lambda: store)
    yield taxonomy.taxonomy_id
    app.dependency_overrides.clear()


@pytest.fixture
def graph(elec, exported):
    """`elec` after the exported graph is imported as proposed items."""
    result = CliRunner().invoke(theme_graph_app, ["import", elec, "1", str(exported / "theme-graph.json")])
    assert result.exit_code == 0, result.output
    return elec


@pytest.fixture
def client(elec):
    return TestClient(app)


def bom(*args):
    return CliRunner().invoke(bom_app, [str(a) for a in args])


def lines(client, elec, status=""):
    return client.get(f"/api/boms/{elec}/1{status}").json()


def review(client, elec, item_id, decision="approve", reason="ok"):
    return client.post(f"/api/boms/{elec}/1/review", json={"item_id": item_id, "decision": decision, "reason": reason})


def node_id(client, elec, name):
    graph = client.get(f"/api/theme-graph/{elec}/1").json()
    return next(n["node_id"] for n in graph["nodes"] if n["name"] == name)


def approve_node(client, elec, name):
    res = client.post(f"/api/theme-graph/{elec}/1/review", json={"item_id": node_id(client, elec, name), "decision": "approve", "reason": "ok"})
    assert res.status_code == 200, res.text


@pytest.fixture
def edited_bom(exported, tmp_path):
    """Writes a copy of the exported BoM file with the given change applied and returns its path."""
    path = tmp_path / "bom.json"
    path.write_text((exported / "bom.json").read_text(encoding="utf-8"), encoding="utf-8")

    def edit(change) -> Path:
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    return edit


def test_import_stores_every_line_as_proposed(graph, exported):
    result = bom("import", graph, 1, exported / "bom.json")
    assert (result.exit_code, result.stdout.strip()) == (0, "imported 2 boms, 7 lines")
    with transaction() as session:
        assert len(session.scalars(select(BomModel)).all()) == 2
        assert {line.status for line in session.scalars(select(BomLineModel))} == {"proposed"}
        assert session.scalar(text("select count(*) from bom_lines")) == 7


def test_a_second_import_of_the_same_product_is_refused(graph, exported):
    bom("import", graph, 1, exported / "bom.json")
    result = bom("import", graph, 1, exported / "bom.json")
    assert (result.exit_code, result.stderr.strip()) == (1, f"bom exists for {PEM}")
    with transaction() as session:
        assert session.scalar(text("select count(*) from bom_lines")) == 7


@pytest.mark.parametrize(("change", "message"), [
    (lambda d: d["boms"][1].update(product="Foo"), "unknown product Foo"),
    (lambda d: d["boms"][0]["lines"][2].update(component="Foo"), "unknown material Foo"),
    (lambda d: d["boms"][0]["lines"][1]["source"].update(quote=" "), f"{PEM}: line 2: blank quote"),
    (lambda d: d["boms"][0]["lines"][0].update(low=None, central=None, high=None), f"{PEM}: line 1: no number"),
    (lambda d: d["boms"][0]["lines"][0].update(low=5, central=None, high=1),
     f"{PEM}: line 1: low, central and high are not in order"),
    (lambda d: d.update(format="x"), "unsupported format"),
])
def test_a_bad_file_is_refused_and_nothing_is_written(graph, edited_bom, change, message):
    result = bom("import", graph, 1, edited_bom(change))
    assert (result.exit_code, result.stderr.strip()) == (1, message)
    with transaction() as session:
        assert session.scalar(text("select count(*) from boms")) == 0


def test_two_products_of_one_name_are_ambiguous(client, graph, exported):
    body = {"kind": "ProductTechnology", "name": PEM, "methodology_version": "m", "proposer": {"kind": "user", "id": "u"}}
    assert client.post(f"/api/theme-graph/{graph}/1/nodes", json=body).status_code == 201
    result = bom("import", graph, 1, exported / "bom.json")
    assert result.stderr.strip() == f"ambiguous product {PEM}"


def test_import_errors_name_the_taxonomy_problem(elec, exported):
    assert bom("import", elec, 9, exported / "bom.json").stderr.strip() == "unknown taxonomy version"
    assert bom("import", elec, 1, exported / "bom.json").stderr.strip() == "no graph"


def test_a_ratified_taxonomy_refuses_an_import(graph, exported):
    app.dependency_overrides[deps.get_taxonomy_store]().ratify(graph, 1, "tester")
    result = bom("import", graph, 1, exported / "bom.json")
    assert result.stderr.strip() == f"taxonomy {graph} v1 is ratified; its graph is read-only"


def test_show_prints_each_line_with_its_source_and_quote(graph, exported):
    bom("import", graph, 1, exported / "bom.json")
    out = bom("show", graph, 1, PEM).stdout.splitlines()
    assert len(out) == 19 and out[0] == f"PEM water electrolyser system ({PEM})"
    assert out[1] == "capex\t-\t1500/2000/2500\tUSD2022/kW\t2022\tproposed"
    assert out[2].endswith("24005-clean-hydrogen-production-cost-pem-electrolyzer.pdf p3")
    assert out[3].startswith("  quote: an installed electrolyzer capital cost")
    assert out[4].split("\t")[2:3] == ["700/-/1400"] and out[7].split("\t")[:3] == ["material", "Iridium", "1/-/2.5"]
    assert out[10].split("\t")[:3] == ["material", "Platinum", "-/1/-"]


def test_show_names_what_is_missing(graph, exported):
    bom("import", graph, 1, exported / "bom.json")
    assert bom("show", graph, 1, "Foo").stderr.strip() == "unknown product Foo"
    assert bom("show", graph, 1, "Solid oxide electrolyser").stderr.strip() == "no bom for Solid oxide electrolyser"


def test_the_list_is_sorted_filtered_and_numeric(client, graph, exported):
    assert lines(client, graph) == []
    bom("import", graph, 1, exported / "bom.json")
    boms = lines(client, graph)
    assert [(b["label"], len(b["lines"])) for b in boms] == [("Alkaline water electrolyser system", 1), ("PEM water electrolyser system", 6)]
    iridium = boms[1]["lines"][2]
    assert (iridium["low"], iridium["central"], iridium["high"], iridium["unit"], iridium["year"]) == (1, None, 2.5, "kg/MW", 2020)
    assert iridium["component_node_id"] == node_id(client, graph, "Iridium")
    assert lines(client, graph, "?status=approved") == []
    assert client.get(f"/api/boms/{graph}/1?status=foo").status_code == 422


def test_the_list_answers_for_a_missing_version_or_graph(client, elec):
    assert client.get(f"/api/boms/{elec}/9").json()["detail"] == "unknown taxonomy version"
    assert client.get(f"/api/boms/{elec}/1").json()["detail"] == "no graph"


def iridium_line(client, elec):
    return next(line["line_id"] for line in lines(client, elec)[1]["lines"] if line["component"] == "Iridium")


def test_a_line_is_approved_only_after_its_nodes(client, graph, exported):
    bom("import", graph, 1, exported / "bom.json")
    line = iridium_line(client, graph)
    res = review(client, graph, line)
    ids = sorted([node_id(client, graph, PEM), node_id(client, graph, "Iridium")])
    assert (res.status_code, res.json()["detail"]) == (409, f"line needs approved nodes: {', '.join(ids)}")
    approve_node(client, graph, PEM)
    approve_node(client, graph, "Iridium")
    res = review(client, graph, line, reason="checked against IRENA p68")
    assert res.status_code == 200
    assert (res.json()["status"], res.json()["reviewed_by"], res.json()["review_reason"]) == ("approved", "u_test", "checked against IRENA p68")
    approved = lines(client, graph, "?status=approved")
    assert [(b["label"], [line["component"] for line in b["lines"]]) for b in approved] == [("PEM water electrolyser system", ["Iridium"])]
    assert review(client, graph, line).json()["detail"] == "already approved"


def test_a_rejection_needs_a_reason_and_ends_the_line(client, graph, exported):
    bom("import", graph, 1, exported / "bom.json")
    line = iridium_line(client, graph)
    blank = review(client, graph, line, "reject", " ")
    assert (blank.status_code, blank.json()["detail"]) == (422, "reject needs a reason")
    assert review(client, graph, line, "reject", "figure differs from JRC").json()["status"] == "rejected"
    assert review(client, graph, line).json()["detail"] == "already rejected"


def test_review_answers_for_unknown_ids_roles_and_ratified_versions(client, graph, exported):
    bom("import", graph, 1, exported / "bom.json")
    line = iridium_line(client, graph)
    unknown = review(client, graph, "bml_nope")
    assert (unknown.status_code, unknown.json()["detail"]) == (404, "unknown item")
    for role in ("analyst", "viewer"):
        app.dependency_overrides[current_user] = lambda role=role: Principal(user_id="u", name="U", role=role)
        assert review(client, graph, line).status_code == 403
    app.dependency_overrides[current_user] = lambda: PRINCIPAL
    app.dependency_overrides[deps.get_taxonomy_store]().ratify(graph, 1, "tester")
    ratified = review(client, graph, line)
    assert (ratified.status_code, ratified.json()["detail"]) == (409, f"taxonomy {graph} v1 is ratified; its graph is read-only")


def test_the_theme_graph_queue_does_not_know_boms(client, graph, exported):
    before = client.get(f"/api/theme-graph/{graph}/1/queue").json()
    bom("import", graph, 1, exported / "bom.json")
    assert client.get(f"/api/theme-graph/{graph}/1/queue").json() == before and len(before) == 20


def test_the_tables_refuse_what_the_store_forbids(client, graph, exported):
    bom("import", graph, 1, exported / "bom.json")
    base = "insert into bom_lines (line_id, bom_id, position, kind, unit, year, source{cols}) " \
           "select 'bml_x', bom_id, {pos}, '{kind}', 'u', 2020, '{{}}'{vals} from boms limit 1"
    bad = [
        base.format(cols=", low, high", vals=", 5, 1", pos=9, kind="capex"),
        base.format(cols="", vals="", pos=9, kind="capex"),
        base.format(cols=", low", vals=", 1", pos=9, kind="foo"),
        base.format(cols=", low", vals=", 1", pos=1, kind="capex"),
    ]
    for sql in bad:
        with pytest.raises(IntegrityError), transaction() as session:
            session.execute(text(sql))
    with pytest.raises(IntegrityError), transaction() as session:
        session.execute(text("insert into boms (bom_id, taxonomy_id, taxonomy_version, node_id, label) "
                             "select 'bom_x', taxonomy_id, taxonomy_version, node_id, 'x' from boms limit 1"))
    with transaction() as session:
        assert session.scalar(text("select count(*) from bom_lines")) == 7
