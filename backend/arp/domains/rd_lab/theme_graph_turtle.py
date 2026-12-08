"""RDF Turtle export of the approved theme graph (spec theme-knowledge-graph, slice 6).

Needs the optional `rdf` extra (`rdflib`), imported only when an export runs. The Turtle is an export, never a second
store: SKOS labels and codes per node, one OWL class per node kind, one object property per V1 relation, one triple per
approved edge. Proposed and rejected items, edge attributes, sources, dates and knowledge entries stay in the JSON.
"""

from __future__ import annotations

from typing import get_args

from arp.domains.rd_lab.theme_graph import OPEN_PAIRS, ThemeGraphError, read_graph
from arp.domains.rd_lab.theme_graph_models import Graph, GraphNode, NodeKind
from arp.schemas.taxonomy import Taxonomy

ONTOLOGY_NS = "urn:arp:ontology:"
WIKIDATA_ENTITY = "http://www.wikidata.org/entity/"
MISSING_EXTRA = 'turtle export needs the rdf extra: pip install "arp[rdf]"'


class MissingExtra(ThemeGraphError):
    """The `rdf` extra is not installed."""


def _import_rdflib():
    try:
        import rdflib
    except ImportError as e:
        raise MissingExtra(MISSING_EXTRA) from e
    return rdflib


def _describe_node(g, rdflib, node: GraphNode, iri) -> None:
    """The SKOS triples of one approved node."""
    SKOS, ARP = rdflib.SKOS, rdflib.Namespace(ONTOLOGY_NS)
    Literal = rdflib.Literal
    g.add((iri, rdflib.RDF.type, ARP[node.kind]))
    g.add((iri, rdflib.RDF.type, SKOS.Concept))
    g.add((iri, SKOS.prefLabel, Literal(node.name)))
    for lang, name in node.translations.items():
        g.add((iri, SKOS.prefLabel, Literal(name, lang=lang)))
    if node.definition:
        g.add((iri, SKOS.definition, Literal(node.definition)))
    for label in [*node.synonyms, *node.abbreviations]:
        g.add((iri, SKOS.altLabel, Literal(label)))
    for code in node.industry_codes:
        g.add((iri, SKOS.notation, Literal(f"{code.scheme}:{code.code}")))
    for ext in node.external_ids:
        if ext.scheme == "wikidata":
            g.add((iri, SKOS.exactMatch, rdflib.URIRef(WIKIDATA_ENTITY + ext.id)))
        else:
            g.add((iri, SKOS.notation, Literal(f"{ext.scheme}:{ext.id}")))
    if node.activity_id:
        g.add((iri, ARP.activityId, Literal(node.activity_id)))


def build_rdf_graph(graph: Graph):
    """The approved nodes and edges of `graph` as an `rdflib.Graph`; raises `MissingExtra` without `rdflib`."""
    rdflib = _import_rdflib()
    ARP = rdflib.Namespace(ONTOLOGY_NS)
    G = rdflib.Namespace(f"urn:arp:theme-graph:{graph.taxonomy_id}:{graph.version}:")
    g = rdflib.Graph()
    for prefix, ns in [("arp", ARP), ("g", G), ("rdf", rdflib.RDF), ("rdfs", rdflib.RDFS), ("owl", rdflib.OWL),
                       ("skos", rdflib.SKOS)]:
        g.bind(prefix, ns)
    for kind in get_args(NodeKind):
        g.add((ARP[kind], rdflib.RDF.type, rdflib.OWL.Class))
    for relation in (r for r, pairs in OPEN_PAIRS.items() if pairs):
        g.add((ARP[relation], rdflib.RDF.type, rdflib.OWL.ObjectProperty))
    approved_nodes = [n for n in graph.nodes if n.status == "approved"]
    for node in approved_nodes:
        _describe_node(g, rdflib, node, G[node.node_id])
    approved_ids = {n.node_id for n in approved_nodes}
    for edge in graph.edges:
        if edge.status == "approved" and {edge.from_node_id, edge.to_node_id} <= approved_ids:
            g.add((G[edge.from_node_id], ARP[edge.relation], G[edge.to_node_id]))
    return g


def export_turtle(taxonomy: Taxonomy) -> str:
    """Turtle text of the approved graph of one taxonomy version. The extra is checked before the graph is read."""
    _import_rdflib()
    return build_rdf_graph(read_graph(taxonomy)).serialize(format="turtle")
