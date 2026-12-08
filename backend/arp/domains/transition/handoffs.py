"""Handoffs out of an assessment (spec Screen 6, D14, D15, D17, D24): live ratified grades for the StewardIQ
worklist, a cohort into a StewardIQ programme, and composed schemas published as Argus presets.

StewardIQ and Argus are reached only through their `public.py`. Where they read back (the worklist's grades, the
preset list), they call a provider that `arp/runtime/container.py::wire()` registers in `arp.platform.hooks`.
"""

from __future__ import annotations

import logging
import uuid

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from arp.config import get_settings
from arp.db.postgres_models import AssessmentHandoffModel, CustomArgusPresetModel
from arp.domains.argus import public as argus
from arp.domains.stewardiq import public as stewardiq
from arp.domains.transition.assessments import get_assessment
from arp.domains.transition.overlays import indicators
from arp.domains.transition.projects import get_project
from arp.domains.transition.store import Conflict, Invalid, NotFound, now, tx
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.transition_barrier.register_mirror import RULEBOOK_SCHEMA_ID

log = logging.getLogger(__name__)
GRADES, PROGRAMME = "stewardship_grades", "stewardship_programme"
COMPOSE_PRESETS = ("transition_plan_indicators", "sch_transition_capex", "sch_transition_plan_actions",
                   "sch_transition_delivery_kpis")
_ASK_VERDICTS = ("tech_barrier_dependent", "unfunded_delayed")


def _record(project_id: str, assessment_id: str, kind: str, payload: dict) -> dict:
    handoff_id = f"hof_{uuid.uuid4().hex[:12]}"
    with tx() as session:
        session.add(AssessmentHandoffModel(handoff_id=handoff_id, project_id=project_id, assessment_id=assessment_id,
                                           kind=kind, payload=payload))
    return get_handoff(project_id, handoff_id)


def get_handoff(project_id: str, handoff_id: str) -> dict:
    get_project(project_id)
    with tx() as session:
        row = session.get(AssessmentHandoffModel, handoff_id)
        if row is None or row.project_id != project_id:
            raise NotFound(f"unknown handoff {handoff_id}")
        return {"handoff_id": row.handoff_id, "project_id": row.project_id, "assessment_id": row.assessment_id,
                "kind": row.kind, "created_at": row.created_at.isoformat(), **row.payload}


# --- live grades (D14, D26) --------------------------------------------------------------------------------


def handoff_grades(project_id: str, assessment_id: str, by: str, issuer_ids: list[str] | None = None) -> dict:
    """Every rated company of the assessment (or the `issuer_ids` among them) with its band's StewardIQ grade."""
    assessment = get_assessment(project_id, assessment_id)
    wanted = set(issuer_ids) if issuer_ids else None
    grades = {c["issuer_ref"]: {"grade": c["stewardiq_grade"], "letter_rating": c["letter_rating"],
                                "scorecard_id": assessment["scorecard_id"],
                                "scorecard_version": assessment["scorecard_version"]}
              for c in assessment["companies"]
              if c["stewardiq_grade"] is not None and (wanted is None or c["issuer_ref"] in wanted)}
    return _record(project_id, assessment_id, GRADES, {"grades": grades, "by": by, "at": now()})


def _grade_rows(project_id: str | None) -> list[AssessmentHandoffModel]:
    with tx() as session:
        query = select(AssessmentHandoffModel).where(AssessmentHandoffModel.kind == GRADES)
        if project_id is not None:
            query = query.where(AssessmentHandoffModel.project_id == project_id)
        rows = list(session.scalars(query.order_by(AssessmentHandoffModel.created_at)))
        session.expunge_all()
        return rows


def ratified_grades(project_id: str) -> dict[str, tuple[str, int]]:
    """issuer_id -> (letter rating, scorecard version) of the project's latest grade handoff per issuer."""
    out: dict[str, tuple[str, int]] = {}
    for row in _grade_rows(project_id):
        for iid, g in row.payload["grades"].items():
            out[iid] = (g["letter_rating"], g["scorecard_version"])
    return out


def live_grades() -> dict[str, str]:
    """issuer_id -> StewardIQ grade (`A`–`F`); across projects the most recent handoff wins (D26). The worklist's
    grade provider. Empty when no database is configured."""
    if not get_settings().postgres_dsn:
        return {}
    out: dict[str, str] = {}
    for row in _grade_rows(None):
        out.update({iid: g["grade"] for iid, g in row.payload["grades"].items()})
    return out


# --- programme handoff (D15) -------------------------------------------------------------------------------


def _scored_zero(group: dict, rules: dict[str, str]) -> list[str]:
    """Indicators that scored 0: output 0, or missing under `score_0` (D6)."""
    return [iid for iid, ind in group["indicators"].items()
            if ind["output"] == 0 or (ind["output"] is None and rules.get(iid) == "score_0")]


def _asks(company: dict | None, policies: dict[str, str], questions: dict[str, str]) -> list[dict]:
    if company is None:
        return []
    asks = [{"kind": "indicator", "indicator_id": iid, "text": questions.get(iid) or iid}
            for group in company["groups"].values() for iid in _scored_zero(group, policies)]
    asks += [{"kind": "lever", "lever": lv.get("name"), "verdict": lv["verdict"]}
             for lv in company.get("levers", []) if lv["verdict"] in _ASK_VERDICTS]
    return asks


def _programme(programmes, body: dict, by: str) -> str:
    if body.get("programme_id"):
        return body["programme_id"]
    name = (body.get("programme_name") or "").strip()
    if not name:
        raise Invalid("give programme_id or programme_name")
    existing = next((p for p in programmes.programmes() if p["name"].lower() == name.lower()), None)
    if existing is not None:
        return existing["programme_id"]
    try:
        return programmes.create(name, by)["programme_id"]
    except ValueError as exc:
        raise Invalid(str(exc)) from None


