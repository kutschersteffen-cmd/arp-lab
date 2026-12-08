"""`backend/scripts/strata_theme_export.py` (spec strata-electrolyser-pilot, slice 1)."""

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from arp.domains.rd_lab.theme_graph import OPEN_PAIRS
from arp.domains.rd_lab.theme_graph_models import EdgeIn, NodeIn

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/superpowers/specs/assets/strata-pilot"
CROSSWALK = ROOT / "backend/arp/research/standards_mapping/reference/eurostat_nace2_nace21.csv"
SCRIPT = ROOT / "backend/scripts/strata_theme_export.py"
CURATION = json.loads((ASSETS / "electrolyser-curation.json").read_text(encoding="utf-8"))


def run(tmp_path: Path, curation: dict | None = None, texts: bool = True):
    curation_file = tmp_path / "curation.json"
    curation_file.write_text(json.dumps(curation or CURATION), encoding="utf-8")
    out = tmp_path / "out"
    cmd = [sys.executable, str(SCRIPT), "--pack", str(ASSETS / "strata-pack-02_green_hydrogen_electrolysers.json"),
           "--curation", str(curation_file), "--crosswalk", str(CROSSWALK), "--out-dir", str(out)]
    if texts:
        cmd += ["--texts", str(ASSETS / "texts")]
    return subprocess.run(cmd, capture_output=True, text=True), out


def variant(change) -> dict:
    curation = copy.deepcopy(CURATION)
    change(curation)
    return curation


def test_export_writes_three_files_and_the_report(tmp_path):
    result, out = run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert sorted(p.name for p in out.iterdir()) == ["bom.json", "report.txt", "theme-graph.json"]
    assert (out / "report.txt").read_text(encoding="utf-8") == result.stdout
    assert result.stdout.splitlines()[-6:] == [
        "nodes 11", "edges 9", "skipped 11: no_home 6, no_quote 3, other_pack 2", "bom lines 7 in 2 boms",
        "quotes verified 19",
        "dropped 20 weights, 6 EU Taxonomy codes, 12 reference players, 5 risks, 2 STRATA BoMs"]
    assert len([line for line in result.stdout.splitlines() if line.startswith("skip ")]) == 11


def test_graph_nodes_edges_and_codes(tmp_path):
    _, out = run(tmp_path)
    graph = json.loads((out / "theme-graph.json").read_text(encoding="utf-8"))
    nodes = {n["node_id"]: n for n in graph["nodes"]}
    assert list(nodes) == sorted(nodes) and len(nodes) == 11 and len(graph["edges"]) == 9
    assert nodes["TECH_PEM_ELECTROLYSER"]["industry_codes"] == [
        {"scheme": "NACE", "code": "28.99"}, {"scheme": "HS", "code": "8543.30"}]
    assert nodes["TECH_GREEN_H2_PRODUCTION"]["industry_codes"] == [{"scheme": "NACE", "code": "20.11"}]
    assert len(nodes["TECH_PEM_ELECTROLYSER"]["sources"]) == 5


def test_graph_is_accepted_by_the_theme_graph_models(tmp_path):
    """The kind pairs are the import's job; here the same models and pair table check the file."""
    _, out = run(tmp_path)
    graph = json.loads((out / "theme-graph.json").read_text(encoding="utf-8"))
    kinds = {n["node_id"]: NodeIn.model_validate({k: v for k, v in n.items() if k != "node_id"}).kind for n in graph["nodes"]}
    for edge in graph["edges"]:
        body = EdgeIn.model_validate({k: v for k, v in edge.items()})
        assert (kinds[body.from_node_id], kinds[body.to_node_id]) in OPEN_PAIRS[body.relation]


def test_no_strata_weights_or_excluded_sources_in_the_output(tmp_path):
    _, out = run(tmp_path)
    graph = (out / "theme-graph.json").read_text(encoding="utf-8")
    for banned in ('"weight"', '"evidence_tier"', '"source_citation"'):
        assert banned not in graph
    text = "".join(p.read_text(encoding="utf-8") for p in out.iterdir())
    for banned in ("eclass", "FTSE", "Yahoo"):
        assert banned not in text


