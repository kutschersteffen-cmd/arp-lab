"""theme-graph-view slice 1: the trace of a theme graph around one node (spec rows AC-1 to AC-13).

The trace itself is checked on in-memory graphs; the route (422, 404, defaults) through the app on real Postgres.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from arp.api.main import app
from arp.domains.rd_lab.theme_graph import OPEN_PAIRS, NotFound
from arp.domains.rd_lab.theme_graph_models import Graph, GraphEdge, GraphNode
from arp.domains.rd_lab.theme_graph_trace import FLOW, NOT_TRACED, trace_graph
from tests.test_theme_graph_pg import BODY, _base, elec  # noqa: F401  (fixture)

TODAY = date(2026, 12, 6)
NOW = datetime(2026, 12, 6)
KIND = {"Theme": "Theme", "App": "Application", "Tech": "ProductTechnology", "Act": "BusinessActivity", "Mat": "InputMaterial"}
# name: (kind, status)
G1_NODES = {
    "Electrolysers": ("Theme", "approved"), "Green hydrogen production": ("App", "approved"),
    "Grid balancing services": ("App", "proposed"), "PEM electrolyser stack": ("Tech", "approved"),
    "Catalyst-coated membrane": ("Tech", "approved"), "Porous transport layer": ("Tech", "proposed"),
    "Bipolar plate": ("Tech", "approved"), "Alkaline electrolyser stack": ("Tech", "approved"),
    "PEM stack manufacturing": ("Act", "approved"), "Stack component supply": ("Act", "proposed"),
    "Iridium": ("Mat", "approved"), "Platinum": ("Mat", "approved"), "PFSA ionomer": ("Mat", "proposed"),
    "Titanium": ("Mat", "approved"), "Ruthenium": ("Mat", "rejected"),
}
G1_EDGES = [
    ("Iridium", "Catalyst-coated membrane", "INPUT_TO", "approved"), ("Platinum", "Catalyst-coated membrane", "INPUT_TO", "approved"),
    ("PFSA ionomer", "Catalyst-coated membrane", "INPUT_TO", "proposed"), ("Titanium", "Bipolar plate", "INPUT_TO", "approved"),
    ("Titanium", "Porous transport layer", "INPUT_TO", "proposed"), ("Stack component supply", "Bipolar plate", "PRODUCES", "proposed"),
    ("Catalyst-coated membrane", "PEM electrolyser stack", "COMPONENT_OF", "approved"),
    ("Bipolar plate", "PEM electrolyser stack", "COMPONENT_OF", "approved"),
    ("Porous transport layer", "PEM electrolyser stack", "COMPONENT_OF", "proposed"),
    ("PEM stack manufacturing", "PEM electrolyser stack", "PRODUCES", "approved"),
    ("PEM electrolyser stack", "Green hydrogen production", "USED_IN", "approved"),
    ("PEM electrolyser stack", "Grid balancing services", "USED_IN", "proposed"),
    ("Green hydrogen production", "Electrolysers", "CONTRIBUTES_TO", "approved"),
    ("Grid balancing services", "Electrolysers", "CONTRIBUTES_TO", "proposed"),
    ("Electrolysers", "PEM stack manufacturing", "INCLUDES_ACTIVITY", "approved"),
    ("Alkaline electrolyser stack", "PEM electrolyser stack", "SUBSTITUTES_FOR", "approved"),
    ("Ruthenium", "Catalyst-coated membrane", "INPUT_TO", "rejected"),
]
PROVENANCE = {"sources": [], "proposer": {"kind": "user", "id": "u"}, "proposed_at": NOW, "reviewed_by": None, "reviewed_at": None,
              "review_reason": None, "methodology_version": "m1", "effective_from": None, "effective_to": None}


def graph(nodes: dict, edges: list) -> Graph:
    """Node and edge ids are the names, so a test reads `steps["Iridium"]`."""
    return Graph(
        taxonomy_id="tax", version=1, taxonomy_status="draft", entries=[],
        nodes=[GraphNode(node_id=name, kind=KIND.get(kind, kind), name=name, definition="", synonyms=[], abbreviations=[],
                         translations={}, industry_codes=[], external_ids=[], activity_id=None, status=status, **PROVENANCE)
               for name, (kind, status) in nodes.items()],
        edges=[GraphEdge(edge_id=f"{a}>{b}", relation=rel, from_node_id=a, to_node_id=b, specificity=None, dependency=None,
                         substitutability=None, geography=[], status=status, **PROVENANCE) for a, b, rel, status in edges])


@pytest.fixture
def g1() -> Graph:
    return graph(G1_NODES, G1_EDGES)


def by_step(result) -> dict[int, set[str]]:
    steps: dict[int, set[str]] = {}
    for n in result.nodes:
        steps.setdefault(n.step, set()).add(n.name)
    return steps


def trace(g, focus="PEM electrolyser stack", direction="both", depth=2, proposed=True):
    return trace_graph(g, focus, direction, depth, proposed, TODAY)


def test_default_trace_of_the_stack(g1):  # AC-1
    r = trace(g1)
    assert (len(r.nodes), len(r.edges), r.more, r.focus) == (13, 14, {}, "PEM electrolyser stack")
    assert by_step(r) == {
        -2: {"Iridium", "Platinum", "PFSA ionomer", "Titanium", "Stack component supply"},
        -1: {"Bipolar plate", "Catalyst-coated membrane", "PEM stack manufacturing", "Porous transport layer"},
        0: {"PEM electrolyser stack"}, 1: {"Grid balancing services", "Green hydrogen production"}, 2: {"Electrolysers"}}
    assert next(n for n in r.nodes if n.step == 0).distance == 2


def test_depth_one(g1):  # AC-2
    r = trace(g1, depth=1)
    assert (len(r.nodes), len(r.edges)) == (7, 6)
    assert set(by_step(r)) == {-1, 0, 1}


def test_up_approved_only(g1):  # AC-3
    r = trace(g1, direction="up", depth=3, proposed=False)
    assert (len(r.nodes), len(r.edges)) == (7, 6)
    assert by_step(r) == {-2: {"Iridium", "Platinum", "Titanium"},
                          -1: {"Bipolar plate", "Catalyst-coated membrane", "PEM stack manufacturing"}, 0: {"PEM electrolyser stack"}}
    assert {n.status for n in r.nodes} | {e.status for e in r.edges} == {"approved"}


def test_down(g1):  # AC-4
    r = trace(g1, direction="down", depth=3)
    assert (len(r.nodes), len(r.edges)) == (4, 4)
    assert by_step(r) == {0: {"PEM electrolyser stack"}, 1: {"Grid balancing services", "Green hydrogen production"},
                          2: {"Electrolysers"}}


def test_from_the_theme_structure_is_not_walked(g1):  # AC-5
    r = trace(g1, "Electrolysers", "up", 3)
    assert (len(r.nodes), len(r.edges)) == (8, 8)
    assert by_step(r)[-3] == {"Bipolar plate", "Catalyst-coated membrane", "PEM stack manufacturing", "Porous transport layer"}


def test_negative_and_rejected_never_shown(g1):  # AC-6
    r = trace(g1, depth=3)
    names = {n.name for n in r.nodes}
    assert not names & {"Alkaline electrolyser stack", "Ruthenium"}
    assert "SUBSTITUTES_FOR" not in {e.relation for e in r.edges}


@pytest.mark.parametrize("focus, proposed", [("Ruthenium", True), ("Stack component supply", False), ("nope", True)])
def test_focus_must_be_visible(g1, focus, proposed):  # AC-7
    with pytest.raises(NotFound, match="node not found"):
        trace(g1, focus, proposed=proposed)


def test_approved_only_distances(g1):  # AC-9
    r = trace(g1, proposed=False)
    distance = {n.name: n.distance for n in r.nodes}
    assert (distance["Catalyst-coated membrane"], distance["Electrolysers"], distance["PEM electrolyser stack"]) == (3, 0, 2)


def test_a_cycle_ties_to_upstream():  # AC-11
    g = graph({"T": ("Theme", "approved"), "X": ("Tech", "approved"), "Y": ("Tech", "approved")},
              [("X", "Y", "COMPONENT_OF", "approved"), ("Y", "X", "COMPONENT_OF", "approved")])
    r = trace(g, "X")
    assert {n.name: n.step for n in r.nodes} == {"X": 0, "Y": -1}
    assert len(r.edges) == 2


def test_cap_per_step():  # AC-12
    mats = {f"M{i:02d}": ("Mat", "approved") for i in range(1, 56)}
    g = graph({"T": ("Theme", "approved"), "F": ("Tech", "approved"), **mats}, [(m, "F", "INPUT_TO", "approved") for m in mats])
    r = trace(g, "F", depth=1)
    assert sorted(n.name for n in r.nodes if n.step == -1) == [f"M{i:02d}" for i in range(1, 51)]
    assert (r.more, len(r.edges)) == ({"-1": 5}, 50)


def test_every_relation_has_a_flow_decision():  # AC-13
    assert set(FLOW) | NOT_TRACED == set(OPEN_PAIRS)
    assert not set(FLOW) & NOT_TRACED
    forward = {r for r, d in FLOW.items() if d == "forward"}
    assert forward == {"INPUT_TO", "COMPONENT_OF", "PROCESSED_INTO", "PRODUCES", "PROVIDES_SERVICE", "USED_IN", "ENABLES",
                       "CONTRIBUTES_TO"}
    assert set(FLOW) - forward == {"USES_TECHNOLOGY", "DRIVES_DEMAND_FOR"}


@pytest.fixture
def client(elec):  # noqa: F811
    return TestClient(app)


def test_route_defaults_and_errors(client, elec):  # noqa: F811  # AC-7, AC-8, AC-10, AC-14
    assert client.post(f"{_base(elec)}/init").status_code == 201
    graph_ = client.get(_base(elec)).json()
    theme = next(n for n in graph_["nodes"] if n["kind"] == "Theme")["node_id"]
    ok = client.get(f"{_base(elec)}/trace", params={"node": theme})
    assert ok.status_code == 200 and ok.json()["focus"] == theme
    assert [client.get(f"{_base(elec)}/trace", params={"node": theme, "depth": d}).status_code for d in (0, 4)] == [422, 422]
    missing = client.get(f"{_base(elec)}/trace", params={"node": "nope"})
    assert (missing.status_code, missing.json()["detail"]) == (404, "node not found")
    nothing = client.get(f"{_base(elec, 2)}/trace", params={"node": theme})
    assert nothing.status_code == 404
    unknown = client.get("/api/theme-graph/nope/1/trace", params={"node": theme})
    assert (unknown.status_code, unknown.json()["detail"]) == (404, "unknown taxonomy version")
