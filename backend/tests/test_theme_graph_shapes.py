"""The relation lists in `theme_graph_shapes.ttl` match the families of the ontology (spec theme-knowledge-graph,
slice 7). The shapes file repeats them as plain text; this test fails when one drifts."""

from __future__ import annotations

import re

import pytest

from arp.domains.rd_lab.theme_graph_check import SHAPES_FILE
from arp.platform.semantic.ontology import THEME_GRAPH_EDGE_STORE, build_ontology

rdflib = pytest.importorskip("rdflib")
ARP = rdflib.Namespace("urn:arp:ontology:")


def _v1_relations_by_family() -> dict[str, set[str]]:
    by_family: dict[str, set[str]] = {}
    for r in build_ontology(value_chain_built=False).relation_kinds:
        if r.store == THEME_GRAPH_EDGE_STORE and r.available:
            by_family.setdefault(r.family, set()).add(r.kind.value)
    return by_family


def _sub_properties(shapes, parent) -> set[str]:
    return {str(s).removeprefix(str(ARP)) for s in shapes.subjects(rdflib.RDFS.subPropertyOf, parent)}


def _in_list(query: str, variable: str) -> set[str]:
    listed = re.search(rf"\?{variable}\s+IN\s*\(([^)]*)\)", query).group(1)
    return set(re.findall(r"arp:(\w+)", listed))


def test_the_shapes_file_lists_the_relations_of_each_family():
    families = _v1_relations_by_family()
    negative = families["negative"]
    shapes = rdflib.Graph().parse(SHAPES_FILE, format="turtle")
    assert _sub_properties(shapes, ARP.negativeLink) == negative
    assert _sub_properties(shapes, ARP.links) == set().union(*families.values()) - negative
    contradiction = next(str(q) for q in shapes.objects(None, rdflib.URIRef("http://www.w3.org/ns/shacl#select"))
                         if "?negativeProperty" in str(q))
    assert _in_list(contradiction, "negativeProperty") == negative
    assert _in_list(contradiction, "otherProperty") == families["physical"] | families["structural"]
