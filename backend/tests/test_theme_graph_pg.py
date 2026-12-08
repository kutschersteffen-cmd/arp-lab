"""theme-knowledge-graph slices 2 and 3: `init`, read, propose, review, queue, entries, ratified lock, copy-forward
(rows AC-6 to AC-23, AC-37 to AC-46, AC-50), slice 4, the agent tool `query_theme_graph` (AC-24 to AC-28, AC-48,
AC-49, AC-53, AC-56), slice 5, pathways on `query_themes` (AC-29, AC-31, AC-32, AC-51, AC-54, AC-55), slice 6,
the `arp theme-graph` export and import (AC-33 to AC-36, AC-59, AC-60, AC-62, AC-63) and slice 7, `arp theme-graph
check` (AC-64 to AC-71).

Real Postgres through the app's router, with the taxonomy fixture ELEC from the spec on a file-backed TaxonomyStore.
"""

from __future__ import annotations

import json
import sys
import threading
import time

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from arp.api import deps
from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.cli.theme_graph import theme_graph_app
from arp.config import get_settings
from arp.db.models import Company
from arp.db.postgres_models import ThemeGraphNodeModel
from arp.db.session import transaction
from arp.domains.rd_lab.theme_graph_models import GraphEdge
from arp.domains.rd_lab.theme_graph_query import theme_paths
from arp.schemas.authority_taxonomy import SectorCode
from arp.schemas.common import Citation, DocType, JobStatus
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore
from tests.conftest import PRINCIPAL

QUOTE = "EV manufacturing is the assembly of battery electric vehicles."
SCOPE = ("Assembly of battery electric passenger cars and vans, including the drivetrain integration, final assembly "
         "lines and the vehicle testing done before delivery.")
BODY = {"methodology_version": "sag-v1", "proposer": {"kind": "model", "id": "m1"}, "sources": [{"title": "t", "quote": "q"}]}


@pytest.fixture
def elec(pg, tmp_path, monkeypatch):
    """ELEC: taxonomy v1 (draft) with a human-approved activity `act_ev` and an unapproved `act_cell`."""
    store = TaxonomyStore(tmp_path / "tax")
    ev = ActivityDefinition(
        activity_id="act_ev", name="EV manufacturing", in_scope_description=SCOPE,
        out_of_scope_description="Making combustion engine vehicles.", human_approved=True,
        source_citation=Citation(doc_id="doc_iea", doc_type=DocType.RESEARCH_PAPER, quote=QUOTE, page=12),
        sector_codes=[SectorCode(system="NACE", code="29.10", origin="source")])
    cell = ActivityDefinition(
        activity_id="act_cell", name="Battery cell manufacturing", in_scope_description="Making lithium-ion cells.",
        out_of_scope_description="Pack assembly.")
    theme = ThemeDefinition(name="Electrification", description="Shift of energy use to electricity.", activities=[ev, cell])
    taxonomy = store.create("Electrification", theme, DerivationMethod.MANUAL)
    app.dependency_overrides.update({deps.get_taxonomy_store: lambda: store, current_user: lambda: PRINCIPAL})
    monkeypatch.setattr("arp.domains.rd_lab.semantic.TaxonomyStore", lambda *_a, **_k: store)  # the agent tool's store
    yield taxonomy.taxonomy_id
    app.dependency_overrides.clear()


@pytest.fixture
def client(elec):
    return TestClient(app)


def _base(elec: str, version: int = 1) -> str:
    return f"/api/theme-graph/{elec}/{version}"


def _node(client, elec, **fields):
    return client.post(f"{_base(elec)}/nodes", json={"kind": "ProductTechnology", "name": "Inverter", **BODY, **fields})


def _edge(client, elec, **fields):
    body = {"relation": "USES_TECHNOLOGY", **BODY, **fields}
    return client.post(f"{_base(elec)}/edges", json=body)


@pytest.fixture
def graph(client, elec):
    """After `init`: the nodes by name and the products `Inverter` (proposed)."""
    assert client.post(f"{_base(elec)}/init").status_code == 201
    nodes = {n["name"]: n for n in client.get(_base(elec)).json()["nodes"]}
    nodes["Inverter"] = _node(client, elec).json()
    return nodes


def test_init_creates_the_theme_and_one_node_per_activity(client, elec):
    res = client.post(f"{_base(elec)}/init")
    assert res.status_code == 201
    body = res.json()
    assert len(body["created_nodes"]) == 3 and body["removed_nodes"] == [] and body["copied_from_version"] is None

    graph = client.get(_base(elec)).json()
    by_name = {n["name"]: n for n in graph["nodes"]}
    theme, ev, cell = by_name["Electrification"], by_name["EV manufacturing"], by_name["Battery cell manufacturing"]
    assert theme["kind"] == "Theme" and theme["status"] == "approved"
    assert [s["quote"] for s in theme["sources"]] == ["Shift of energy use to electricity."]
    assert ev["activity_id"] == "act_ev" and ev["status"] == "approved"
    assert ev["industry_codes"] == [{"scheme": "NACE", "code": "29.10"}]
    assert [s["quote"] for s in ev["sources"]] == [QUOTE]
    assert cell["status"] == "proposed" and cell["sources"] == []
    edges = {e["to_node_id"]: e for e in graph["edges"]}
    assert len(graph["edges"]) == 2 and {e["relation"] for e in graph["edges"]} == {"INCLUDES_ACTIVITY"}
    assert {e["from_node_id"] for e in graph["edges"]} == {theme["node_id"]}
    assert edges[ev["node_id"]]["status"] == "approved" and edges[cell["node_id"]]["status"] == "proposed"


def test_init_twice_and_for_an_unknown_version_are_refused(client, elec):
    client.post(f"{_base(elec)}/init")
    again = client.post(f"{_base(elec)}/init")
    assert (again.status_code, again.json()["detail"]) == (409, "graph exists")
    unknown = client.post(f"{_base(elec, 9)}/init")
    assert (unknown.status_code, unknown.json()["detail"]) == (404, "unknown taxonomy version")


def test_a_proposed_node_is_stored_as_proposed(client, elec):
    client.post(f"{_base(elec)}/init")
    res = _node(client, elec)
    assert res.status_code == 201
    assert res.json()["node_id"].startswith("tgn_") and res.json()["status"] == "proposed"


def test_a_caller_cannot_set_status_or_relevance(client, elec):
    client.post(f"{_base(elec)}/init")
    assert _node(client, elec, status="approved").status_code == 422
    assert len(client.get(_base(elec)).json()["nodes"]) == 3


def test_an_activity_node_needs_a_real_free_activity_id(client, elec):
    client.post(f"{_base(elec)}/init")
    unknown = _node(client, elec, kind="BusinessActivity", activity_id="act_nope")
    assert unknown.status_code == 422
    taken = _node(client, elec, kind="BusinessActivity", activity_id="act_ev")
    assert (taken.status_code, taken.json()["detail"]) == (422, "activity node exists")
    on_a_product = _node(client, elec, activity_id="act_ev")
    assert on_a_product.status_code == 422