def test_same_inputs_give_the_same_files(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    _, first = run(tmp_path / "a")
    _, second = run(tmp_path / "b")
    for name in ("theme-graph.json", "bom.json", "report.txt"):
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_bom_file_has_the_pem_lines_in_order(tmp_path):
    _, out = run(tmp_path)
    boms = json.loads((out / "bom.json").read_text(encoding="utf-8"))["boms"]
    assert [(b["product"], len(b["lines"])) for b in boms] == [("PEM water electrolyser", 6), ("Alkaline water electrolyser", 1)]
    lines = [(line["kind"], line["component"], line["low"], line["central"], line["high"], line["unit"], line["year"])
             for line in boms[0]["lines"]]
    assert lines[0] == ("capex", None, 1500, 2000, 2500, "USD2022/kW", 2022)
    assert lines[2] == ("material", "Iridium", 1, None, 2.5, "kg/MW", 2020)


def test_without_texts_the_quotes_are_not_counted(tmp_path):
    result, _ = run(tmp_path, texts=False)
    assert result.returncode == 0
    assert not any(line.startswith("quotes verified") for line in result.stdout.splitlines())


def test_ambiguous_nace_leaves_the_code_out_and_says_so(tmp_path):
    def drop_nace21(c):
        del c["nodes"]["TECH_PEM_ELECTROLYSER"]["nace21"]
    result, out = run(tmp_path, variant(drop_nace21))
    assert "nace ambiguous TECH_PEM_ELECTROLYSER 28.99 -> 28.97, 28.99" in result.stdout.splitlines()
    graph = json.loads((out / "theme-graph.json").read_text(encoding="utf-8"))
    pem = next(n for n in graph["nodes"] if n["node_id"] == "TECH_PEM_ELECTROLYSER")
    assert pem["industry_codes"] == [{"scheme": "HS", "code": "8543.30"}]


def edge(c, a, b):
    return next(e for e in c["edges"] if e["strata"][:2] == [a, b])


@pytest.mark.parametrize(("change", "message"), [
    (lambda c: c["nodes"]["TECH_PEM_ELECTROLYSER"].update(nace21="99.99"),
     "nace21 99.99 is not a NACE 2.1 target of 28.99 (TECH_PEM_ELECTROLYSER)"),
    (lambda c: edge(c, "TECH_PEM_ELECTROLYSER", "MAT_IRIDIUM")["sources"][1].update(quote="Iridium use is currently about 1-3.5 g/kW."),
     "quote not found: irena2020 p68: Iridium use is currently about 1-3.5 g/kW."),
    (lambda c: c["edges"].remove(edge(c, "TECH_AWE_ELECTROLYSER", "MAT_NICKEL")),
     "edge not curated: TECH_AWE_ELECTROLYSER MAT_NICKEL REQUIRES_INPUT"),
    (lambda c: c["edges"].append({"strata": ["TECH_AWE_ELECTROLYSER", "MAT_COPPER", "REQUIRES_INPUT"], "relation": None,
                                  "skip": "no_quote", "reason": "x"}),
     "edge not in pack: TECH_AWE_ELECTROLYSER MAT_COPPER REQUIRES_INPUT"),
    (lambda c: c["edges"].append(copy.deepcopy(edge(c, "TECH_AWE_ELECTROLYSER", "MAT_NICKEL"))),
     "edge curated twice: TECH_AWE_ELECTROLYSER MAT_NICKEL REQUIRES_INPUT"),
    (lambda c: edge(c, "TECH_PEM_ELECTROLYSER", "MAT_IRIDIUM")["sources"][0].update(quote=""),
     "blank quote: TECH_PEM_ELECTROLYSER MAT_IRIDIUM REQUIRES_INPUT"),
    (lambda c: c["boms"][0]["lines"][0]["source"].update(quote=""), "blank quote: TECH_PEM_ELECTROLYSER line 1"),
    (lambda c: c["boms"][0]["lines"][0]["source"].update(
        quote=c["boms"][0]["lines"][0]["source"]["quote"].replace("$1,500/kW (low)", "$1,600/kW (low)")),
     "quote not found: doe24005 p3: an installed electrolyzer capital cost of $2,000/kW, while t"),
])
def test_a_bad_input_stops_the_export_and_writes_nothing(tmp_path, change, message):
    result, out = run(tmp_path, variant(change))
    assert (result.returncode, result.stderr.strip()) == (1, message)
    assert not out.exists()
