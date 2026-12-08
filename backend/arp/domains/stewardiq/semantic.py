"""`StewardshipSource`: StewardIQ engagements, objectives, commitments and vote meetings, each keyed back to the
registry company through the stewardship key rules; keys that do not bridge are reported, never dropped
(spec agent-semantic-layer-ontology, Phase 2.1)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from sqlalchemy import select, text

from arp.db.postgres_models import (
    StwCommitmentModel,
    StwEngagementModel,
    StwObjectiveModel,
    VoteMeetingModel,
)
from arp.db.session import transaction
from arp.domains.data_hub.public import stw_company_uuid

OPEN_ENGAGEMENT = ("open", "stalled")
OPEN_COMMITMENT = ("open",)


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v is not None else None


class PostgresStewardshipSource:
    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = dsn

    @staticmethod
    def _bridge(s) -> tuple[dict[str, str | None], dict[str, str | None]]:
        """stw company key -> registry UUID (or None), and key -> name. A row's own `company_uuid` (added by migration
        0004, set by the war-room and VOICE seeds) wins over the key rules. Read through to_jsonb so a schema without
        that column (before 0004) still works."""
        keys, names = {}, {}
        rows = s.execute(text("SELECT company_id, name, to_jsonb(c) ->> 'company_uuid' FROM stw_companies c"))
        for key, name, own in rows:
            cid = own or stw_company_uuid(s, key)
            keys[key], names[key] = (str(cid) if cid else None), name
        return keys, names

    def engagements(
        self, company_uuids: list[str] | None, *, status: str | None, theme: str | None,
        include_commitments: bool, include_votes: bool,
    ) -> tuple[list[dict], list[str]]:
        with transaction(self.dsn) as s:
            keys, names = self._bridge(s)
            wanted = list(keys) if company_uuids is None else [k for k, v in keys.items() if v in set(company_uuids)]
            q = select(StwEngagementModel).where(StwEngagementModel.company_id.in_(wanted))
            if status is not None:
                q = q.where(StwEngagementModel.status == status)
            if theme is not None:
                q = q.where(StwEngagementModel.theme == theme)
            engagements = s.scalars(q.order_by(StwEngagementModel.company_id, StwEngagementModel.engagement_id)).all()
            ids = [e.engagement_id for e in engagements]
            objectives, commitments, meetings = defaultdict(list), defaultdict(list), defaultdict(list)
            for o in s.scalars(select(StwObjectiveModel).where(StwObjectiveModel.engagement_id.in_(ids))
                               .order_by(StwObjectiveModel.objective_id)):
                objectives[o.engagement_id].append({"objective_id": o.objective_id, "description": o.description,
                                                    "status": o.status, "target_date": o.target_date})
            if include_commitments:
                for c in s.scalars(select(StwCommitmentModel).where(StwCommitmentModel.engagement_id.in_(ids))
                                   .order_by(StwCommitmentModel.commitment_id)):
                    commitments[c.engagement_id].append({"commitment_id": c.commitment_id, "text": c.text,
                                                         "status": c.status, "target_date": c.target_date})
            if include_votes:
                for v in s.scalars(select(VoteMeetingModel).where(
                        VoteMeetingModel.company_id.in_({e.company_id for e in engagements}))
                        .order_by(VoteMeetingModel.meeting_date, VoteMeetingModel.meeting_id)):
                    meetings[v.company_id].append({"meeting_id": v.meeting_id, "meeting_date": _iso(v.meeting_date),
                                                   "meeting_type": v.meeting_type})
            rows = [
                {
                    "engagement_id": e.engagement_id, "company_id": keys.get(e.company_id),
                    "stw_company_id": e.company_id, "company_name": names.get(e.company_id), "theme": e.theme,
                    "status": e.status, "severity": e.severity, "milestone_stage": e.milestone_stage,
                    "escalation_stage": e.escalation_stage, "started_at": _iso(e.started_at),
                    "objectives": objectives[e.engagement_id], "commitments": commitments[e.engagement_id],
                    "vote_meetings": meetings[e.company_id],
                }
                for e in engagements
            ]
        unmapped = sorted({r["stw_company_id"] for r in rows if r["company_id"] is None})
        return rows, unmapped

    def open_counts(self, company_uuids: list[str], metric_id: str) -> dict[str, int]:
        """Open engagements (`open`, `stalled`) or open commitments per registry company."""
        with transaction(self.dsn) as s:
            keys, _names = self._bridge(s)
            wanted = set(company_uuids)
            by_key = {k: v for k, v in keys.items() if v in wanted}
            E, C = StwEngagementModel, StwCommitmentModel
            if metric_id == "open_engagements":
                q = select(E.company_id).where(E.company_id.in_(by_key), E.status.in_(OPEN_ENGAGEMENT))
            else:
                q = select(E.company_id).join(C, C.engagement_id == E.engagement_id).where(
                    E.company_id.in_(by_key), C.status.in_(OPEN_COMMITMENT))
            counts: dict[str, int] = defaultdict(int)
            for key in s.scalars(q):
                counts[by_key[key]] += 1
        return dict(counts)
