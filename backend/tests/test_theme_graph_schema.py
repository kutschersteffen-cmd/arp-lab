"""theme-graph-view slice 2: the schema preview of the approved graph (spec rows AC-33 to AC-37)."""

from __future__ import annotations

from arp.domains.rd_lab.theme_graph_schema import MAX_WORDS, preview_schema
from arp.research.taxonomy_schema import activity_field_set, build_taxonomy_schema
from tests.test_stage_evidence_schema import _taxonomy
from tests.test_theme_graph_pg import _base, elec  # noqa: F401  (fixture)
from tests.test_theme_graph_trace import G1_EDGES, G1_NODES, TODAY, client, graph  # noqa: F401  (fixture)


def g1():
    g = graph(G1_NODES, G1_EDGES)
    extra = {"PEM electrolyser stack": {"abbreviations": ["PEM stack"]}, "Catalyst-coated membrane": {"abbreviations": ["CCM"]}}
    nodes = [n.model_copy(update=extra.get(n.name, {})) for n in g.nodes]
    return g.model_copy(update={"nodes": nodes})


def test_preview_of_g1():  # AC-33, AC-34
    p = preview_schema(g1(), "tax", 1, TODAY)
    assert [a.name for a in p.activities] == ["PEM stack manufacturing"]
    a = p.activities[0]
    assert a.field_count == 16 == len(a.fields)
    assert a.words == ["PEM stack manufacturing", "PEM electrolyser stack", "PEM stack", "Bipolar plate", "Catalyst-coated membrane", "CCM"]
    assert [(x.node_id, x.name) for x in p.left_out] == [("Stack component supply", "Stack component supply")]


def test_words_are_deduplicated_sorted_and_capped():
    g = g1()
    stack = next(n for n in g.nodes if n.name == "PEM electrolyser stack")
    stack_new = stack.model_copy(update={
        "synonyms": ["pem electrolyser stack", *[f"syn{i}" for i in range(50)]],
        "translations": {"fr": "pile PEM", "de": "PEM-Stack"},
    })
    g = g.model_copy(update={"nodes": [stack_new if n.node_id == stack.node_id else n for n in g.nodes]})
    words = preview_schema(g, "tax", 1, TODAY).activities[0].words
    assert len(words) == MAX_WORDS
    assert words.count("PEM electrolyser stack") == 1 and "pem electrolyser stack" not in words
    assert preview_schema(g, "tax", 1, TODAY).activities[0].words == words


def test_translations_follow_language_code_order():
    g = g1()
    stack = next(n for n in g.nodes if n.name == "PEM electrolyser stack")
    stack_new = stack.model_copy(update={"translations": {"fr": "pile PEM", "de": "PEM-Stack"}})
    g = g.model_copy(update={"nodes": [stack_new if n.node_id == stack.node_id else n for n in g.nodes]})
    words = preview_schema(g, "tax", 1, TODAY).activities[0].words
    assert words[1:5] == ["PEM electrolyser stack", "PEM stack", "PEM-Stack", "pile PEM"]


def test_activity_field_set_is_what_the_schema_builds():  # AC-36 (one source for the field order)
    taxonomy = _taxonomy()
    first = taxonomy.theme.activities[0]
    fields = activity_field_set(first, taxonomy.taxonomy_id, taxonomy.version)
    assert len(fields) == 16
    assert [f.field_id for f in fields][:5] == [f"tax_fx_act_a_{k}" for k in ("revenue_pct", "capex_pct", "opex_pct", "rd_pct", "revenue_amount")]
    assert build_taxonomy_schema(taxonomy).fields[:16] == fields


def test_route_reads_only(client, elec):  # noqa: F811  # AC-35, AC-37
    assert client.get(f"{_base(elec, 2)}/schema-preview").status_code == 404
    assert client.post(f"{_base(elec)}/init").status_code == 201
    before = client.get(_base(elec)).json()
    ok = client.get(f"{_base(elec)}/schema-preview")
    assert ok.status_code == 200
    seen = len(ok.json()["activities"]) + len(ok.json()["left_out"])
    assert seen == len(before["nodes"]) - 1  # every activity node is either in the preview or left out
    assert client.get(_base(elec)).json() == before