def test_a_second_theme_node_is_refused(client, elec):
    client.post(f"{_base(elec)}/init")
    res = _node(client, elec, kind="Theme", name="Again")
    assert (res.status_code, res.json()["detail"]) == (422, "graph has a theme node")


def test_an_edge_between_kinds_the_relation_does_not_connect_is_refused(client, graph, elec):
    res = _edge(client, elec, relation="COMPONENT_OF", from_node_id=graph["EV manufacturing"]["node_id"],
                to_node_id=graph["Inverter"]["node_id"])
    assert (res.status_code, res.json()["detail"]) == (422, "COMPONENT_OF does not allow BusinessActivity -> ProductTechnology")


def test_an_edge_with_a_relation_outside_the_vocabulary_is_refused(client, graph, elec):
    ends = {"from_node_id": graph["EV manufacturing"]["node_id"], "to_node_id": graph["Inverter"]["node_id"]}
    for relation in ("SELLS_TO", "SUPPLIES_TO"):  # not a relation at all; a relation of another store
        res = _edge(client, elec, relation=relation, **ends)
        assert (res.status_code, res.json()["detail"]) == (422, "unknown relation")


def test_a_relation_that_is_not_in_v1_is_refused(client, graph, elec):
    res = _edge(client, elec, relation="DEPENDS_ON", from_node_id=graph["EV manufacturing"]["node_id"],
                to_node_id=graph["Battery cell manufacturing"]["node_id"])
    assert (res.status_code, res.json()["detail"]) == (422, "relation DEPENDS_ON is not in V1")


def test_an_edge_refuses_a_numeric_relevance_and_a_backwards_window(client, graph, elec):
    ends = {"from_node_id": graph["EV manufacturing"]["node_id"], "to_node_id": graph["Inverter"]["node_id"]}
    assert _edge(client, elec, relevance=0.4, **ends).status_code == 422
    backwards = _edge(client, elec, effective_from="2026-06-01", effective_to="2026-01-01", **ends)
    assert backwards.status_code == 422
    assert len(client.get(_base(elec)).json()["edges"]) == 2


def test_an_edge_needs_two_different_existing_nodes(client, graph, elec):
    inverter = graph["Inverter"]["node_id"]
    unknown = _edge(client, elec, from_node_id="tgn_nope", to_node_id=inverter)
    assert (unknown.status_code, unknown.json()["detail"]) == (422, "unknown node")
    loop = _edge(client, elec, relation="COMPONENT_OF", from_node_id=inverter, to_node_id=inverter)
    assert (loop.status_code, loop.json()["detail"]) == (422, "self loop")


def test_a_proposed_edge_is_stored_once(client, graph, elec):
    ends = {"from_node_id": graph["EV manufacturing"]["node_id"], "to_node_id": graph["Inverter"]["node_id"]}
    first = _edge(client, elec, **ends)
    assert first.status_code == 201
    assert first.json()["edge_id"].startswith("tge_") and first.json()["status"] == "proposed"
    again = _edge(client, elec, **ends)
    assert (again.status_code, again.json()["detail"]) == (409, "edge exists")


def test_every_call_but_init_needs_a_graph(client, elec):
    for res in (client.get(_base(elec)), _node(client, elec),
                _edge(client, elec, from_node_id="tgn_a", to_node_id="tgn_b")):
        assert (res.status_code, res.json()["detail"]) == (404, "no graph")


def test_init_accepts_taxonomy_and_activity_names_longer_than_a_proposal_may_have(client, elec, tmp_path):
    store = TaxonomyStore(tmp_path / "long")
    act = ActivityDefinition(activity_id="act_long", name="A" * 300, in_scope_description=SCOPE, out_of_scope_description="y")
    tax = store.create("T" * 300, ThemeDefinition(name="T" * 300, description="d", activities=[act]), DerivationMethod.MANUAL)
    app.dependency_overrides[deps.get_taxonomy_store] = lambda: store
    assert client.post(_base(tax.taxonomy_id) + "/init").status_code == 201


def test_the_database_refuses_two_live_nodes_for_one_activity(client, elec):
    from sqlalchemy.exc import IntegrityError

    client.post(f"{_base(elec)}/init")
    [ev] = [n for n in client.get(_base(elec)).json()["nodes"] if n["activity_id"] == "act_ev"]
    with pytest.raises(IntegrityError), transaction() as session:
        session.add(ThemeGraphNodeModel(
            taxonomy_id=elec, taxonomy_version=1, node_id="tgn_dup", kind="BusinessActivity", name="dup",
            activity_id="act_ev", sources=[], status="proposed", proposer={"kind": "user", "id": "x"},
            proposed_at=ev["proposed_at"], methodology_version="m"))


def test_a_node_keeps_its_external_ids_and_cpa_code(client, elec):
    client.post(f"{_base(elec)}/init")
    res = _node(client, elec, external_ids=[{"scheme": "wikidata", "id": "Q12345"}, {"scheme": "eurovoc", "id": "4146"}],
                industry_codes=[{"scheme": "CPA", "code": "27.11"}])
    assert res.status_code == 201
    [node] = [n for n in client.get(_base(elec)).json()["nodes"] if n["name"] == "Inverter"]
    assert node["external_ids"] == [{"scheme": "wikidata", "id": "Q12345"}, {"scheme": "eurovoc", "id": "4146"}]
    assert node["industry_codes"] == [{"scheme": "CPA", "code": "27.11"}]


def test_a_node_keeps_its_hs_code(client, elec):
    client.post(f"{_base(elec)}/init")
    assert _node(client, elec, industry_codes=[{"scheme": "HS", "code": "7110.41"}]).status_code == 201
    [node] = [n for n in client.get(_base(elec)).json()["nodes"] if n["name"] == "Inverter"]
    assert node["industry_codes"] == [{"scheme": "HS", "code": "7110.41"}]


@pytest.mark.parametrize("external_id", [
    {"scheme": "wikidata", "id": "lithium"}, {"scheme": "wikidata", "id": "Q0"}, {"scheme": "wikidata", "id": "Q12\n"},
    {"scheme": "eurovoc", "id": "  "}, {"scheme": "dbpedia", "id": "x"}])
def test_a_bad_external_id_is_refused(client, elec, external_id):
    client.post(f"{_base(elec)}/init")
    assert _node(client, elec, external_ids=[external_id]).status_code == 422
    assert len(client.get(_base(elec)).json()["nodes"]) == 3


