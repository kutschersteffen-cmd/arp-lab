"""`EntityResolver` over the company registry: typed identifiers and names to `companies.id`, ambiguity explicit
(spec agent-semantic-layer-ontology, Phase 2.1)."""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from uuid import UUID

from sqlalchemy import func, select

from arp.db import models as m
from arp.db.companies import normalise_identifier
from arp.db.company_view import resolve_ref
from arp.db.postgres_models import CompanyModel, PortfolioModel, SecurityModel, StwCompanyModel
from arp.db.session import transaction
from arp.platform.semantic.ports import CompanyInfo, NameHit


def name_key(text: str) -> str:
    """NFKD, case-folded, accents dropped, letters and digits only ("Nestlé S.A." and "nestle sa" agree)."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if c.isalnum())


def _uuid(text: str) -> UUID | None:
    try:
        return UUID(text)
    except ValueError:
        return None


def stw_company_uuid(session, key: str) -> UUID | None:
    """The registry company a `stw_companies` key names, by the `db/stewardship_keys.py` rules: the key is a universe
    id, or `isin_<ISIN>`."""
    found = resolve_ref(session, f"UNIVERSE:{key}")
    if found is None and key.startswith("isin_"):
        found = resolve_ref(session, f"ISIN:{key[5:]}")
    return found


def describe_companies(session, ids: list[UUID]) -> dict[str, CompanyInfo]:
    if not ids:
        return {}
    idents: dict[UUID, list[tuple[str, str]]] = defaultdict(list)
    for i in session.scalars(
        select(m.CompanyIdentifier)
        .where(m.CompanyIdentifier.company_id.in_(ids), m.CompanyIdentifier.valid_to.is_(None))
        .order_by(m.CompanyIdentifier.scheme, m.CompanyIdentifier.value)
    ):
        idents[i.company_id].append((i.scheme, i.value))
    return {
        str(c.id): CompanyInfo(company_uuid=str(c.id), name=c.name, country=c.country, sector=c.sector,
                               is_restricted=bool(c.is_restricted), identifiers=tuple(idents[c.id]))
        for c in session.scalars(select(m.Company).where(m.Company.id.in_(ids)))
    }


def _rank(hit: tuple[UUID, str, bool, str], key: str) -> tuple:
    _cid, name, exact, _reason = hit
    return (not exact, not name_key(name).startswith(key), len(name), name)


class PostgresEntityResolver:
    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = dsn

    def search(self, query: str, kind: str, limit: int) -> list[NameHit]:
        with transaction(self.dsn) as s:
            if kind == "portfolio":
                return self._named(query, [(p.portfolio_id, p.name) for p in s.scalars(select(PortfolioModel))], limit)
            if kind == "sector":
                sectors = s.scalars(select(m.Company.sector).where(m.Company.sector.is_not(None)).distinct()).all()
                return self._named(query, [(x, x) for x in sectors], limit)
            return self._companies(s, query.strip(), limit)

    @staticmethod
    def _named(query: str, items: list[tuple[str, str]], limit: int) -> list[NameHit]:
        key = name_key(query)
        hits = [
            NameHit(id=i, name=n, exact=i == query.strip() or name_key(n) == key,
                    match_reason="id" if i == query.strip() else "name" if name_key(n) == key else "name contains")
            for i, n in items if key and (i == query.strip() or key in name_key(n))
        ]
        return sorted(hits, key=lambda h: (not h.exact, len(h.name), h.name))[:limit]

    def _companies(self, s, q: str, limit: int) -> list[NameHit]:
        found: dict[UUID, tuple[UUID, str, bool, str]] = {}

        def add(cid: UUID | None, name: str, exact: bool, reason: str) -> None:
            if cid is not None and (cid not in found or (exact and not found[cid][2])):
                found[cid] = (cid, name, exact, reason)

        if (cid := _uuid(q)) is not None:
            add(resolve_ref(s, str(cid)), q, True, "id")
        scheme, sep, value = q.partition(":")
        if sep and scheme.strip().isupper() and value.strip():
            add(resolve_ref(s, q), q, True, f"identifier {scheme.strip().upper()}")
        else:
            for ident in s.scalars(select(m.CompanyIdentifier).where(
                    m.CompanyIdentifier.valid_to.is_(None),
                    m.CompanyIdentifier.value.in_({normalise_identifier("", q), normalise_identifier("CIK", q)}))):
                add(ident.company_id, q, True, f"identifier {ident.scheme}")
        key = name_key(q)
        if key:
            for cid, name in s.execute(select(m.Company.id, m.Company.name)):
                nk = name_key(name or "")
                if nk == key or key in nk:
                    add(cid, name, nk == key, "name" if nk == key else "name contains")
            for cid, name in s.execute(select(SecurityModel.company_uuid, SecurityModel.name)
                                       .where(SecurityModel.company_uuid.is_not(None))):
                if key in name_key(name or ""):
                    add(cid, name, False, "security name")
            for row in s.scalars(select(StwCompanyModel).where(StwCompanyModel.name.is_not(None))):
                if key in name_key(row.name):
                    add(stw_company_uuid(s, row.company_id), row.name, False, "stewardship name")
        ordered = sorted(found.values(), key=lambda h: _rank(h, key))[:limit]
        info = describe_companies(s, [h[0] for h in ordered])
        return [
            NameHit(id=str(cid), name=info[str(cid)].name if str(cid) in info else name, exact=exact,
                    match_reason=reason, company=info.get(str(cid)))
            for cid, name, exact, reason in ordered
        ]

    def resolve_refs(self, refs: list[str]) -> dict[str, str | None]:
        with transaction(self.dsn) as s:
            return {ref: (str(u) if (u := resolve_ref(s, ref)) else None) for ref in refs}

    def describe(self, company_uuids: list[str]) -> dict[str, CompanyInfo]:
        ids = [u for c in company_uuids if (u := _uuid(c)) is not None]
        with transaction(self.dsn) as s:
            return describe_companies(s, ids)

    def bridge_company_keys(self, company_uuids: list[str]) -> dict[str, list[str]]:
        """Each company's active typed keys (`UNIVERSE:…`, `ISIN:…`, …) for joins into legacy-keyed stores."""
        return {cid: [f"{s}:{v}" for s, v in info.identifiers] for cid, info in self.describe(company_uuids).items()}


