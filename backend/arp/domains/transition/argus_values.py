"""Argus accepted values as Plan Analysis inputs (D21): a project's companies are those with analyst inputs or
Argus values, and analyst inputs win per field.

Argus values are the counted current facts (approved, auto-accepted or edited) of the four transition presets,
read from the shared fact store. A company is keyed by its StewardIQ issuer id (`isin_<ISIN>`) where it has an ISIN,
else by its company id.
"""

from __future__ import annotations

from pathlib import PurePath

from sqlalchemy import select, true

from arp.db import models as m
from arp.domains.argus.public import PRESETS
from arp.domains.transition.inputs import COMPANY_FIELDS, stored_inputs
from arp.domains.transition.store import tx
from arp.transition_data.benchmarks import load_benchmarks, sector_for_isic

TRANSITION_PRESETS = ("transition_plan_indicators", "sch_transition_capex", "sch_transition_plan_actions",
                      "sch_transition_delivery_kpis")
COUNTED = (m.FactStatus.APPROVED, m.FactStatus.AUTO_ACCEPTED, m.FactStatus.EDITED)
_BOOLS = {"yes": True, "true": True, "no": False, "false": False}
_US = {"US", "USA", "UNITED STATES"}
_CN = {"CN", "CHN", "CHINA"}
_EU = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT",
       "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"}


def _region(country: str | None) -> str | None:
    c = (country or "").strip().upper()
    if c in _US:
        return "United States"
    if c in _CN:
        return "China"
    return "European Union" if c in _EU else None


def _unwrapped(v):
    return v["value"] if isinstance(v, dict) and "value" in v else v


def _value(v):
    v = _unwrapped(v)
    if isinstance(v, str) and v.strip().lower() in _BOOLS:
        return _BOOLS[v.strip().lower()]
    return v


def argus_companies(field_ids: list[str], raw_fields: frozenset[str] = frozenset()) -> dict[str, dict]:
    """issuer ref -> {company, sector, region, indicators} from the counted current facts of `field_ids`: per field,
    the latest period, the plain basis first. A string such as "yes" becomes a bool, except for
    `raw_fields`, whose values keep their text (an enum value "yes" must stay "yes").""" 
    f = m.CompanyFact
    q = (select(f.company_id, f.field_id, f.value, f.period_end, f.basis, f.status, f.observation_id)
         .where(f.valid_to.is_(None), f.status.in_(COUNTED), f.field_id.in_(field_ids)))
    with tx() as s:
        rows = s.execute(q).all()
        if not rows:
            return {}
        ids = {r.company_id for r in rows}
        companies = {c.id: (c.name, c.isic_code, c.country)
                     for c in s.scalars(select(m.Company).where(m.Company.id.in_(ids)))}
        isins = dict(s.execute(select(m.CompanyIdentifier.company_id, m.CompanyIdentifier.value).where(
            m.CompanyIdentifier.company_id.in_(ids), m.CompanyIdentifier.scheme == m.IdScheme.ISIN,
            m.CompanyIdentifier.valid_to.is_(None))).all())
    picked: dict[tuple, tuple] = {}
    for r in sorted(rows, key=lambda r: (r.period_end is not None, r.period_end, r.basis == ""), reverse=True):
        picked.setdefault((r.company_id, r.field_id), r)
    bench = load_benchmarks()
    out: dict[str, dict] = {}
    for (cid, fid), r in picked.items():
        if cid not in companies:
            continue
        name, isic, country = companies[cid]
        ref = f"isin_{isins[cid]}" if cid in isins else str(cid)
        entry = out.setdefault(ref, {"company": name, "sector": sector_for_isic(bench, isic),
                                     "region": _region(country), "indicators": {}, "levers": [], "origin": "argus",
                                     "argus": {}})
        entry["indicators"][fid] = _unwrapped(r.value) if fid in raw_fields else _value(r.value)
        entry["argus"][fid] = {"status": r.status.value, "observation_id": r.observation_id}
    return out


def transition_field_ids() -> list[str]:
    """The fields of the four transition presets: what Plan Analysis, the audit and assessments read from Argus."""
    return [f.field_id for pid in TRANSITION_PRESETS for f in PRESETS[pid]().fields]


def citations(observation_ids: list[int], primary_only: bool = False) -> dict[int, dict]:
    """observation id -> its primary citation (quote, page and the filed document the viewer opens); a fact with
    none falls back to another citation unless `primary_only`."""
    if not observation_ids:
        return {}
    c, d = m.ValueCitation, m.Document
    q = (select(c.observation_id, c.quote, c.page, d.doc_id, d.title, d.doc_type, d.local_path, d.source_url, d.universe_id,
                d.company_id)
         .join(d, d.doc_id == c.doc_id).where(c.observation_id.in_(observation_ids))
         .where(c.role == m.CitationRole.PRIMARY if primary_only else true())
         .order_by(c.role == m.CitationRole.PRIMARY, c.id.desc()))
    out: dict[int, dict] = {}
    with tx() as s:
        for r in s.execute(q).all():  # primary last, so it wins
            out[r.observation_id] = {
                "quote": r.quote, "page": r.page, "doc_id": r.doc_id, "title": r.title, "doc_type": r.doc_type,
                "company_id": r.universe_id or str(r.company_id), "source_url": r.source_url,
                "filename": PurePath(r.local_path).name if r.local_path else None}
    return out


def project_companies(project_id: str, field_ids: list[str] | None = None) -> dict[str, dict]:
    """Argus values overlaid with the project's analyst inputs, field by field (analyst inputs win). `argus` keeps
    each Argus-sourced field's fact status and observation id; a field an analyst entered is dropped from it."""
    merged = argus_companies(field_ids if field_ids is not None else transition_field_ids())
    for ref, inputs in stored_inputs(project_id).items():
        base = merged.get(ref, {"indicators": {}, "levers": []})
        given = {k: v for k, v in inputs.items() if v is not None and k not in ("indicators", "levers")}
        entered = inputs.get("indicators") or {}
        merged[ref] = {**base, **given,
                       "indicators": {**base.get("indicators", {}), **entered},
                       "levers": inputs.get("levers") or base.get("levers") or [],
                       "argus": {k: v for k, v in (base.get("argus") or {}).items() if k not in entered}}
    for entry in merged.values():
        for k in COMPANY_FIELDS:
            entry.setdefault(k, None)
    return merged