def test_the_same_external_id_twice_is_refused_but_two_of_one_scheme_are_fine(client, elec):
    client.post(f"{_base(elec)}/init")
    twice = _node(client, elec, external_ids=[{"scheme": "wikidata", "id": "Q1"}, {"scheme": "wikidata", "id": "Q1"}])
    assert (twice.status_code, twice.json()["detail"]) == (422, "duplicate external id")
    two = _node(client, elec, external_ids=[{"scheme": "wikidata", "id": "Q1"}, {"scheme": "wikidata", "id": "Q2"}])
    assert two.status_code == 201
    assert len(client.get(_base(elec)).json()["nodes"]) == 4


# --- slice 3: review, queue, ratified lock, entries, copy-forward ---------------------------------------------------

QUOTED = {"sources": [{"title": "IEA 2025", "quote": "Inverters convert DC to AC."}]}


def _review(client, elec, item_id, decision="approve", reason="ok"):
    return client.post(f"{_base(elec)}/review", json={"item_id": item_id, "decision": decision, "reason": reason})


def _approved_node(client, elec, name, kind="ProductTechnology"):
    node = _node(client, elec, name=name, kind=kind, **QUOTED).json()
    assert _review(client, elec, node["node_id"]).status_code == 200
    return node["node_id"]


def _ratify(elec):
    app.dependency_overrides[deps.get_taxonomy_store]().ratify(elec, 1, "tester")


def test_an_edge_needs_both_its_nodes_approved(client, graph, elec):
    a, inverter = graph["EV manufacturing"]["node_id"], graph["Inverter"]["node_id"]
    edge = _edge(client, elec, from_node_id=a, to_node_id=inverter).json()["edge_id"]
    res = _review(client, elec, edge)
    assert (res.status_code, res.json()["detail"]) == (409, f"edge needs approved nodes: {inverter}")


def test_an_approval_needs_a_source_quote_and_a_rejection_a_reason(client, graph, elec):
    inverter = _node(client, elec, name="Bare", sources=[]).json()["node_id"]
    approve = _review(client, elec, inverter)
    assert (approve.status_code, approve.json()["detail"]) == (422, "approve needs a source quote")
    reject = _review(client, elec, inverter, "reject", "  ")
    assert (reject.status_code, reject.json()["detail"]) == (422, "reject needs a reason")
    blank_quote = _node(client, elec, name="Blank", sources=[{"title": "t", "quote": " "}]).json()
    assert _review(client, elec, blank_quote["node_id"]).json()["detail"] == "approve needs a source quote"


def test_only_an_approver_reviews(client, graph, elec):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="ann", name="Ann", role="analyst")
    res = _review(client, elec, graph["Inverter"]["node_id"], "reject", "duplicate")
    assert res.status_code == 403
    assert {n["name"]: n["status"] for n in client.get(_base(elec)).json()["nodes"]}["Inverter"] == "proposed"


def test_a_review_records_the_caller_not_the_proposer(client, graph, elec):
    approved = _node(client, elec, name="Inverter 2", proposer={"kind": "user", "id": "somebody-else"}, **QUOTED).json()
    res = _review(client, elec, approved["node_id"], reason="matches IEA")
    body = res.json()
    assert res.status_code == 200 and body["status"] == "approved"
    assert (body["reviewed_by"], body["review_reason"]) == ("u_test", "matches IEA")
    assert body["reviewed_at"] is not None
    queued = [q["item"]["node_id"] for q in client.get(f"{_base(elec)}/queue").json() if q["item_type"] == "node"]
    assert approved["node_id"] not in queued and graph["Inverter"]["node_id"] in queued


def test_the_queue_lists_proposed_items_oldest_first(client, graph, elec):
    queue = client.get(f"{_base(elec)}/queue").json()
    assert sorted(q["item_type"] for q in queue) == ["edge", "node", "node"]
    assert queue[-1]["item"]["node_id"] == graph["Inverter"]["node_id"]
    assert {q["item"].get("name") for q in queue[:2]} - {None} == {"Battery cell manufacturing"}


def test_a_reviewed_item_can_still_be_rejected_but_never_decided_twice(client, graph, elec):
    inverter = _approved_node(client, elec, "Inverter 2")
    assert _review(client, elec, inverter, "approve").json()["detail"] == "already approved"
    rejected = _review(client, elec, inverter, "reject", "weak source")
    assert (rejected.status_code, rejected.json()["status"], rejected.json()["review_reason"]) == (200, "rejected", "weak source")
    for decision in ("reject", "approve"):
        again = _review(client, elec, inverter, decision)
        assert (again.status_code, again.json()["detail"]) == (409, "already rejected")


def test_a_node_with_approved_edges_cannot_be_rejected(client, elec):
    client.post(f"{_base(elec)}/init")
    ev = next(n for n in client.get(_base(elec)).json()["nodes"] if n["name"] == "EV manufacturing")["node_id"]
    product = _approved_node(client, elec, "Battery electric vehicle")
    edge = _edge(client, elec, relation="PRODUCES", from_node_id=ev, to_node_id=product, **QUOTED).json()["edge_id"]
    assert _review(client, elec, edge).status_code == 200
    includes = [e["edge_id"] for e in client.get(_base(elec)).json()["edges"] if e["to_node_id"] == ev]
    res = _review(client, elec, ev, "reject", "wrong")
    assert (res.status_code, res.json()["detail"]) == (409, f"node has approved edges: {', '.join(sorted([*includes, edge]))}")


def test_an_unknown_item_is_404(client, graph, elec):
    for item_id in ("tgn_nope", "tge_nope", "nope"):
        assert _review(client, elec, item_id).status_code == 404


def test_a_ratified_graph_is_read_only(client, graph, elec):
    _ratify(elec)
    for res in (_node(client, elec), _review(client, elec, graph["Inverter"]["node_id"], "reject", "x"),
                client.post(f"{_base(elec)}/init"),
                _edge(client, elec, from_node_id="tgn_nope", to_node_id="tgn_nope"),
                client.post(f"{_base(elec)}/entries", json={"kind": "boundary_case", **BODY, "body": BOUNDARY})):
        assert (res.status_code, res.json()["detail"]) == (409, f"taxonomy {elec} v1 is ratified; its graph is read-only")
    assert client.get(_base(elec)).status_code == 200 and client.get(f"{_base(elec)}/queue").status_code == 200


BOUNDARY = {"statement": "Pack assembly only", "verdict": "out", "reason": "no cells made"}


def _entry(client, elec, **fields):
    return client.post(f"{_base(elec)}/entries", json={"kind": "boundary_case", "body": BOUNDARY, **BODY, **fields})


