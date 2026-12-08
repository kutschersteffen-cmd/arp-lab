"""Turns a STRATA theme pack and a hand-curated mapping into drafts for the ARPv2 theme graph (spec
strata-electrolyser-pilot, slice 1).

Writes `theme-graph.json` (read by `arp theme-graph import`), `bom.json` (read by `arp bom import`) and `report.txt`.
Every edge and every bill-of-materials line carries a source quote from the curation file; with `--texts` each quote is
checked against the text of the cited page. Stdlib only: STRATA is not installed where ARPv2 runs.
"""

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

PROPOSER = {"kind": "user", "id": "strata-pilot"}


class ExportError(Exception):
    """A problem with the inputs; the message is the one stderr line."""


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _triple(edge: dict) -> tuple[str, ...]:
    return tuple(edge["strata"])


def _check_edges(pack: dict, curation: dict) -> None:
    in_pack = {(e["source"], e["target"], e["predicate"]) for e in pack["edges"]}
    curated = Counter(_triple(e) for e in curation["edges"])
    for triple, count in curated.items():
        if triple not in in_pack:
            raise ExportError("edge not in pack: " + " ".join(triple))
        if count > 1:
            raise ExportError("edge curated twice: " + " ".join(triple))
    for edge in pack["edges"]:
        triple = (edge["source"], edge["target"], edge["predicate"])
        if triple not in curated:
            raise ExportError("edge not curated: " + " ".join(triple))


def _source_entry(curation: dict, source: dict, where: str) -> dict:
    """A curation source reference as the `{title, url, page, quote}` the importers read."""
    if not source["quote"].strip():
        raise ExportError(f"blank quote: {where}")
    known = curation["sources"].get(source["source"])
    if known is None:
        raise ExportError(f"unknown source: {source['source']}")
    return {"title": known["title"], "url": known["url"], "page": source["page"], "quote": source["quote"]}


def _check_quote(source: dict, texts: Path) -> None:
    file = texts / f"{source['source']}.json"
    try:
        pages = json.loads(file.read_text(encoding="utf-8"))
        page_text = pages[str(source["page"])]
    except (OSError, KeyError, ValueError) as e:
        raise ExportError(f"cannot read page: {source['source']} p{source['page']}") from e
    if _norm(source["quote"]) not in page_text:
        raise ExportError(f"quote not found: {source['source']} p{source['page']}: {source['quote'][:60]}")


def _crosswalk(path: Path) -> dict[str, list[str]]:
    """NACE Rev. 2 class -> its NACE Rev. 2.1 classes, in file order."""
    targets: dict[str, list[str]] = {}
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            targets.setdefault(row["NACE_Rev_2_Code"], []).append(row["NACE_Rev_21_Code"])
    return targets


def _nace(node_id: str, pack_activity: dict, chosen: str | None, crosswalk: dict[str, list[str]], report: list[str]) -> str | None:
    nace2 = pack_activity["parent_nace_code"]
    targets = crosswalk.get(nace2)
    if not targets:
        raise ExportError(f"nace not in crosswalk: {node_id} {nace2}")
    if len(targets) == 1:
        return targets[0]
    if chosen is None:
        report.append(f"nace ambiguous {node_id} {nace2} -> {', '.join(targets)}")
        return None
    if chosen not in targets:
        raise ExportError(f"nace21 {chosen} is not a NACE 2.1 target of {nace2} ({node_id})")
    return chosen


def _industry_codes(node_id: str, spec: dict, pack_activity: dict | None, crosswalk: dict, report: list[str]) -> list[dict]:
    codes = []
    if pack_activity is not None:
        nace = _nace(node_id, pack_activity, spec.get("nace21"), crosswalk, report)
        if nace:
            codes.append({"scheme": "NACE", "code": nace})
    if spec["kind"] == "ProductTechnology" and pack_activity is not None:
        codes += [{"scheme": "HS", "code": code} for code in pack_activity["hs_codes"]]
    elif spec["kind"] == "InputMaterial":
        codes += [{"scheme": "HS", "code": code} for code in spec.get("hs", [])]
    return codes


def _imported_edges(curation: dict) -> list[dict]:
    edges = []
    for edge in curation["edges"]:
        if edge["relation"] is None:
            continue
        where = " ".join(_triple(edge))
        sources = [_source_entry(curation, s, where) for s in edge["sources"]]
        if not sources:
            raise ExportError(f"blank quote: {where}")
        edges.append({"relation": edge["relation"], "from_node_id": edge["from"], "to_node_id": edge["to"],
                      "sources": sources, "proposer": PROPOSER, "methodology_version": curation["methodology_version"]})
    return edges


