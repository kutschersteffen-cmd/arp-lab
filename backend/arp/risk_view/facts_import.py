"""`arp risk-view import`: a risk-view directory into the fact ledger (spec company-risk-facts).

Registers each company and its 10-K, then records every risk, its theme and each mitigation as an
auto-accepted fact cited to the filing. Idempotent: an observation whose current fact already holds
the same value is never recorded again."""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from arp.db.companies import normalise_identifier, resolve_company
from arp.db.fields import SchemaRegistry
from arp.db.models import CompanyFact, CompanyIdentifier, Document, IdScheme, Route, SourceKind, ValueState
from arp.db.observation_types import CitationIn, ObservationIn
from arp.db.observations import record
from arp.db.session import transaction
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition

SCHEMA_ID = "sch_risk_factors_v1"
FIELD_IDS = ("risk_factor", "risk_factor_theme", "risk_mitigation")
THEMES_FILE = Path(__file__).parent / "data" / "themes.json"
_NOT_CATEGORIES = {"table of contents", "risk factors summary", "consolidated financial statements", "k factors"}
_PERIOD = re.compile(r"-(\d{8})\.htm[l]?$", re.IGNORECASE)


class _Conflict(Exception):
    """The company's identifiers match more than one registered company; its transaction rolls back."""


def clean_category(category: str | None, company_name: str) -> str | None:
    """The view's category when it reads as a 10-K sub-heading, else None (spec: shown category)."""
    c = (category or "").strip()
    if not c or not ("A" <= c[0] <= "Z") or c.endswith((".", ":")):
        return None
    if c.casefold() in _NOT_CATEGORIES or c.casefold() == company_name.strip().casefold():
        return None
    return c


def _schema() -> DataPointSchema:
    themes = [*json.loads(THEMES_FILE.read_text()), "other"]
    common = {"extraction_instructions": "Imported from arp risk-view; not extracted.", "version": 1}
    return DataPointSchema(schema_id=SCHEMA_ID, name="Risk factors (10-K Item 1A)", fields=[
        FieldDefinition(field_id="risk_factor", name="Risk factor", data_type=FieldDataType.STRING,
                        description="A risk the company names in its 10-K Item 1A, as its heading verbatim.", **common),
        FieldDefinition(field_id="risk_factor_theme", name="Risk factor theme", data_type=FieldDataType.ENUM,
                        allowed_values=themes,
                        description="The house theme of a risk factor (`themes.json` key or `other`).", **common),
        FieldDefinition(field_id="risk_mitigation", name="Risk mitigation", data_type=FieldDataType.STRING,
                        description="A mitigation the 10-K states for a risk factor, quoted verbatim from that risk's text.",
                        **common),
    ])


def ensure_schema(dsn: str) -> None:
    """Saves the three fields and releases the version `save` returns unless it is released already."""
    registry = SchemaRegistry(dsn)
    saved = registry.save(_schema())
    if not saved.release_flag:
        registry.release(SCHEMA_ID, saved.version, released_by="risk_view_import")


def period_end(source_url: str) -> date:
    m = _PERIOD.search(source_url)
    if not m:
        raise ValueError(f"no YYYYMMDD period end in {source_url}")
    d = m.group(1)
    return date(int(d[:4]), int(d[4:6]), int(d[6:]))


def _observations(company_id, view: dict, filing: dict, doc_id: str, name: str) -> list[ObservationIn]:
    pe = period_end(filing["source_url"])

    def obs(field_id: str, basis: str, value: str, quote: str, location: str) -> ObservationIn:
        return ObservationIn(
            company_id=company_id, field_id=field_id, field_version=1, source_kind=SourceKind.EXTRACTION,
            period_end=pe, basis=basis, value=value, value_state=ValueState.FOUND, route=Route.AUTO_ACCEPT,
            method="risk_view_import", run_id=None,
            citations=[CitationIn(doc_id=doc_id, quote=quote, grounded=True, page=None, location=location)],
        )

    out = []
    for r in view["risks"]:
        cat = clean_category(r.get("category"), name)
        loc = f"Item 1A › {cat}" if cat else "Item 1A"
        out.append(obs("risk_factor", r["id"], r["heading"], r["heading"], loc))
        out.append(obs("risk_factor_theme", r["id"], r["theme"], r["heading"], loc))
        for n, mit in enumerate(r.get("mitigations") or [], start=1):
            out.append(obs("risk_mitigation", f"{r['id']}.m{n}", mit["quote"], mit["quote"], loc))
    return out


def _add_ticker(session, company_id, ticker: str) -> str | None:
    """An active TICKER identifier for the company, unless it has one or another company holds the value."""
    value = normalise_identifier(IdScheme.TICKER, ticker)
    active = CompanyIdentifier.valid_to.is_(None)
    if session.scalar(select(CompanyIdentifier.id).where(
            CompanyIdentifier.company_id == company_id, CompanyIdentifier.scheme == IdScheme.TICKER.value, active)):
        return None
    holder = session.scalar(select(CompanyIdentifier.company_id).where(
        CompanyIdentifier.scheme == IdScheme.TICKER.value, CompanyIdentifier.value == value, active))
    if holder is not None:
        return f"warn {ticker}: ticker held by another company"
    session.add(CompanyIdentifier(company_id=company_id, scheme=IdScheme.TICKER.value, value=value))
    session.flush()
    return None


