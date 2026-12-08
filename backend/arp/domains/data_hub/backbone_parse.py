"""Reads the four official files and two reference CSVs of the classification backbone (spec classification-backbone,
slice 1) into code and link rows. Pure: files in, rows out, no database and no network. `backbone.py` stores them.

NACE Rev. 2.1 is parsed from Turtle by hand so the optional `rdf` extra is not needed."""

from __future__ import annotations

import csv
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from arp.core.nace import exiobase_nace_rows, nace_revision_rows

NACE, CPA, HS, CN, EXIOBASE = "NACE2.1", "CPA2.1", "HS2022", "CN2026", "EXIOBASE3"

NACE_FILE = "01-nace-2.1/nace2.1.ttl"
CPA_FILE = "02-cpa-2.1/cpa2_1_sdmx.xml"
CN_FILE = "07-hs-cn/cn2026_en.csv"
BACI_FILE = "07-hs-cn/product_codes_HS22_V202601.csv"
SOURCE_FILES = (NACE_FILE, CPA_FILE, CN_FILE, BACI_FILE)  # the order in which a missing one is reported


class Code(NamedTuple):
    scheme: str
    code: str
    label: str
    level: int
    parent_code: str | None
    source: str


class Link(NamedTuple):
    from_scheme: str
    from_code: str
    to_scheme: str
    to_code: str
    kind: str
    source: str


class Parsed(NamedTuple):
    codes: list[Code]
    links: list[Link]


# --- NACE Rev. 2.1 (Turtle) ---

_BASE = r"http://data\.europa\.eu/ux2/nace2\.1/"
_SUBJECT = re.compile(rf"^(?:<{_BASE}([A-Z0-9]+)>|ns6:([A-Z0-9]+))\t")  # ns6: is the same base as a prefix
_BROADER = re.compile(rf"skos:broader\t(?:<{_BASE}([A-Z0-9]+)>|ns6:([A-Z0-9]+))")
_NOTATION = re.compile(r'skos:notation\t"([^"]+)"')
_EN_LABEL = re.compile(r'"((?:[^"\\]|\\.)*)"@en\b')
_ESCAPE = re.compile(r"\\u([0-9A-Fa-f]{4})|\\U([0-9A-Fa-f]{8})|\\(.)")
_SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f"}


def _unescape(text: str) -> str:
    def one(m: re.Match) -> str:
        hexa = m.group(1) or m.group(2)
        return chr(int(hexa, 16)) if hexa else _SIMPLE_ESCAPES.get(m.group(3), m.group(3))

    return _ESCAPE.sub(one, text)


def _concept_blocks(ttl: str) -> dict[str, str]:
    """The text of every `skos:Concept` by its local name; a subject may be written in several places."""
    blocks: dict[str, list[str]] = defaultdict(list)
    current = None
    for line in ttl.splitlines():
        if line[:1] not in ("\t", " ", "@", ""):
            m = _SUBJECT.match(line)
            current = (m.group(1) or m.group(2)) if m else None
        if current:
            blocks[current].append(line)
    texts = {name: "\n".join(lines) for name, lines in blocks.items()}
    return {name: text for name, text in texts.items() if "skos:Concept" in text}


def _pref_label_en(block: str) -> str:
    """The English `skos:prefLabel` (its continuation lines start with two tabs)."""
    start = block.index("skos:prefLabel")
    end = re.search(r"\n\t(?!\t)", block[start:])
    labels = block[start : start + end.start()] if end else block[start:]
    return _unescape(_EN_LABEL.search(labels).group(1))


def _nace_level(code: str) -> int:
    return 1 if code.isalpha() else 2 if "." not in code else 3 if len(code.split(".")[1]) == 1 else 4


def parse_nace(path: Path) -> list[Code]:
    blocks = _concept_blocks(path.read_text(encoding="utf-8"))
    notation = {name: _NOTATION.search(block).group(1) for name, block in blocks.items()}
    out = []
    for name, block in blocks.items():
        code = notation[name]
        label = _pref_label_en(block)
        label = label.removeprefix(code + " ")
        parent = _BROADER.search(block)
        parent_code = notation[parent.group(1) or parent.group(2)] if parent else None
        out.append(Code(NACE, code, label, _nace_level(code), parent_code, "eurostat_nace21_ttl"))
    return out


# --- CPA 2.1 (SDMX-ML) ---

_CPA_ID = re.compile(r"CPA_([A-Z])(\d{2}|\d{3}|\d{4}|\d{5}|\d{6})?")  # the other ids are aggregates
_SDMX = "{http://www.sdmx.org/resources/sdmxml/schemas/v2_1/structure}Code"
_NAME = "{http://www.sdmx.org/resources/sdmxml/schemas/v2_1/common}Name"
_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def _cpa_code(section: str, digits: str) -> str:
    """`C`, `26`, `26.3`, `26.30`, `26.30.1`, `26.30.11`."""
    return ".".join(p for p in (digits[:2], digits[2:4], digits[4:]) if p) or section