def test_a_metric_pattern_hangs_on_an_activity_node(client, graph, elec):
    metric = {"metric": "capacity", "unit": "GW", "where_reported": "annual report"}
    theme = next(n for n in client.get(_base(elec)).json()["nodes"] if n["kind"] == "Theme")["node_id"]
    on_theme = _entry(client, elec, kind="metric_pattern", node_id=theme, body=metric)
    assert on_theme.status_code == 422
    assert _entry(client, elec, kind="metric_pattern", body=metric).status_code == 422  # no node at all
    ok = _entry(client, elec, kind="metric_pattern", node_id=graph["EV manufacturing"]["node_id"], body=metric)
    assert ok.status_code == 201 and ok.json()["entry_id"].startswith("tgk_") and ok.json()["status"] == "proposed"
    assert len(client.get(_base(elec)).json()["entries"]) == 1


def test_an_entry_body_must_fit_its_kind_and_its_node_must_exist(client, graph, elec):
    assert _entry(client, elec, body={"statement": "s"}).status_code == 422
    assert _entry(client, elec, body={**BOUNDARY, "extra": 1}).status_code == 422
    assert _entry(client, elec, node_id="tgn_nope").json()["detail"] == "unknown node"
    assert _entry(client, elec).status_code == 201  # a boundary case may hang on no node


def test_a_reference_company_must_exist(client, graph, elec):
    ref = {"expected": "in", "reason": "r"}
    missing = _entry(client, elec, kind="reference_company", body={"company_uuid": "00000000-0000-0000-0000-000000000000", **ref})
    assert (missing.status_code, missing.json()["detail"]) == (422, "unknown company")
    assert _entry(client, elec, kind="reference_company", body={"company_uuid": "not-a-uuid", **ref}).status_code == 422
    with transaction() as session:
        company = Company(name="Acme")
        session.add(company)
        session.flush()
        company_uuid = str(company.id)
    ok = _entry(client, elec, kind="reference_company", body={"company_uuid": company_uuid, **ref})
    assert ok.status_code == 201 and ok.json()["body"]["company_uuid"] == company_uuid
    assert len(client.get(_base(elec)).json()["entries"]) == 1


def _next_version(elec, activities):
    store = app.dependency_overrides[deps.get_taxonomy_store]()
    theme = store.get(elec, 1).theme
    return store.new_version(elec, theme.model_copy(update={"activities": activities}), DerivationMethod.MANUAL).version


def test_init_copies_the_earlier_graph_and_drops_removed_activities(client, graph, elec):
    v1 = client.get(_base(elec)).json()
    cell = next(n for n in v1["nodes"] if n["activity_id"] == "act_cell")["node_id"]
    cell_entry = _entry(client, elec, node_id=cell).json()["entry_id"]
    ev_entry = _entry(client, elec, node_id=graph["EV manufacturing"]["node_id"]).json()["entry_id"]
    store = app.dependency_overrides[deps.get_taxonomy_store]()
    ev = store.get(elec, 1).theme.activities[0]
    h2 = ActivityDefinition(activity_id="act_h2", name="Hydrogen trucks", in_scope_description=SCOPE, out_of_scope_description="y")
    version = _next_version(elec, [ev, h2])
    res = client.post(_base(elec, version) + "/init")
    assert res.status_code == 201
    body = res.json()
    assert body["copied_from_version"] == 1 and body["removed_nodes"] == [cell] and len(body["created_nodes"]) == 1
    v2 = client.get(_base(elec, version)).json()
    old = {n["node_id"]: n for n in v1["nodes"]}
    kept = [n for n in v2["nodes"] if n["node_id"] in old]
    assert len(v2["nodes"]) == len(old) - 1 + 1 and len(kept) == len(old) - 1
    assert all(n["status"] == old[n["node_id"]]["status"] for n in kept)
    assert not any(cell in (e["from_node_id"], e["to_node_id"]) for e in v2["edges"])
    assert [e["entry_id"] for e in v2["entries"]] == [ev_entry] and cell_entry not in [e["entry_id"] for e in v2["entries"]]
    [new] = [n for n in v2["nodes"] if n["activity_id"] == "act_h2"]
    assert new["status"] == "proposed" and new["node_id"] == body["created_nodes"][0]
    new_edge = [e for e in v2["edges"] if e["to_node_id"] == new["node_id"]]
    assert [(e["relation"], e["status"]) for e in new_edge] == [("INCLUDES_ACTIVITY", "proposed")]
    assert len(client.get(_base(elec)).json()["nodes"]) == len(old)  # v1 is untouched


def test_a_review_waits_for_a_concurrent_review_of_the_same_item(client, graph, elec):
    """A rejection committed while an approval is in flight must win: nothing leaves `rejected`."""
    inverter = graph["Inverter"]["node_id"]
    outcome = {}
    with transaction() as session:
        node = session.get(ThemeGraphNodeModel, (elec, 1, inverter), with_for_update=True)
        waiting = threading.Thread(target=lambda: outcome.update(res=_review(client, elec, inverter)))
        waiting.start()
        time.sleep(0.5)
        assert waiting.is_alive()  # blocked on the row lock, not yet decided
        node.status = "rejected"
    waiting.join(timeout=10)
    assert (outcome["res"].status_code, outcome["res"].json()["detail"]) == (409, "already rejected")


# --- slice 4: query_theme_graph ---------------------------------------------------------------------------

URL = "/api/semantic/query/theme-graph"
QUERY_BOUNDARY = {"statement": "s", "verdict": "out", "reason": "r"}


def _approve(client, elec, item_id):
    assert _review(client, elec, item_id).status_code == 200
    return item_id


