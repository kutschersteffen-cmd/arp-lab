"""The classification backbone: official NACE 2.1, CPA 2.1, HS 2022, CN 2026 and EXIOBASE 3 codes with their hierarchy
and correspondences (spec classification-backbone, slice 1). `import_backbone` replaces the whole table content in
one transaction; `lookup` reads one code with its parent, children and links. Parsing lives in `backbone_parse.py`;
who attaches themes, bills of materials and companies to these codes is left to the later slices."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import NamedTuple

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.session import transaction
from arp.domains.data_hub.backbone_parse import (
    BACI_FILE,
    CN,
    CN_FILE,
    CPA,
    CPA_FILE,
    EXIOBASE,
    HS,
    NACE,
    NACE_FILE,
    SOURCE_FILES,
    Code,
    Parsed,
    cpa_nace_links,
    exiobase_parsed,
    parse_cn_hs,
    parse_cpa,
    parse_nace,
)


class MissingFile(Exception):
    """An input file is not under `--from`; `str(self)` is the CLI line."""


class DuplicateCode(Exception):
    """A source file lists one code twice; `str(self)` is the CLI line."""


class Ref(NamedTuple):
    code: str
    label: str


class LinkedRef(NamedTuple):
    kind: str
    scheme: str
    code: str
    label: str


class CodeView(NamedTuple):
    scheme: str
    code: str
    label: str
    level: int
    parent: Ref | None
    children: list[Ref]
    links: list[LinkedRef]


def read_codes_and_links(src: Path) -> Parsed:
    """Everything the four files and two reference CSVs hold; nothing is stored yet."""
    for rel in SOURCE_FILES:
        if not (src / rel).is_file():
            raise MissingFile(f"missing file: {rel}")
    nace, cpa = parse_nace(src / NACE_FILE), parse_cpa(src / CPA_FILE)
    cn_hs = parse_cn_hs(src / CN_FILE, src / BACI_FILE)
    exiobase = exiobase_parsed()
    cpa_classes = [c.code for c in cpa if c.level == 4]
    links = cpa_nace_links(cpa_classes) + cn_hs.links + exiobase.links
    return Parsed(nace + cpa + cn_hs.codes + exiobase.codes, links)


def _reject_duplicates(codes: list[Code]) -> None:
    seen = Counter((c.scheme, c.code) for c in codes)
    for (scheme, code), n in seen.items():
        if n > 1:
            raise DuplicateCode(f"duplicate code {scheme} {code}")


def import_backbone(src: Path) -> list[str]:
    """Replace all backbone rows with those of `src` (the `phase2-sources` folder); returns the six report lines."""
    parsed = read_codes_and_links(src)
    _reject_duplicates(parsed.codes)
    with transaction() as session:
        session.execute(delete(m.BackboneLink))
        session.execute(delete(m.BackboneCode))
        session.execute(insert(m.BackboneCode), [c._asdict() for c in parsed.codes])
        session.execute(insert(m.BackboneLink), [link._asdict() for link in parsed.links])
    per_scheme = Counter(c.scheme for c in parsed.codes)
    lines = [f"{scheme} {per_scheme[scheme]} codes" for scheme in (NACE, CPA, HS, CN, EXIOBASE)]
    return lines + [f"links {len(parsed.links)}"]


def lookup(session: Session, scheme: str, code: str) -> CodeView | None:
    row = session.get(m.BackboneCode, (scheme, code))
    if row is None:
        return None
    parent = session.get(m.BackboneCode, (scheme, row.parent_code)) if row.parent_code else None
    children = session.execute(
        select(m.BackboneCode.code, m.BackboneCode.label).where(m.BackboneCode.scheme == scheme, m.BackboneCode.parent_code == code)
    ).all()
    return CodeView(
        scheme, code, row.label, row.level,
        Ref(parent.code, parent.label) if parent else None,
        sorted(Ref(c, label) for c, label in children),
        _links_of(session, scheme, code),
    )


def _links_of(session: Session, scheme: str, code: str) -> list[LinkedRef]:
    """Links in either direction, as seen from this code, sorted by the other end's scheme and code."""
    link, other = m.BackboneLink, m.BackboneCode
    forward = select(link.kind, other.scheme, other.code, other.label).where(
        link.from_scheme == scheme, link.from_code == code, other.scheme == link.to_scheme, other.code == link.to_code
    )
    backward = select(link.kind, other.scheme, other.code, other.label).where(
        link.to_scheme == scheme, link.to_code == code, other.scheme == link.from_scheme, other.code == link.from_code
    )
    rows = session.execute(forward).all() + session.execute(backward).all()
    return sorted((LinkedRef(*r) for r in rows), key=lambda r: (r.scheme, r.code))