def legacy_keys(session, company_uuids: list[str]) -> dict[str, set[str]]:
    """company UUID -> the legacy (universe, PortfolioStore) company ids that name it, original case kept: the
    `UNIVERSE` aliases matched case-insensitively against `legacy_companies` (and as stored and lower-cased), plus
    the securities' universe ids."""
    ids = [u for c in company_uuids if (u := _uuid(c)) is not None]
    out: dict[str, set[str]] = {str(u): set() for u in ids}
    if not ids:
        return out
    universe = {
        v: str(cid) for cid, v in session.execute(
            select(m.CompanyIdentifier.company_id, m.CompanyIdentifier.value).where(
                m.CompanyIdentifier.company_id.in_(ids), m.CompanyIdentifier.scheme == m.IdScheme.UNIVERSE,
                m.CompanyIdentifier.valid_to.is_(None)))
    }
    if universe:
        for legacy in session.scalars(select(CompanyModel.company_id).where(func.upper(CompanyModel.company_id).in_(universe))):
            out[universe[legacy.upper()]].add(legacy)
        for v, cid in universe.items():  # the alias is stored upper-cased; universe ids are usually lower-case
            out[cid] |= {v, v.lower()}
    for cid, legacy in session.execute(select(SecurityModel.company_uuid, SecurityModel.company_id).where(
            SecurityModel.company_uuid.in_(ids), SecurityModel.company_id.is_not(None))):
        out[str(cid)].add(legacy)
    return out