def _cpa_parent(section: str, digits: str) -> str | None:
    if not digits:
        return None
    return _cpa_code(section, digits[:-1]) if len(digits) > 2 else section


def parse_cpa(path: Path) -> list[Code]:
    out = []
    for node in ET.parse(path).getroot().iter(_SDMX):
        m = _CPA_ID.fullmatch(node.get("id", ""))
        if not m:
            continue
        section, digits = m.group(1), m.group(2) or ""
        name = next(n.text for n in node.findall(_NAME) if n.get(_LANG) == "en")
        level = len(digits) or 1
        out.append(Code(CPA, _cpa_code(section, digits), name, level, _cpa_parent(section, digits), "eurostat_cpa21_sdmx"))
    return out


# --- HS 2022 and CN 2026 ---


def _hs_code(digits: str) -> str:
    """`85`, `8543`, `8543.30` for 2, 4 or 6 digits."""
    return digits if len(digits) <= 4 else f"{digits[:4]}.{digits[4:]}"


def _cn_text(row: dict[str, str]) -> str:
    """The CN label without the code, dashes and the `CHAPTER n -` lead it starts with."""
    code = row["notation"]
    pattern = rf"^(?:CHAPTER\s+)?(?:{re.escape(code)}|{re.escape(code.lstrip('0'))})\s*(?:-+\s*)*"
    return re.sub(pattern, "", row["label"], count=1)


def _first_by_notation(rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for row in rows:
        out.setdefault(row["notation"], row)
    return out


def _digits(notation: str) -> str:
    return notation.replace(" ", "")


def parse_cn_hs(cn_path: Path, baci_path: Path) -> Parsed:
    with cn_path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with baci_path.open(newline="", encoding="utf-8") as f:
        baci = {r["code"]: r["description"] for r in csv.DictReader(f)}
    by_notation = _first_by_notation(rows)
    cn_rows = [r for r in rows if re.fullmatch(r"\d{4} \d\d \d\d", r["notation"])]

    def cn_label(notation: str) -> str | None:
        return _cn_text(by_notation[notation]) if notation in by_notation else None

    subheadings = sorted({_digits(r["notation"])[:6] for r in cn_rows})  # CN rows with 6 digits add none
    sub_label = {s: baci.get(s) or cn_label(f"{s[:4]} {s[4:]}") or cn_label(f"{s[:4]} {s[4:]} 00") for s in subheadings}
    smallest_sub: dict[str, str] = {}
    for s in subheadings:  # sorted, so the first subheading seen for a heading is its smallest
        smallest_sub.setdefault(s[:4], s)
    headings = sorted(smallest_sub)
    chapters = sorted({s[:2] for s in subheadings})

    codes = [Code(HS, c, cn_label(c), 1, None, "eu_cn2026_sparql") for c in chapters]
    codes += [
        Code(HS, h, cn_label(h) or sub_label[smallest_sub[h]], 2, h[:2], "eu_cn2026_sparql") for h in headings
    ]
    codes += [
        Code(HS, _hs_code(s), sub_label[s], 3, s[:4], "baci_hs22" if s in baci else "eu_cn2026_sparql")
        for s in subheadings
    ]
    cn_codes = [Code(CN, r["notation"], _cn_text(r), 1, None, "eu_cn2026_sparql") for r in cn_rows]
    links = [Link(CN, r["notation"], HS, _hs_code(_digits(r["notation"])[:6]), "refines", "eu_cn2026_sparql") for r in cn_rows]
    return Parsed(codes + cn_codes, links)


# --- EXIOBASE 3 and the Eurostat NACE 2 to 2.1 table ---


def exiobase_parsed() -> Parsed:
    rows = exiobase_nace_rows()
    sectors = sorted({r["exiobase_sector"] for r in rows})
    pairs = sorted({(r["exiobase_sector"], r["nace21_code"]) for r in rows if r["nace21_code"]})
    codes = [Code(EXIOBASE, s, s, 1, None, "exiobase_nace_csv") for s in sectors]
    return Parsed(codes, [Link(EXIOBASE, s, NACE, n, "corresponds", "exiobase_nace_csv") for s, n in pairs])


def cpa_nace_links(cpa_classes: list[str]) -> list[Link]:
    """CPA 2.1 is built on NACE Rev. 2: a class links to the Rev. 2.1 classes its same-coded Rev. 2 class maps to."""
    mapped: dict[str, set[str]] = defaultdict(set)
    for r in nace_revision_rows():
        if r["LEVEL"] == "4":
            mapped[r["NACE_Rev_2_Code"]].add(r["NACE_Rev_21_Code"])
    return [
        Link(CPA, c, NACE, n, "corresponds", "eurostat_nace2_nace21_csv") for c in cpa_classes for n in sorted(mapped[c])
    ]