def _build_elec_g(client, elec, *, m2_window=None, p4_edge=False, p4_entry=False, reject=(), extra_edges=(), m4=False):
    """The spec's ELEC-G: returns node ids by short name (T, S, A, B, P1..P4, M1..M3) and edge ids by label.
    `extra_edges` are approved (relation, from, to) edges; `m4` adds an approved InputMaterial with no edges."""
    assert client.post(f"{_base(elec)}/init").status_code == 201
    ids = {"T": None}
    for n in client.get(_base(elec)).json()["nodes"]:
        ids[{"Electrification": "T", "EV manufacturing": "A", "Battery cell manufacturing": "B"}[n["name"]]] = n["node_id"]

    def node(short, name, kind, approve=True):
        ids[short] = _node(client, elec, name=name, kind=kind, **QUOTED).json()["node_id"]
        return _approve(client, elec, ids[short]) if approve else ids[short]

    node("S", "Electric mobility", "SubTheme")
    node("P1", "Battery electric vehicle", "ProductTechnology")
    node("P2", "Battery cell", "ProductTechnology")
    node("M1", "Battery-grade lithium", "InputMaterial")
    node("M2", "Lithium ore", "InputMaterial")
    node("P3", "ICE powertrain", "ProductTechnology")
    node("M3", "Copper", "InputMaterial", approve=False)
    node("P4", "Hydrogen truck", "ProductTechnology", approve=False)
    if m4:
        node("M4", "Copper wire", "InputMaterial")
    edges = {}

    def edge(label, relation, start, end, approve=True, **fields):
        edges[label] = _edge(client, elec, relation=relation, from_node_id=ids[start], to_node_id=ids[end],
                             **QUOTED, **fields).json()["edge_id"]
        return _approve(client, elec, edges[label]) if approve else edges[label]

    approved_a = next(e["edge_id"] for e in client.get(_base(elec)).json()["edges"] if e["to_node_id"] == ids["A"])
    edges["T-A"] = approved_a
    edge("T-S", "HAS_SUBTHEME", "T", "S")
    edge("S-A", "INCLUDES_ACTIVITY", "S", "A")
    edge("A-P1", "PRODUCES", "A", "P1")
    edge("P2-P1", "COMPONENT_OF", "P2", "P1")
    edge("M1-P2", "INPUT_TO", "M1", "P2")
    edge("M2-M1", "PROCESSED_INTO", "M2", "M1", **({"effective_to": m2_window} if m2_window else {}))
    edge("P3-P1", "DISPLACED_BY", "P3", "P1")
    edge("M3-P2", "INPUT_TO", "M3", "P2", approve=False)
    if p4_edge:
        edge("P4-P1", "COMPONENT_OF", "P4", "P1", approve=False)
    for relation, start, end in extra_edges:
        edge(f"{start}-{end}-{relation}", relation, start, end)
    if p4_entry:
        _entry(client, elec, kind="boundary_case", node_id=ids["P4"], body=QUERY_BOUNDARY)
    assert _review(client, elec, ids["P4"], "reject", "out of scope").status_code == 200
    for label in reject:
        assert _review(client, elec, edges[label], "reject", "test").status_code == 200
    _ratify(elec)
    return ids, edges


def _query(client, elec, **body):
    return client.post(URL, json={"taxonomy_id": elec, **body})


def _distances(res, ids):
    by_id = {n["node_id"]: n for n in res.json()["nodes"]}
    return {name: by_id[i]["distance"] for name, i in ids.items() if i in by_id}


def test_the_ratified_graph_lists_approved_nodes_with_distance_and_path(client, elec):  # AC-24, AC-25
    ids, edges = _build_elec_g(client, elec)
    res = _query(client, elec)
    body = res.json()
    assert (res.status_code, body["version"], body["taxonomy_status"]) == (200, 1, "ratified")
    assert sorted(n["node_id"] for n in body["nodes"]) == sorted(ids[k] for k in ("T", "S", "A", "P1", "P2", "M1", "M2", "P3"))
    assert _distances(res, ids) == {"T": 0, "S": 0, "A": 1, "P1": 2, "P2": 3, "M1": 4, "M2": 5, "P3": None}
    paths = {n["node_id"]: n["path_to_theme"] for n in body["nodes"]}
    assert paths[ids["A"]] == [edges["T-A"]]
    assert paths[ids["M2"]] == [edges[k] for k in ("M2-M1", "M1-P2", "P2-P1", "A-P1", "T-A")]
    assert paths[ids["T"]] == [] and paths[ids["P3"]] == []


def test_include_proposed_adds_proposed_items_but_never_rejected_ones(client, elec):  # AC-26
    ids, _ = _build_elec_g(client, elec)
    res = _query(client, elec, include_proposed=True)
    distances = _distances(res, ids)
    assert (distances["M3"], distances["B"]) == (4, 1) and "P4" not in distances


def test_an_edge_outside_its_window_leaves_the_graph_on_that_date(client, elec):  # AC-27, AC-53
    ids, _ = _build_elec_g(client, elec, m2_window="2026-01-31")
    after = _query(client, elec, as_of="2026-02-01")
    assert "PROCESSED_INTO" not in [e["relation"] for e in after.json()["edges"]]
    assert _distances(after, ids)["M2"] is None
    before = _query(client, elec, as_of="2026-01-15")
    assert "PROCESSED_INTO" in [e["relation"] for e in before.json()["edges"]]
    assert _distances(before, ids)["M2"] == 5
    assert before.json()["provenance"]["as_of"] == "2026-01-15"


def test_no_ratified_graph_and_no_graph_are_404(client, elec):  # AC-28
    res = _query(client, elec, version=1)  # before init
    assert (res.status_code, res.json()["detail"]) == (404, "no graph")
    assert client.post(f"{_base(elec)}/init").status_code == 201
    res = _query(client, elec)
    assert (res.status_code, res.json()["detail"]) == (404, f"no ratified graph for {elec}")
    _ratify(elec)  # version 1 is ratified and has a graph: an unknown id still has none
    res = client.post(URL, json={"taxonomy_id": "tax_none"})
    assert (res.status_code, res.json()["detail"]) == (404, "no ratified graph for tax_none")


def test_a_draft_version_is_served_with_a_warning(client, elec):  # AC-48
    assert client.post(f"{_base(elec)}/init").status_code == 201
    res = _query(client, elec, version=1)
    body = res.json()
    assert (res.status_code, body["taxonomy_status"]) == (200, "draft")
    assert body["provenance"]["warnings"] == ["graph of draft taxonomy v1"]


def test_an_edge_to_a_rejected_node_is_not_returned(client, elec):  # AC-49
    ids, _ = _build_elec_g(client, elec, p4_edge=True)
    res = _query(client, elec, include_proposed=True)
    assert ids["P4"] not in [e["from_node_id"] for e in res.json()["edges"]]


def test_an_entry_on_a_rejected_node_is_not_returned(client, elec):  # AC-56
    _build_elec_g(client, elec, p4_entry=True)
    assert _query(client, elec, include_proposed=True).json()["entries"] == []


def test_the_version_defaults_to_the_highest_ratified_one_with_a_graph(client, elec):
    _build_elec_g(client, elec)
    assert _query(client, elec).json()["version"] == 1


def test_equal_weights_prefer_fewer_edges_then_the_smaller_edge_id():
    def edge(edge_id, relation, start, end):
        return GraphEdge.model_construct(edge_id=edge_id, relation=relation, from_node_id=start, to_node_id=end)

    edges = [edge("e9", "INCLUDES_ACTIVITY", "T", "A"), edge("e1", "HAS_SUBTHEME", "T", "S"),
             edge("e2", "INCLUDES_ACTIVITY", "S", "A"), edge("e7", "PRODUCES", "A", "P"), edge("e5", "PRODUCES", "A", "P2"),
             edge("e4", "COMPONENT_OF", "P2", "Q"), edge("e3", "COMPONENT_OF", "P", "Q"),
             edge("e8", "DISPLACED_BY", "Q", "N")]
    paths = theme_paths("T", edges)
    assert paths["A"] == (1, ["e9"])  # one edge beats two of the same weight
    assert paths["Q"] == (3, ["e3", "e7", "e9"])  # via P: e3 < e4
    assert "N" not in paths  # a negative relation never carries distance


# --- slice 5: pathways on query_themes --------------------------------------------------------------------------