def _unchanged(session, company_id, observations: list[ObservationIn]) -> set[tuple]:
    """Keys (field, period_end, basis) whose current fact already holds the observation's value."""
    if not observations:
        return set()
    rows = session.execute(select(CompanyFact.field_id, CompanyFact.period_end, CompanyFact.basis, CompanyFact.value).where(
        CompanyFact.company_id == company_id, CompanyFact.field_id.in_(FIELD_IDS), CompanyFact.valid_to.is_(None),
        CompanyFact.period_end.in_({o.period_end for o in observations}),
    )).all()
    current = {(f, pe, b): v for f, pe, b, v in rows}
    return {(o.field_id, o.period_end, o.basis) for o in observations
            if current.get((o.field_id, o.period_end, o.basis), object()) == o.value}


def _import_company(session, row: dict, filing: dict, views: list[dict], echo: Callable[[str], None]) -> tuple[int, int, int, int]:
    ticker = row["ticker"]
    cik = (row.get("cik") or "").strip() or str(filing.get("cik") or "")
    res = resolve_company(session, CompanyRef(company_id=ticker, name=row["name"], cik=cik or None, country="US",
                                              sector=row.get("sector") or None))
    if res.conflict:
        raise _Conflict(ticker)
    if warning := _add_ticker(session, res.company_id, ticker):
        echo(warning)
    doc_id = f"sec-{filing['accession']}"
    session.execute(insert(Document).values(
        doc_id=doc_id, company_id=res.company_id, universe_id=ticker, doc_type="10-K",
        title=f"{row['name']} 10-K FY{filing['fiscal_year']}", content_key=filing["accession"],
        source_url=filing["source_url"], local_path=None,
    ).on_conflict_do_nothing(index_elements=["doc_id"]))
    observations = [o for v in views for o in _observations(res.company_id, v, filing, doc_id, row["name"])]
    same = _unchanged(session, res.company_id, observations)
    fresh = [o for o in observations if (o.field_id, o.period_end, o.basis) not in same]
    record(session, fresh)
    risks = sum(len(v["risks"]) for v in views)
    mitigations = sum(len(r.get("mitigations") or []) for v in views for r in v["risks"])
    return risks, mitigations, len(observations), len(fresh)


def import_dir(directory: Path, dsn: str, echo: Callable[[str], None]) -> int:
    """Imports every `views/<TICKER>/<FY>.json` under `directory`; returns the exit code (1 if any view was skipped)."""
    with (directory / "companies.csv").open(newline="", encoding="utf-8") as f:
        companies = {r["ticker"]: r for r in csv.DictReader(f)}
    filings: dict[str, list[dict]] = {}
    for fl in json.loads((directory / "filings.json").read_text()):
        filings.setdefault(fl["ticker"], []).append(fl)
    ensure_schema(dsn)
    failed = False
    totals = [0, 0, 0, 0, 0]  # companies, risks, mitigations, facts, new
    for folder in sorted(p for p in (directory / "views").iterdir() if p.is_dir()):
        ticker = folder.name
        views = [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))]
        if not views:
            continue
        if ticker not in companies:
            echo(f"skip {ticker}: not in companies.csv")
            failed = True
            continue
        if ticker not in filings:
            echo(f"skip {ticker}: no filing in filings.json")
            failed = True
            continue
        bad = next((v for v in views if v.get("status") != "ok"), None)
        if bad is not None:
            echo(f"skip {ticker}: status {bad.get('status')}")
            failed = True
            continue
        by_year = {fl["fiscal_year"]: fl for fl in filings[ticker]}
        groups: dict[str, tuple[dict, list[dict]]] = {}  # accession -> (filing, its views)
        for v in views:
            fl = by_year.get(v.get("fiscal_year"), filings[ticker][-1])
            groups.setdefault(fl["accession"], (fl, []))[1].append(v)
        try:
            with transaction(dsn) as session:
                counts = [0, 0, 0, 0]
                for fl, vs in groups.values():
                    got = _import_company(session, companies[ticker], fl, vs, echo)
                    counts = [a + b for a, b in zip(counts, got, strict=True)]
        except _Conflict:
            echo(f"skip {ticker}: identifiers match more than one registered company")
            failed = True
            continue
        risks, mitigations, facts, new = counts
        echo(f"ok {ticker}: {risks} risks, {mitigations} mitigations, {facts} facts ({new} new)")
        totals = [t + c for t, c in zip(totals, [1, *counts], strict=True)]
    echo(f"{totals[0]} companies, {totals[1]} risks, {totals[2]} mitigations, {totals[3]} facts ({totals[4]} new)")
    return 1 if failed else 0
