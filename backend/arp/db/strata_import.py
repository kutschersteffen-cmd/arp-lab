"""`arp db companies import-strata` (spec company-data-model, slice 3): registers the MSCI World constituents of a
STRATA dataset, adds their GICS and NACE codes, and loads their financials as provider values. One caller-owned
transaction; the dataset's shape and rules live in `arp.db.strata_dataset`."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.companies import lookup, merge, normalise_identifier, resolve
from arp.db.company_data import ClassRow, write_classifications
from arp.db.providers import ProviderRow, ensure_source, ingest_rows, record_load
from arp.db.strata_dataset import (
    SOURCES,
    financial_rows,
    gics_code,
    gics_codes,
    has_shared_cik,
    period_end_in,
    segment_rows,
    shared_ciks,
    source_slug,
    trim_company,
    trim_constituent,
)

CLASSIFICATION_SOURCE = "strata_msci_world"
_FIELD_DEFINITION = {"group": "financials"}


@dataclass
class Imported:
    """A constituent registered in this run; `new` when the company did not exist before."""

    constituent: dict
    company_id: UUID
    new: bool


@dataclass
class Registered:
    imported: list[Imported] = field(default_factory=list)
    unmatched: int = 0
    notes: list[str] = field(default_factory=list)  # one line per merge, done or refused


@dataclass
class Report:
    notes: list[str] = field(default_factory=list)
    companies: int = 0
    new: int = 0
    classifications: int = 0
    observations: int = 0
    unmatched: int = 0
    unmapped_gics: int = 0

    def line(self) -> str:
        return (f"{self.companies} companies ({self.new} new), {self.classifications} classifications, "
                f"{self.observations} observations, {self.unmatched} unmatched, {self.unmapped_gics} unmapped gics")


def _add_ticker(session: Session, company_id: UUID, ticker: str | None) -> None:
    """Only when neither the company nor anyone else holds a ticker already (decision 6)."""
    if not ticker or lookup(session, m.IdScheme.TICKER, ticker):
        return
    has_one = session.scalar(select(m.CompanyIdentifier.id).where(
        m.CompanyIdentifier.company_id == company_id, m.CompanyIdentifier.scheme == m.IdScheme.TICKER,
        m.CompanyIdentifier.valid_to.is_(None)))
    if has_one is None:
        session.add(m.CompanyIdentifier(
            company_id=company_id, scheme=m.IdScheme.TICKER, value=normalise_identifier(m.IdScheme.TICKER, ticker)))
        session.flush()


def _merge_pair(session: Session, keep: UUID, drop: UUID, isin: str) -> str | None:
    """Merges `drop` into `keep`; the line to print when it did not (the database refused: the pair stays as it was)."""
    try:
        with session.begin_nested():
            merge(session, keep, drop)
    except DBAPIError:
        return f"could not merge {drop} into {keep} ({isin}); skipped"
    return None


def register_constituents(session: Session, constituents: list[dict], shared: set[str]) -> Registered:
    """The constituents that now have a company. A constituent whose company a constituent before it already
    supplied adds nothing, but still counts as matched. When its ISIN and CIK name two companies (the demo data
    holds some US large caps once by ISIN and once by CIK), the CIK company is merged into the ISIN one."""
    out = Registered()
    seen: set[UUID] = set()
    for c in constituents:
        if not c.get("isin"):
            out.unmatched += 1
            continue
        ids = [(m.IdScheme.ISIN, c["isin"])]
        if c.get("sec_cik") and not has_shared_cik(c, shared):
            ids.append((m.IdScheme.CIK, c["sec_cik"]))
        attrs = {k: c[k] for k in ("country", "sector") if c.get(k)}
        res = resolve(session, ids, name=c.get("name", ""), allow_create=True, attrs=attrs)
        if res.company_id is None and len(res.conflict) == 2:
            keep, drop = res.conflict  # the conflict lists the ISIN's company first
            if refused := _merge_pair(session, keep, drop, c["isin"]):
                out.notes.append(refused)
            else:
                out.notes.append(f"merged {drop} into {keep} ({c['isin']})")
                res = resolve(session, ids, name=c.get("name", ""), allow_create=True, attrs=attrs)
        if res.company_id is None:
            out.unmatched += 1
        elif res.company_id not in seen:
            seen.add(res.company_id)
            _add_ticker(session, res.company_id, c.get("ticker"))
            out.imported.append(Imported(c, res.company_id, res.created))
    return out


def _class_rows(imported: list[Imported]) -> tuple[list[ClassRow], int]:
    """The GICS and NACE rows, and how many constituents' industry has no GICS code."""
    codes = gics_codes()
    rows: list[ClassRow] = []
    unmapped = 0
    for i in imported:
        gics = gics_code(codes, i.constituent.get("industry"))
        if gics:
            rows.append(ClassRow(i.company_id, "GICS", gics, None, "reported", CLASSIFICATION_SOURCE))
        else:
            unmapped += 1
        if i.constituent.get("nace21"):
            rows.append(ClassRow(i.company_id, "NACE2.1", i.constituent["nace21"], None, "mapped", CLASSIFICATION_SOURCE))
    return rows, unmapped