@pytest.fixture
def themes(pg, elec, monkeypatch, tmp_path):
    """`themes(version=..., matches=...)` makes a completed theme run for company `c` on ELEC and queries `query_themes`."""
    from arp.db.runs import RunStore
    from arp.research.pipeline import create_theme_run

    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("ARP_NEO4J_URI", "")
    get_settings.cache_clear()
    settings = get_settings()
    run_store = RunStore(pg, settings.runs_dir)

    def query(version, matches):
        run_id = create_theme_run(ThemeDefinition(name="E", description="d"), [], settings, run_store,
                                  taxonomy_id=elec, taxonomy_version=version)
        manifest = run_store.load_manifest(run_id)
        manifest.status = JobStatus.COMPLETED
        run_store.save_manifest(manifest)
        run_store.append_result(run_id, {"_key": "c", "company_matches": [
            {"company_id": "c", "name": "C", "activity_id": a, "verdict": v, "exposure_estimate": tier}
            for a, v, tier in matches]})
        res = TestClient(app).post("/api/semantic/query/themes", json={"taxonomy_id": elec, "include_exposures": True})
        assert res.status_code == 200
        body = res.json()
        return run_id, body["exposures"], body["provenance"]["warnings"]

    yield query
    get_settings.cache_clear()


C_MATCHES = [("act_ev", "include", "significant"), ("act_cell", "exclude", None)]


def test_a_company_exposure_lists_the_path_of_its_included_activity(client, elec, themes):  # AC-29, AC-51
    _, edges = _build_elec_g(client, elec)
    _, exposures, _ = themes(1, C_MATCHES)
    [c] = exposures
    [pathway] = c["pathways"]
    assert (pathway["activity_id"], pathway["distance"], pathway["path"]) == ("act_ev", 1, [edges["T-A"]])
    assert (c["exposure_tier"], c["supply_chain"], c["io_indirect"]) == ("significant", None, None)


def test_a_run_without_a_taxonomy_version_has_no_pathways(client, elec, themes):  # AC-31
    _build_elec_g(client, elec)
    run_id, [c], warnings = themes(None, C_MATCHES)
    assert c["pathways"] == [] and f"run {run_id} has no taxonomy version; no pathways" in warnings


def test_a_version_without_a_graph_has_no_pathways(client, elec, themes):  # AC-32
    _, [c], warnings = themes(1, C_MATCHES)
    assert c["pathways"] == [] and f"taxonomy {elec} v1 has no graph; no pathways" in warnings


def test_an_included_activity_without_an_approved_node_is_skipped_with_a_warning(client, elec, themes):  # AC-54
    _build_elec_g(client, elec)
    version = _next_version(elec, app.dependency_overrides[deps.get_taxonomy_store]().get(elec, 1).theme.activities)
    assert client.post(_base(elec, version) + "/init").status_code == 201
    _, [c], warnings = themes(version, [("act_cell", "include", "minor")])
    assert c["pathways"] == [] and "activity act_cell has no approved node; no pathway" in warnings


def test_an_activity_node_that_cannot_reach_the_theme_still_gets_a_pathway(client, elec, themes):  # AC-55
    ids, _ = _build_elec_g(client, elec, reject=("T-A", "S-A"))
    _, [c], _ = themes(1, C_MATCHES)
    assert [(p["activity_id"], p["node_id"], p["distance"], p["path"]) for p in c["pathways"]] == [
        ("act_ev", ids["A"], None, [])]


# --- slice 6: `arp theme-graph` export and import --------------------------------------------------------------------

V1_RELATIONS = {"HAS_SUBTHEME", "INCLUDES_ACTIVITY", "PRODUCES", "PROVIDES_SERVICE", "USES_TECHNOLOGY", "INPUT_TO",
                "COMPONENT_OF", "PROCESSED_INTO", "USED_IN", "ENABLES", "CONTRIBUTES_TO", "DRIVES_DEMAND_FOR",
                "SUBSTITUTES_FOR", "DISPLACED_BY"}


@pytest.fixture
def cli(elec, monkeypatch, tmp_path):
    """Runs `arp theme-graph <args>` on the test's taxonomy store; returns the result."""
    store = app.dependency_overrides[deps.get_taxonomy_store]()
    monkeypatch.setattr("arp.cli.theme_graph._taxonomy_store", lambda: store)
    return lambda *args: CliRunner().invoke(theme_graph_app, [str(a) for a in args])


def _v2(elec):
    """Taxonomy version 2 (a draft) with the activities of version 1 and no graph."""
    return _next_version(elec, app.dependency_overrides[deps.get_taxonomy_store]().get(elec, 1).theme.activities)


def _export(cli, elec, out, *extra):
    res = cli("export", elec, 1, "--out", out, *extra)
    assert res.exit_code == 0, res.output
    return out


def test_export_writes_every_item_with_its_stored_status(client, elec, cli, tmp_path):  # AC-33
    _build_elec_g(client, elec)
    data = json.loads(_export(cli, elec, tmp_path / "g.json").read_text())
    assert data["format"] == "arp-theme-graph/1" and (data["taxonomy_id"], data["version"]) == (elec, 1)
    assert (len(data["nodes"]), len(data["edges"])) == (11, 10)
    status = {n["name"]: n["status"] for n in data["nodes"]}
    assert (status["Hydrogen truck"], status["Copper"]) == ("rejected", "proposed")
    assert [n["node_id"] for n in data["nodes"]] == sorted(n["node_id"] for n in data["nodes"])


def test_export_of_a_version_without_a_graph_says_no_graph(elec, cli, tmp_path):
    res = cli("export", elec, 1, "--out", tmp_path / "g.json")
    assert res.exit_code == 1 and "no graph" in res.output and not (tmp_path / "g.json").exists()


def test_import_adds_everything_as_proposed_with_new_ids(client, elec, cli, tmp_path):  # AC-34
    ids, edges = _build_elec_g(client, elec)
    path = _export(cli, elec, tmp_path / "g.json")
    _v2(elec)
    res = cli("import", elec, 2, path)
    assert (res.exit_code, res.output.strip()) == (0, "imported 11 nodes, 10 edges, 0 entries")
    assert len(client.get(f"{_base(elec, 2)}/queue").json()) == 21
    v2 = client.get(_base(elec, 2)).json()
    assert not {n["node_id"] for n in v2["nodes"]} & set(ids.values())
    assert not {e["edge_id"] for e in v2["edges"]} & set(edges.values())
    assert {n["status"] for n in v2["nodes"]} == {"proposed"}


