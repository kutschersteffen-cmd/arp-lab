"""`TransitionSource`: the transition-plan summary metrics (`tp_*`) of the newest finished assessment run per
company, read the way Ask reads them (spec agent-semantic-layer-ontology, Phase 1.3). Aligned and total CapEx are
stored facts (`tp_aligned_capex_eur`, `tp_total_capex_eur`) and come through the Data Hub `FactSource`."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime

from arp.ask import _FINISHED, _row_from_legacy_record, _row_from_preset_record, is_transition_plan_preset_run
from arp.db.session import transaction
from arp.domains.data_hub.public import PostgresEntityResolver, legacy_keys
from arp.platform.semantic.ports import StoredFact

# tp metric id -> the column of the run's scored row (ask.py `_FIGURES`)
TP_COLUMNS = {
    "tp_indicators_disclosed": "Indicators_Disclosed_Count", "tp_walk_count": "Walk_Disclosed_Count",
    "tp_talk_count": "Talk_Disclosed_Count", "tp_walk_share_pct": "Walk_Share_pct",
    "tp_confidence_pct": "Assessment_Confidence_pct",
}


class RunTransitionSource:
    def __init__(self, dsn: str | None = None, run_store=None) -> None:
        self.dsn = dsn
        self._run_store = run_store

    @property
    def run_store(self):
        if self._run_store is None:
            from arp.storage.factories import get_run_store

            return get_run_store()
        return self._run_store

    def _scored_rows(self, store) -> Iterator[tuple[dict, object]]:
        """(scored row, run) of every finished non-trial transition plan run, newest run first."""
        runs = sorted(
            (r for r in store.list_runs() if (r.run_type == "transition_plan" or is_transition_plan_preset_run(r))
             and r.status in _FINISHED and not r.params.get("trial")),
            key=lambda r: (r.created_at, r.run_id), reverse=True,
        )
        for run in runs:
            build = _row_from_preset_record if is_transition_plan_preset_run(run) else _row_from_legacy_record
            for record in store.read_results(run.run_id):
                yield build(record), run

    def _universe_companies(self, keys: set[str]) -> dict[str, str]:
        """Upper-cased run company key -> company UUID, for the keys that `UNIVERSE:<key>` resolves."""
        resolved = PostgresEntityResolver(self.dsn).resolve_refs([f"UNIVERSE:{k}" for k in sorted(keys)])
        return {k.upper(): cid for k in keys if (cid := resolved[f"UNIVERSE:{k}"])}

    def plan_metrics(self, company_uuids: list[str] | None, metric_ids: list[str]) -> list[StoredFact]:
        """The metrics of each company's newest run row; `company_uuids` None: every company a run scored, its key
        resolved as `UNIVERSE:<key>` (rows whose key resolves to no company are left out)."""
        scored = self._scored_rows(self.run_store)
        if company_uuids is None:
            scored = list(scored)
            by_key = self._universe_companies({row["Company_Id"] for row, _ in scored})
        else:
            with transaction(self.dsn) as s:
                keys = legacy_keys(s, company_uuids)
            by_key = {k.upper(): cid for cid, ks in keys.items() for k in ks | {cid}}
        found: dict[str, tuple[dict, object]] = {}
        for row, run in scored:
            if company_uuids is not None and len(found) == len(company_uuids):
                break
            cid = by_key.get(row["Company_Id"].upper())
            if cid and cid not in found:
                found[cid] = (row, run)
        out = []
        for cid, (row, run) in sorted(found.items()):
            for mid in metric_ids:
                raw = row.get(TP_COLUMNS[mid])
                if raw in (None, ""):
                    continue
                out.append(StoredFact(
                    company_uuid=cid, field_id=mid, period_end=None, basis="", tier="auto_accepted", value=float(raw),
                    valid_from=datetime.fromisoformat(run.created_at), source=f"run:{run.run_id}",
                ))
        return out
