"""`OperationsSource`: Data Hub's open issues, output catalog and feed overview as JSON rows, read without any model
call (the deterministic replacement for Smart Search; spec agent-semantic-layer-ontology, Phase 2.2)."""

from __future__ import annotations

import json
from datetime import date

from pydantic import BaseModel


def _jsonable(rows: list[dict]) -> list[dict]:
    def enc(v):
        return v.model_dump(mode="json") if isinstance(v, BaseModel) else str(v)

    return json.loads(json.dumps(rows, default=enc))


class DataHubOperationsSource:
    def rows(self, target: str) -> list[dict]:
        from arp import catalog
        from arp.config import get_settings
        from arp.portfolio import feeds, issues
        from arp.storage import factories
        from arp.storage.identifier_map import IdentifierMapStore

        settings = get_settings()
        store = factories.get_portfolio_store()
        idmap = IdentifierMapStore(settings.identifier_map_path, dsn=settings.postgres_dsn)
        if target == "issues":
            rows = issues.open_issues(store, idmap, factories.get_run_store(), date.today())
        elif target == "outputs":
            rows = catalog.catalog(runs_dir=settings.runs_dir, run_store=factories.get_run_store(),
                                   taxonomy=factories.get_taxonomy_store(), reports=factories.get_reporting_store())
        else:
            rows = feeds.overview(store, idmap, date.today())
        return _jsonable(rows)