def test_import_repoints_entries_to_the_new_node_ids(client, elec, cli, tmp_path):
    ids, _ = _build_elec_g(client, elec, p4_entry=True)
    path = _export(cli, elec, tmp_path / "g.json")
    _v2(elec)
    assert cli("import", elec, 2, path).output.strip() == "imported 11 nodes, 10 edges, 1 entries"
    v2 = client.get(_base(elec, 2)).json()
    hydrogen = next(n["node_id"] for n in v2["nodes"] if n["name"] == "Hydrogen truck")
    assert [e["node_id"] for e in v2["entries"]] == [hydrogen] and hydrogen != ids["P4"]


def test_a_bad_relation_writes_nothing(client, elec, cli, tmp_path):  # AC-35
    _build_elec_g(client, elec)
    path = _export(cli, elec, tmp_path / "g.json")
    data = json.loads(path.read_text())
    data["edges"][-1]["relation"] = "SELLS_TO"
    path.write_text(json.dumps(data))
    _v2(elec)
    res = cli("import", elec, 2, path)
    assert res.exit_code == 1 and "unknown relation" in res.output
    missing = client.get(_base(elec, 2))
    assert (missing.status_code, missing.json()["detail"]) == (404, "no graph")


def test_a_file_of_another_format_is_refused(client, elec, cli, tmp_path):  # AC-36
    path = tmp_path / "other.json"
    path.write_text(json.dumps({"format": "other/1", "nodes": []}))
    _v2(elec)
    res = cli("import", elec, 2, path)
    assert res.exit_code == 1 and "unsupported format" in res.output


def test_import_into_a_started_graph_maps_the_theme_node_and_refuses_taken_activities(client, elec, cli, tmp_path):
    _build_elec_g(client, elec)
    path = _export(cli, elec, tmp_path / "g.json")
    _v2(elec)
    assert client.post(f"{_base(elec, 2)}/init").status_code == 201
    before = client.get(_base(elec, 2)).json()
    res = cli("import", elec, 2, path)
    assert res.exit_code == 1 and "activity node exists" in res.output
    assert client.get(_base(elec, 2)).json() == before  # all or nothing

    data = json.loads(path.read_text())
    theme, = (n for n in data["nodes"] if n["kind"] == "Theme")
    sub = next(n for n in data["nodes"] if n["kind"] == "SubTheme")
    edge = next(e for e in data["edges"] if e["relation"] == "HAS_SUBTHEME")
    path.write_text(json.dumps({"format": "arp-theme-graph/1", "nodes": [theme, sub], "edges": [edge], "entries": []}))
    assert cli("import", elec, 2, path).output.strip() == "imported 1 nodes, 1 edges, 0 entries"
    after = client.get(_base(elec, 2)).json()
    assert [n["kind"] for n in after["nodes"]].count("Theme") == 1
    new_sub = next(n for n in after["nodes"] if n["kind"] == "SubTheme")
    assert any(e["relation"] == "HAS_SUBTHEME" and e["to_node_id"] == new_sub["node_id"] for e in after["edges"])


def test_import_into_a_ratified_version_is_refused(client, elec, cli, tmp_path):
    _build_elec_g(client, elec)
    path = _export(cli, elec, tmp_path / "g.json")
    res = cli("import", elec, 1, path)
    assert res.exit_code == 1 and "is ratified; its graph is read-only" in res.output


def _turtle(cli, elec, tmp_path):
    from rdflib import Graph

    g = Graph()
    g.parse(_export(cli, elec, tmp_path / "g.ttl", "--format", "turtle"), format="turtle")
    return g


def test_turtle_holds_the_approved_graph_only(client, elec, cli, tmp_path):  # AC-59, AC-62
    from rdflib import OWL, RDF, SKOS, Literal, URIRef

    ids, _ = _build_elec_g(client, elec)
    g = _turtle(cli, elec, tmp_path)
    iri = lambda short: URIRef(f"urn:arp:theme-graph:{elec}:1:{ids[short]}")  # noqa: E731
    concepts = set(g.subjects(RDF.type, SKOS.Concept))
    assert concepts == {iri(k) for k in ("T", "S", "A", "P1", "P2", "M1", "M2", "P3")}
    relations = [(s, p, o) for s, p, o in g if str(p).removeprefix("urn:arp:ontology:") in V1_RELATIONS]
    assert len(relations) == 8
    assert (iri("P2"), URIRef("urn:arp:ontology:COMPONENT_OF"), iri("P1")) in g
    assert (iri("P1"), SKOS.prefLabel, Literal("Battery electric vehicle")) in g
    left_out = {iri(k) for k in ("B", "M3", "P4")}
    assert not left_out & (set(g.subjects()) | set(g.objects()))
    classes = {str(s).removeprefix("urn:arp:ontology:") for s in g.subjects(RDF.type, OWL.Class)}
    assert classes == {"Theme", "SubTheme", "BusinessActivity", "ProductTechnology", "InputMaterial", "Application"}
    properties = {str(s).removeprefix("urn:arp:ontology:") for s in g.subjects(RDF.type, OWL.ObjectProperty)}
    assert properties == V1_RELATIONS


def test_turtle_carries_labels_codes_and_external_ids(client, elec, cli, tmp_path):  # AC-60
    from rdflib import SKOS, Literal, URIRef

    client.post(f"{_base(elec)}/init")
    node = _node(client, elec, name="Electric vehicle", synonyms=["EV"], abbreviations=["BEV"],
                 translations={"de": "Elektrofahrzeug"}, definition="A car with a battery.",
                 external_ids=[{"scheme": "wikidata", "id": "Q12345"}, {"scheme": "eurovoc", "id": "4146"}],
                 industry_codes=[{"scheme": "CPA", "code": "29.10"}], **QUOTED).json()["node_id"]
    _approve(client, elec, node)
    g = _turtle(cli, elec, tmp_path)
    iri = URIRef(f"urn:arp:theme-graph:{elec}:1:{node}")
    assert list(g.objects(iri, SKOS.exactMatch)) == [URIRef("http://www.wikidata.org/entity/Q12345")]
    assert set(g.objects(iri, SKOS.notation)) == {Literal("CPA:29.10"), Literal("eurovoc:4146")}
    assert set(g.objects(iri, SKOS.prefLabel)) == {Literal("Electric vehicle"), Literal("Elektrofahrzeug", lang="de")}
    assert set(g.objects(iri, SKOS.altLabel)) == {Literal("EV"), Literal("BEV")}
    assert list(g.objects(iri, SKOS.definition)) == [Literal("A car with a battery.")]


def test_turtle_export_without_rdflib_says_which_extra_to_install(client, elec, cli, tmp_path, monkeypatch):  # AC-63
    _build_elec_g(client, elec)
    monkeypatch.setitem(sys.modules, "rdflib", None)  # an import now raises ImportError
    res = cli("export", elec, 1, "--format", "turtle", "--out", tmp_path / "g.ttl")
    assert res.exit_code == 1 and 'turtle export needs the rdf extra: pip install "arp[rdf]"' in res.output
    assert not (tmp_path / "g.ttl").exists()


