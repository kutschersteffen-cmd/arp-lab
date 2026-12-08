"""classification-backbone slice 1: the parsers read the official files' quirks right (no database)."""

from __future__ import annotations

from pathlib import Path

import pytest

from arp.domains.data_hub.backbone import DuplicateCode, _reject_duplicates
from arp.domains.data_hub.backbone_parse import Code, parse_cn_hs, parse_cpa, parse_nace

BASE = "http://data.europa.eu/ux2/nace2.1/"
TTL = f"""@prefix ns6:\t<{BASE}> .
ns6:C\trdf:type\tskos:Concept ;
\tskos:prefLabel\t"C Dummy"@de ,
\t\t"C MANUFACTURING"@en ;
\tskos:notation\t"C" .
<{BASE}22>\trdf:type\tskos:Concept ;
\tskos:prefLabel\t"22 Rubber and plastic products"@en ;
\tskos:broader\tns6:C ;
\tskos:notation\t"22" .
<{BASE}222>\trdf:type\tskos:Concept ;
\tskos:prefLabel\t"22.2 Plastics products"@en ;
\tskos:broader\t<{BASE}22> ;
\tskos:notation\t"22.2" .
<{BASE}2224>\trdf:type\tskos:Concept ;
\tskos:prefLabel\t"22.24 Manufacture of builders\\u2019 ware of plastic"@en ;
\tskos:altLabel\t"an alternative"@en ;
\tskos:broader\t<{BASE}222> ;
\tskos:notation\t"22.24" .
<{BASE}2224>\tskos:scopeNote\t"seen again, as a subject can be written twice"@en .
ns6:abc123\tskos:prefLabel\t"a note node that is no concept"@en .
"""


def _cpa_xml(codes: dict[str, str]) -> str:
    items = "".join(
        f'<s:Code id="{i}"><c:Name xml:lang="de">de</c:Name><c:Name xml:lang="en">{name}</c:Name></s:Code>'
        for i, name in codes.items()
    )
    return (
        '<m:Structure xmlns:m="urn:m" xmlns:s="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/structure" '
        f'xmlns:c="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/common">{items}</m:Structure>'
    )


def test_nace_label_loses_its_code_and_escapes_and_parents_follow_broader(tmp_path: Path):
    path = tmp_path / "nace.ttl"
    path.write_text(TTL, encoding="utf-8")
    by_code = {c.code: c for c in parse_nace(path)}
    assert sorted(by_code) == ["22", "22.2", "22.24", "C"]
    assert by_code["22.24"].label == "Manufacture of builders’ ware of plastic"
    assert [by_code[c].parent_code for c in ("C", "22", "22.2", "22.24")] == [None, "C", "22", "22.2"]
    assert [by_code[c].level for c in ("C", "22", "22.2", "22.24")] == [1, 2, 3, 4]
    assert by_code["C"].label == "MANUFACTURING"


def test_cpa_codes_are_dotted_aggregates_are_skipped_and_the_parent_is_one_level_up(tmp_path: Path):
    path = tmp_path / "cpa.xml"
    path.write_text(_cpa_xml({"CPA_TOTAL": "t", "CPA_C": "Products", "CPA_C26": "Computers", "CPA_C263": "Comm",
                              "CPA_C26301": "Sub", "CPA_C263011": "Phones", "CPA_B-D": "agg"}), encoding="utf-8")
    by_code = {c.code: c for c in parse_cpa(path)}
    assert sorted(by_code) == ["26", "26.3", "26.30.1", "26.30.11", "C"]
    assert [(by_code[c].level, by_code[c].parent_code) for c in ("C", "26", "26.3", "26.30.1", "26.30.11")] == [
        (1, None), (2, "C"), (3, "26"), (5, "26.30"), (6, "26.30.1")]


def _cn_files(tmp_path: Path, extra_rows: str = "") -> tuple[Path, Path]:
    cn = tmp_path / "cn.csv"
    cn.write_text(
        's,notation,label,broader\n'
        'u1,01,CHAPTER 1 - LIVE ANIMALS,x\n'
        'u2,8543,8543 Electrical machines,x\n'
        'u3,8543 30,8543 30 - Machines for electroplating,x\n'
        'u4,8543 30 40,8543 30 40 -- Electroplating machines,x\n'
        'u5,8543 30 70,8543 30 70 -- Other,x\n'
        'u6,0101 21 00,0101 21 00 - Horses,x\n'
        'u7,0101 29 00,0101 29 00 -- Other horses,x\n'
        'u8,,- an unnumbered line,x\n' + extra_rows,
        encoding="utf-8",
    )
    baci = tmp_path / "baci.csv"
    baci.write_text('code,description\n010121,"Horses: pure-bred"\n', encoding="utf-8")
    return cn, baci


def test_hs_and_cn_labels_lose_chapter_lead_code_and_dashes(tmp_path: Path):
    parsed = parse_cn_hs(*_cn_files(tmp_path))
    by_code = {(c.scheme, c.code): c for c in parsed.codes}
    assert by_code["HS2022", "01"].label == "LIVE ANIMALS"
    assert by_code["HS2022", "8543"].label == "Electrical machines"
    assert by_code["CN2026", "8543 30 70"].label == "Other"


def test_hs_subheading_takes_the_baci_label_else_the_cn_row_else_the_one_ending_in_00(tmp_path: Path):
    by_code = {(c.scheme, c.code): c for c in parse_cn_hs(*_cn_files(tmp_path)).codes}
    assert (by_code["HS2022", "0101.21"].label, by_code["HS2022", "0101.21"].source) == ("Horses: pure-bred", "baci_hs22")
    assert (by_code["HS2022", "8543.30"].label, by_code["HS2022", "8543.30"].source) == (
        "Machines for electroplating", "eu_cn2026_sparql")
    assert by_code["HS2022", "0101.29"].label == "Other horses"  # no `0101 29` row, so the `0101 29 00` one
    assert by_code["HS2022", "0101"].label == "Horses: pure-bred"  # no CN row for the heading: its smallest subheading


def test_every_cn_code_refines_its_hs_subheading_and_a_listed_code_twice_is_refused(tmp_path: Path):
    parsed = parse_cn_hs(*_cn_files(tmp_path))
    assert {(link.from_code, link.to_code, link.kind) for link in parsed.links} == {
        ("8543 30 40", "8543.30", "refines"), ("8543 30 70", "8543.30", "refines"),
        ("0101 21 00", "0101.21", "refines"), ("0101 29 00", "0101.29", "refines")}
    twice = parse_cn_hs(*_cn_files(tmp_path, "u9,8543 30 70,8543 30 70 -- Other,x\n"))
    with pytest.raises(DuplicateCode, match="duplicate code CN2026 8543 30 70"):
        _reject_duplicates(twice.codes)
    _reject_duplicates([Code("NACE2.1", "A", "a", 1, None, "s")])
