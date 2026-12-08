"""Consistency check of the approved theme graph (spec theme-knowledge-graph, slice 7).

Builds the Turtle graph of slice 6 in memory and validates it with pyshacl (OWL RL inference) against
`theme_graph_shapes.ttl`, which holds the four rules: cycle, mutual, contradiction, unreachable. Needs the optional
`rdf` extra. Reads only; nothing is written to the graph or the database.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from arp.domains.rd_lab.theme_graph import OPEN_PAIRS, read_graph
from arp.domains.rd_lab.theme_graph_turtle import ONTOLOGY_NS, MissingExtra, build_rdf_graph
from arp.schemas.taxonomy import Taxonomy

SHAPES_FILE = Path(__file__).with_name("theme_graph_shapes.ttl")
MISSING_EXTRA = 'consistency check needs the rdf extra: pip install "arp[rdf]"'
SH = "http://www.w3.org/ns/shacl#"


class CheckResult(NamedTuple):
    lines: list[str]  # the finding lines, then the summary line, ready to print
    violations: int


def _import_extras():
    try:
        import pyshacl
        import rdflib
    except ImportError as e:
        raise MissingExtra(MISSING_EXTRA) from e
    return pyshacl, rdflib


def _only_inferred(rule: str, focus, value, stored: set, ontology) -> bool:
    """True for a `contradiction` that rests on an edge OWL RL inferred: both of its edges must be stored ones."""
    if not rule.startswith("contradiction"):
        return False
    return any((focus, ontology[r], value) not in stored and (value, ontology[r], focus) not in stored
               for r in rule.split()[1:])


def _findings(rdflib, results, stored: set, node_prefix: str) -> list[str]:
    """The sorted, de-duplicated finding lines of a SHACL result graph; `stored` holds the triples as written, before
    inference."""
    shacl = rdflib.Namespace(SH)
    ontology = rdflib.Namespace(ONTOLOGY_NS)
    members: dict[tuple[str, str, object], set] = defaultdict(set)  # (severity, rule, key) -> node ids of the line
    for result in results.subjects(rdflib.RDF.type, shacl.ValidationResult):
        focus = results.value(result, shacl.focusNode)
        value = results.value(result, shacl.value)
        severity = "violation" if results.value(result, shacl.resultSeverity) == shacl.Violation else "warning"
        rule = str(results.value(result, shacl.resultMessage))
        if _only_inferred(rule, focus, value, stored, ontology):
            continue
        nodes = {focus} if value is None else {focus, value}
        # A cycle is one line per node of it; a pair rule is one line per pair, however many pairs a node is in.
        pair = rule.startswith(("mutual", "contradiction"))
        members[severity, rule, frozenset(nodes) if pair else focus] |= nodes
    return sorted({f"{severity} {rule} {', '.join(sorted(str(n).removeprefix(node_prefix) for n in nodes))}"
                   for (severity, rule, _key), nodes in members.items()})


def check_graph(taxonomy: Taxonomy) -> CheckResult:
    """Run the four rules over the approved graph of one taxonomy version; raises `ThemeGraphError` without a graph and
    `MissingExtra` without the `rdf` extra."""
    pyshacl, rdflib = _import_extras()
    graph = read_graph(taxonomy)
    data = build_rdf_graph(graph)
    stored = set(data)
    relations = {rdflib.URIRef(ONTOLOGY_NS + r) for r, pairs in OPEN_PAIRS.items() if pairs}
    node_count = len(set(data.subjects(rdflib.RDF.type, rdflib.SKOS.Concept)))
    edge_count = sum(1 for _s, p, _o in data if p in relations)
    shapes = rdflib.Graph().parse(SHAPES_FILE, format="turtle")
    _conforms, results, _text = pyshacl.validate(data, shacl_graph=shapes, ont_graph=shapes, inference="owlrl")
    lines = _findings(rdflib, results, stored, f"urn:arp:theme-graph:{graph.taxonomy_id}:{graph.version}:")
    violations = sum(line.startswith("violation") for line in lines)
    lines.append(f"checked {node_count} nodes, {edge_count} edges; violations: {violations}; "
                 f"warnings: {len(lines) - violations}")
    return CheckResult(lines, violations)
