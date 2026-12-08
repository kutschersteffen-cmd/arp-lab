"""Trace of a theme graph around one node: what lies upstream and downstream of it (spec theme-graph-view, slice 1).

"Downstream" is toward the end use, "upstream" toward the inputs. `FLOW` says, per relation, which end of an edge is
upstream; `NOT_TRACED` holds the relations that are structure, negative, or not open in V1. The status filter and the
distances are the ones agents get (`select_items`, `_with_distances`).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Literal

from arp.domains.rd_lab.theme_graph import NotFound
from arp.domains.rd_lab.theme_graph_models import Graph, GraphEdge, TraceNode, TraceResponse
from arp.domains.rd_lab.theme_graph_query import _with_distances, select_items

Direction = Literal["up", "down", "both"]
MAX_PER_STEP = 50

# `forward`: the edge's `from` node is upstream of its `to` node. `backward`: the other way round.
FLOW: dict[str, Literal["forward", "backward"]] = {
    "INPUT_TO": "forward", "COMPONENT_OF": "forward", "PROCESSED_INTO": "forward", "PRODUCES": "forward",
    "PROVIDES_SERVICE": "forward", "USED_IN": "forward", "ENABLES": "forward", "CONTRIBUTES_TO": "forward",
    "USES_TECHNOLOGY": "backward", "DRIVES_DEMAND_FOR": "backward",
}
NOT_TRACED = frozenset({
    "HAS_SUBTHEME", "INCLUDES_ACTIVITY", "SUBSTITUTES_FOR", "DISPLACED_BY",
    "REDUCES_NEED_FOR", "THREATENED_BY", "DEPENDS_ON",
})

Flow = list[tuple[str, str, GraphEdge]]  # (upstream node id, downstream node id, edge)


def flow_edges(edges: list[GraphEdge]) -> Flow:
    flow: Flow = []
    for e in edges:
        if e.relation not in FLOW:
            continue
        if FLOW[e.relation] == "forward":
            flow.append((e.from_node_id, e.to_node_id, e))
        else:
            flow.append((e.to_node_id, e.from_node_id, e))
    return flow


def _walk(flow: Flow, focus: str, depth: int, upstream: bool) -> dict[str, int]:
    """Steps (1..depth) from `focus` to every node reached by walking up (or down) the flow edges."""
    next_of: dict[str, list[str]] = defaultdict(list)
    for up, down, _ in flow:
        near, far = (down, up) if upstream else (up, down)
        next_of[near].append(far)
    steps: dict[str, int] = {}
    frontier = [focus]
    for step in range(1, depth + 1):
        reached = [n for near in frontier for n in next_of[near] if n != focus and n not in steps]
        frontier = list(dict.fromkeys(reached))  # each node once, in the order first reached
        steps.update({n: step for n in frontier})
    return steps


def signed_steps(flow: Flow, focus: str, direction: Direction, depth: int) -> dict[str, int]:
    """Step per node: negative upstream, positive downstream, 0 the focus. A node reached both ways keeps the smaller
    absolute step; on a tie the upstream one wins."""
    up = _walk(flow, focus, depth, upstream=True) if direction != "down" else {}
    down = _walk(flow, focus, depth, upstream=False) if direction != "up" else {}
    steps = {n: s for n, s in down.items() if n not in up or s < up[n]}
    steps.update({n: -s for n, s in up.items() if n not in down or s <= down[n]})
    return {focus: 0, **steps}


def _cap_per_step(nodes: list[TraceNode]) -> tuple[list[TraceNode], dict[str, int]]:
    by_step: dict[int, list[TraceNode]] = defaultdict(list)
    for n in nodes:
        by_step[n.step].append(n)
    kept: list[TraceNode] = []
    more: dict[str, int] = {}
    for step, members in sorted(by_step.items()):
        members.sort(key=lambda n: (n.status != "approved", n.name.casefold(), n.node_id))
        kept += members[:MAX_PER_STEP]
        if len(members) > MAX_PER_STEP:
            more[str(step)] = len(members) - MAX_PER_STEP
    return kept, more


def trace_graph(
    graph: Graph, focus: str, direction: Direction, depth: int, include_proposed: bool, today: date
) -> TraceResponse:
    shown = select_items(graph, include_proposed, today)
    nodes = {n.node_id: n for n in _with_distances(shown)}
    if focus not in nodes:
        raise NotFound("node not found")
    flow = flow_edges(shown.edges)
    steps = signed_steps(flow, focus, direction, depth)
    kept, more = _cap_per_step([TraceNode(**nodes[i].model_dump(), step=s) for i, s in steps.items()])
    ids = {n.node_id for n in kept}
    return TraceResponse(
        taxonomy_id=graph.taxonomy_id, version=graph.version, taxonomy_status=graph.taxonomy_status, focus=focus,
        nodes=kept, edges=[e for up, down, e in flow if up in ids and down in ids], more=more)