def handoff_programme(project_id: str, assessment_id: str, body: dict, by: str) -> dict:
    """Adds the issuers as `proposed` members (the programme's confirm step is unchanged) and records the asks."""
    issuer_ids = list(dict.fromkeys(body.get("issuer_ids") or []))
    if not issuer_ids:
        raise Invalid("issuer_ids must name at least one company")
    assessment = get_assessment(project_id, assessment_id)
    settings = get_settings()
    programmes = stewardiq.ProgrammeLog(settings.stewardship_streams_dir, dsn=settings.postgres_dsn)
    names = {i["issuer_id"]: i["name"] for i in stewardiq.load_sample()["issuers"]}
    pid = _programme(programmes, body, by)
    try:
        programmes.change(pid, names, issuer_ids, [], [], None, by)
    except KeyError:
        raise NotFound(f"unknown programme {pid}") from None
    except ValueError as exc:
        raise Invalid(str(exc)) from None
    policies = {i["id"]: i["missing_policy"] for g in assessment["definition"]["groups"] for i in g["indicators"]}
    questions = {i["id"]: i.get("question") for i in indicators(project_id)}
    by_ref = {c["issuer_ref"]: c for c in assessment["companies"]}
    members = [{"issuer_id": iid, "company": names.get(iid, iid),
                "asks": _asks(by_ref.get(iid), policies, questions)} for iid in issuer_ids]
    payload = {"programme_id": pid, "issuer_ids": issuer_ids, "members": members,
               "asks": {m["issuer_id"]: m["asks"] for m in members}, "by": by, "at": now()}
    return _record(project_id, assessment_id, PROGRAMME, payload)


# --- Argus presets (Screen 7, D17, D24) --------------------------------------------------------------------


def _bundled_field_id(identifier: str) -> str:
    return "tp_" + identifier.lower().replace(" ", "_")  # as arp/presets/transition_plan.py names them


def _indicator_field(item: dict) -> FieldDefinition:
    data_type = item.get("data_type") or "boolean"
    return FieldDefinition(
        field_id=item["id"], name=item.get("identifier") or item["id"], description=item.get("question") or item["id"],
        data_type=FieldDataType(data_type), extraction_instructions=item.get("guideline") or "",
        allowed_values=item.get("allowed_values") if data_type == "enum" else None, required=False, high_risk=True,
        rules=item.get("rules") or [],
    )


def compose_schema(project_id: str) -> dict:
    """The bundled transition presets' fields with the project's ratified indicator edits applied and its ratified
    analyst-added indicators appended (Screen 3's sync to Screen 7)."""
    project = get_project(project_id)
    fields: dict[str, FieldDefinition] = {}
    for preset_id in COMPOSE_PRESETS:
        for f in argus.PRESETS[preset_id]().fields:
            fields.setdefault(f.field_id, f)
    for item in indicators(project_id):
        if item["status"] != "ratified":
            continue
        if item["has_bundled"]:
            fid = _bundled_field_id(item["identifier"])
            if fid in fields:
                f = fields[fid]
                fields[fid] = f.model_copy(update={
                    "description": item.get("question") or f.description,
                    "extraction_instructions": item.get("guideline") or f.extraction_instructions,
                    "rules": [*f.rules, *(_indicator_field(item).rules)], "version": f.version + 1})
        else:
            fields[item["id"]] = _indicator_field(item)
    schema = DataPointSchema(schema_id=f"sch_ti_{project_id}", name=f"Transition Intel: {project['name']}",
                             description="Composed in the Transition Intel workbench.", fields=list(fields.values()))
    return schema.model_dump(mode="json")


def publish_preset(project_id: str, body: dict, by: str) -> dict:
    """Validates the schema (422 with the invariant's message), refuses a bundled id or the rule-book mirror (409, D17), saves it to the
    schema registry and lists it among the Argus presets under its own `schema_id`."""
    get_project(project_id)
    schema_id = body.get("schema_id") if isinstance(body, dict) else None
    if schema_id in (*argus.PRESETS, RULEBOOK_SCHEMA_ID):
        raise Conflict(f"preset id {schema_id} is bundled")
    try:
        schema = DataPointSchema.model_validate(body)
    except ValidationError as exc:
        raise Invalid("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())) from None
    if schema.schema_id in (*argus.PRESETS, RULEBOOK_SCHEMA_ID):
        raise Conflict(f"preset id {schema.schema_id} is bundled")
    saved = argus.save_schema(schema)
    dump = schema.model_dump(mode="json")
    with tx() as session:
        row = session.get(CustomArgusPresetModel, schema.schema_id)
        if row is not None and row.project_id != project_id:
            raise Conflict(f"preset id {schema.schema_id} belongs to project {row.project_id}")
        if row is None:
            session.add(CustomArgusPresetModel(schema_id=schema.schema_id, project_id=project_id, schema_jsonb=dump))
        else:
            row.project_id, row.schema_jsonb, row.published_at = project_id, dump, func.now()
    log.info("preset %s published by %s (registry v%s)", schema.schema_id, by, saved.version)
    return {"preset_id": schema.schema_id, "registry_version": saved.version, "schema": dump}


def published_presets() -> list[DataPointSchema]:
    """Every published schema, oldest first: the Argus preset provider. Empty without a reachable database, so the
    bundled presets still list."""
    if not get_settings().postgres_dsn:
        return []
    try:
        with tx() as session:
            rows = session.scalars(select(CustomArgusPresetModel).order_by(CustomArgusPresetModel.published_at))
            return [DataPointSchema.model_validate(r.schema_jsonb) for r in rows]
    except OperationalError:
        log.warning("published presets unavailable: database unreachable")
        return []