def _nodes(curation: dict, edges: list[dict], pack: dict, crosswalk: dict, report: list[str]) -> list[dict]:
    activities = {a["activity_id"]: a for a in pack["sub_activities"]}
    nodes = []
    for node_id in sorted({e[end] for e in edges for end in ("from_node_id", "to_node_id")}):
        spec = curation["nodes"][node_id]
        sources: list[dict] = []
        for edge in edges:
            if node_id in (edge["from_node_id"], edge["to_node_id"]):
                sources += [s for s in edge["sources"] if s not in sources]
        nodes.append({"node_id": node_id, "kind": spec["kind"], "name": spec["name"], "definition": "",
                      "industry_codes": _industry_codes(node_id, spec, activities.get(node_id), crosswalk, report),
                      "sources": sources, "proposer": PROPOSER, "methodology_version": curation["methodology_version"]})
    return nodes


def _bom_line(curation: dict, product: str, n: int, line: dict) -> dict:
    source = _source_entry(curation, line["source"], f"{product} line {n}")
    component = curation["nodes"][line["component"]]["name"] if line["kind"] == "material" else line["component"]
    return {"kind": line["kind"], "component": component, "low": line["low"], "central": line["central"],
            "high": line["high"], "unit": line["unit"], "year": line["year"], "note": line["note"], "source": source}


def _boms(curation: dict) -> list[dict]:
    return [{"product": curation["nodes"][b["product"]]["name"], "label": b["label"],
             "lines": [_bom_line(curation, b["product"], n, line) for n, line in enumerate(b["lines"], 1)]}
            for b in curation["boms"]]


def _all_quotes(curation: dict) -> list[dict]:
    quotes = [s for e in curation["edges"] for s in e.get("sources", [])]
    return quotes + [line["source"] for b in curation["boms"] for line in b["lines"]]


def _report(pack: dict, curation: dict, notes: list[str], counts: tuple[int, int], verified: int | None) -> list[str]:
    skipped = [e for e in curation["edges"] if e["relation"] is None]
    lines = [f"skip {e['skip']} {e['strata'][0]} {e['strata'][1]} {e['strata'][2]}: {e['reason']}" for e in skipped]
    lines += notes
    by_reason = Counter(e["skip"] for e in skipped)
    lines += [f"nodes {counts[0]}", f"edges {counts[1]}",
              f"skipped {len(skipped)}: " + ", ".join(f"{k} {by_reason[k]}" for k in sorted(by_reason)),
              f"bom lines {sum(len(b['lines']) for b in curation['boms'])} in {len(curation['boms'])} boms"]
    if verified is not None:
        lines.append(f"quotes verified {verified}")
    eu_codes = sum(1 for a in pack["sub_activities"] if a.get("eu_taxonomy"))
    lines.append(f"dropped {len(pack['edges'])} weights, {eu_codes} EU Taxonomy codes, {len(pack['reference_players'])} "
                 f"reference players, {len(pack['risk_ids'])} risks, {len(pack['bom_templates'])} STRATA BoMs")
    return lines


def export(pack: dict, curation: dict, crosswalk: dict[str, list[str]], texts: Path | None) -> tuple[dict, dict, list[str]]:
    """The graph file, the BoM file and the report lines; raises ExportError before anything is written."""
    _check_edges(pack, curation)
    edges = _imported_edges(curation)
    notes: list[str] = []
    nodes = _nodes(curation, edges, pack, crosswalk, notes)
    boms = _boms(curation)
    quotes = _all_quotes(curation)
    if texts is not None:
        for source in quotes:
            _check_quote(source, texts)
    graph = {"format": "arp-theme-graph/1", "nodes": nodes, "edges": edges, "entries": []}
    report = _report(pack, curation, notes, (len(nodes), len(edges)), len(quotes) if texts is not None else None)
    return graph, {"format": "arp-bom/1", "boms": boms}, report


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ExportError(f"cannot read {path}: {e}") from e


def run(args: argparse.Namespace) -> list[str]:
    pack, curation = _read_json(args.pack), _read_json(args.curation)
    try:
        graph, bom, report = export(pack, curation, _crosswalk(args.crosswalk), args.texts)
    except (OSError, KeyError, ValueError, TypeError) as e:
        raise ExportError(f"bad input: {e!r}") from e
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, doc in (("theme-graph.json", graph), ("bom.json", bom)):
        (args.out_dir / name).write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.out_dir / "report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, required=True, help="STRATA theme pack JSON")
    parser.add_argument("--curation", type=Path, required=True, help="arp-strata-curation/1 file")
    parser.add_argument("--crosswalk", type=Path, required=True, help="Eurostat NACE 2 to 2.1 CSV")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--texts", type=Path, help="folder with <source id>.json page texts; checks every quote")
    try:
        report = run(parser.parse_args())
    except ExportError as e:
        print(e, file=sys.stderr)
        raise SystemExit(1) from e
    print("\n".join(report))


if __name__ == "__main__":
    main()