def classify(session: Session, imported: list[Imported], today: date) -> tuple[int, int]:
    """(classifications written, constituents without a GICS code). A code of this source that the
    snapshot no longer names for the company and scheme is closed: the industry changed."""
    rows, unmapped = _class_rows(imported)
    for r in rows:
        session.execute(update(m.CompanyClassification).where(
            m.CompanyClassification.company_id == r.company_id, m.CompanyClassification.scheme == r.scheme,
            m.CompanyClassification.source == CLASSIFICATION_SOURCE, m.CompanyClassification.code != r.code,
            m.CompanyClassification.valid_to.is_(None)).values(valid_to=today))
    new, changed = write_classifications(session, rows, today)
    return new + changed, unmapped


def _rows_of(session: Session, i: Imported, deep: dict[str, dict]) -> list[ProviderRow]:
    """A constituent's financial rows, plus its revenue segments when STRATA read its filing in depth."""
    c = i.constituent
    company = deep.get(c.get("live_company_id") or "")
    if company and (end := company["totals"]["period_end"]):
        year_end = date.fromisoformat(end)
        shift = year_end.year - c["fin"]["fy"]  # a year that ends on 1 January belongs to the year before
        return financial_rows(c, lambda fy: period_end_in(fy + shift, year_end.strftime("%m-%d"))) + segment_rows(c, company)
    fiscal_year_end = session.get(m.Company, i.company_id).fiscal_year_end
    return financial_rows(c, lambda fy: period_end_in(fy, fiscal_year_end))


def _load_request(slug: str, mine: list[Imported], generated_at: str) -> dict:
    """What identifies a source's load: the dataset's date and, for XBRL sources, the revenue concept per ISIN."""
    request: dict = {"dataset_generated_at": generated_at}
    if slug != "strata_jrc":
        request["xbrl_concepts"] = {
            i.constituent["isin"]: i.constituent["fin"]["rev_tag"] for i in mine if i.constituent["fin"].get("rev_tag")}
    return request


def _load_payload(mine: list[Imported], deep: dict[str, dict]) -> bytes:
    """The trimmed constituents followed by their deep companies."""
    live_ids = {i.constituent.get("live_company_id") for i in mine}
    objects = [*(trim_constituent(i.constituent) for i in mine), *(x for key, x in deep.items() if key in live_ids)]
    return json.dumps(objects, sort_keys=True).encode()


def load_financials(session: Session, imported: list[Imported], data: dict, shared: set[str]) -> int:
    """Observations recorded. One load per source; a source whose payload is unchanged is not ingested again."""
    deep = {x["company_id"]: trim_company(x) for x in data.get("companies", [])}
    generated_at = data["generated_at"]
    recorded = 0
    for slug, name in SOURCES.items():
        mine = [i for i in imported
                if source_slug(i.constituent) == slug and not has_shared_cik(i.constituent, shared)]
        if not mine:
            continue
        source_id = ensure_source(session, slug, name=name, kind="file", licence=m.Licence.INTERNAL_ONLY, id_scheme="ISIN")
        load = record_load(
            session, source_id, _load_payload(mine, deep), request=_load_request(slug, mine, generated_at),
            as_of=date.fromisoformat(generated_at[:10]))
        if not load.unchanged:
            rows = [r for i in mine for r in _rows_of(session, i, deep)]
            recorded += ingest_rows(session, load.load_id, rows, _FIELD_DEFINITION).observations
    return recorded


def import_strata(session: Session, data: dict, today: date) -> Report:
    constituents = data["msci_world"]["constituents"]
    shared = shared_ciks(constituents)
    registered = register_constituents(session, constituents, shared)
    imported = registered.imported
    classifications, unmapped = classify(session, imported, today)
    return Report(
        notes=registered.notes, companies=len(imported), new=sum(i.new for i in imported),
        classifications=classifications, observations=load_financials(session, imported, data, shared),
        unmatched=registered.unmatched, unmapped_gics=unmapped,
    )