# --- slice 7: `arp theme-graph check` -------------------------------------------------------------------------------


def _check(cli, elec):
    res = cli("check", elec, 1)
    return res.exit_code, [line for line in res.output.splitlines() if line.strip()]


def _ids(ids, *shorts):
    return ", ".join(sorted(ids[s] for s in shorts))


def test_a_consistent_graph_passes_with_one_summary_line(client, elec, cli):  # AC-64
    _build_elec_g(client, elec)
    assert _check(cli, elec) == (0, ["checked 8 nodes, 8 edges; violations: 0; warnings: 0"])


def test_a_cycle_over_one_relation_is_a_violation(client, elec, cli):  # AC-65
    ids, _ = _build_elec_g(client, elec, extra_edges=[("COMPONENT_OF", "P1", "P2")])
    assert _check(cli, elec) == (1, [f"violation cycle COMPONENT_OF {_ids(ids, 'P1', 'P2')}",
                                     "checked 8 nodes, 9 edges; violations: 1; warnings: 0"])


def test_a_cycle_lists_every_node_of_its_strongly_connected_set_once(client, elec, cli):
    ids, _ = _build_elec_g(client, elec, extra_edges=[("INPUT_TO", "M1", "M2"), ("INPUT_TO", "M2", "M1"),
                                                      ("COMPONENT_OF", "P1", "P2")])
    code, lines = _check(cli, elec)
    assert code == 1 and f"violation cycle INPUT_TO {_ids(ids, 'M1', 'M2')}" in lines
    assert sum(line.startswith("violation cycle") for line in lines) == 2


def test_two_nodes_displacing_each_other_are_a_violation(client, elec, cli):  # AC-66
    ids, _ = _build_elec_g(client, elec, extra_edges=[("DISPLACED_BY", "P1", "P3")])
    assert _check(cli, elec) == (1, [f"violation mutual DISPLACED_BY {_ids(ids, 'P1', 'P3')}",
                                     "checked 8 nodes, 9 edges; violations: 1; warnings: 0"])


def test_a_negative_edge_beside_a_physical_one_is_a_contradiction(client, elec, cli):  # AC-67
    ids, _ = _build_elec_g(client, elec, extra_edges=[("SUBSTITUTES_FOR", "P2", "P1")])
    assert _check(cli, elec) == (1, [f"violation contradiction SUBSTITUTES_FOR COMPONENT_OF {_ids(ids, 'P1', 'P2')}",
                                     "checked 8 nodes, 9 edges; violations: 1; warnings: 0"])


def test_a_node_in_two_mutual_pairs_gives_one_line_per_pair(client, elec, cli):
    """P1 displaces and is displaced by P3 and by P2; P2 is also a component of P1, so P1-P2 contradicts as well."""
    ids, _ = _build_elec_g(client, elec, extra_edges=[("DISPLACED_BY", "P1", "P3"), ("DISPLACED_BY", "P1", "P2"),
                                                      ("DISPLACED_BY", "P2", "P1")])
    assert _check(cli, elec) == (1, sorted([
        f"violation contradiction DISPLACED_BY COMPONENT_OF {_ids(ids, 'P1', 'P2')}",
        f"violation mutual DISPLACED_BY {_ids(ids, 'P1', 'P2')}",
        f"violation mutual DISPLACED_BY {_ids(ids, 'P1', 'P3')}",
    ]) + ["checked 8 nodes, 11 edges; violations: 3; warnings: 0"])


def test_a_node_in_two_contradicting_pairs_gives_one_line_per_pair(client, elec, cli):
    """P1 is a whole of P2 and P3 and is substituted for by both; P3 is also displaced by P1."""
    ids, _ = _build_elec_g(client, elec, extra_edges=[("SUBSTITUTES_FOR", "P2", "P1"), ("COMPONENT_OF", "P3", "P1"),
                                                      ("SUBSTITUTES_FOR", "P3", "P1")])
    assert _check(cli, elec) == (1, sorted([
        f"violation contradiction DISPLACED_BY COMPONENT_OF {_ids(ids, 'P1', 'P3')}",
        f"violation contradiction SUBSTITUTES_FOR COMPONENT_OF {_ids(ids, 'P1', 'P2')}",
        f"violation contradiction SUBSTITUTES_FOR COMPONENT_OF {_ids(ids, 'P1', 'P3')}",
    ]) + ["checked 8 nodes, 11 edges; violations: 3; warnings: 0"])


def test_an_edge_the_reasoner_infers_is_not_a_contradiction(client, elec, cli):
    """P3 COMPONENT_OF P2 and P2 COMPONENT_OF P1 make OWL RL infer P3 COMPONENT_OF P1, but P3 and P1 are joined by a
    stored negative edge only (P3 DISPLACED_BY P1)."""
    _build_elec_g(client, elec, extra_edges=[("COMPONENT_OF", "P3", "P2")])
    assert _check(cli, elec) == (0, ["checked 8 nodes, 9 edges; violations: 0; warnings: 0"])


def test_an_approved_node_with_no_distance_is_a_warning(client, elec, cli):  # AC-68
    ids, _ = _build_elec_g(client, elec, m4=True)
    assert _check(cli, elec) == (0, [f"warning unreachable {ids['M4']}",
                                     "checked 9 nodes, 8 edges; violations: 0; warnings: 1"])


def test_unreachable_agrees_with_the_distance_of_the_graph_query(client, elec, cli):
    ids, _ = _build_elec_g(client, elec, m4=True)
    nodes = client.post("/api/semantic/query/theme-graph", json={"taxonomy_id": elec, "version": 1}).json()["nodes"]
    no_distance = {n["node_id"] for n in nodes if n["distance"] is None}
    _, lines = _check(cli, elec)
    assert {line.split()[-1] for line in lines if line.startswith("warning unreachable")} == no_distance - {ids["P3"]}


def test_a_version_without_a_graph_says_no_graph(elec, cli):  # AC-69
    res = cli("check", elec, 1)
    assert res.exit_code == 1 and "no graph" in res.output


def test_check_without_pyshacl_says_which_extra_to_install(elec, cli, monkeypatch):  # AC-70
    monkeypatch.setitem(sys.modules, "pyshacl", None)  # an import now raises ImportError
    res = cli("check", elec, 1)
    assert res.exit_code == 1 and 'consistency check needs the rdf extra: pip install "arp[rdf]"' in res.output
    assert "no graph" not in res.output


def test_the_check_changes_nothing(client, elec, cli, tmp_path):  # AC-71
    _build_elec_g(client, elec, extra_edges=[("COMPONENT_OF", "P1", "P2")])
    _export(cli, elec, tmp_path / "a.json")
    assert _check(cli, elec)[0] == 1
    _export(cli, elec, tmp_path / "b.json")
    assert (tmp_path / "a.json").read_bytes() == (tmp_path / "b.json").read_bytes()
