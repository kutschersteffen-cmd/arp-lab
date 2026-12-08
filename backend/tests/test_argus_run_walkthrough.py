"""The run-wide walkthrough: totals from the manifest, the verifier disagreements from the rows, seconds per value from the traces."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store
from arp.api.main import app
from arp.job_runtime.trace import trace_path
from arp.schemas.common import RunManifest
from arp.storage.run_store import RunStore

pytestmark = pytest.mark.usefixtures("pg")


def row(field_id, name, **over):
    return {"field_id": field_id, "field_name": name, "period_end": "2025-12-31", "review_reasons": [], **over}


@pytest.fixture
def client(tmp_path, pg, monkeypatch):
    rs = RunStore(pg, tmp_path / "runs")
    start = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
    monkeypatch.setattr("arp.db.runs.now_iso", lambda: (start + timedelta(seconds=462)).isoformat())  # a save stamps updated_at: the run's end
    rs.save_manifest(RunManifest(run_id="r1", run_type="extraction", created_at=start.isoformat(),
                                 input_tokens=1_000_000, output_tokens=180_000, estimated_cost_usd=6.12))
    rs.append_result("r1", {"company_id": "c1", "name": "Alpha", "fields": [row("capex", "Capex", review_reasons=["verifier_disagrees"]), row("rev", "Revenue")]})
    rs.append_result("r1", {"company_id": "c2", "name": "Beta", "fields": [row("capex", "Capex")]})
    trace_path(rs, "r1", "c1").parent.mkdir(parents=True, exist_ok=True)
    trace_path(rs, "r1", "c1").write_text(json.dumps({"fields": {"capex": {"seconds": {"extract": 30.0, "verify": 12.5, "aggregate": 5.5}}}}))
    app.dependency_overrides[get_run_store] = lambda: rs
    app.dependency_overrides[current_user] = lambda: Principal(user_id="a", name="A", role="analyst")
    yield TestClient(app)
    app.dependency_overrides.pop(get_run_store, None)
    app.dependency_overrides.pop(current_user, None)


def test_the_run_in_numbers(client):  # AC-43
    body = client.get("/api/argus/runs/r1/walkthrough").json()
    assert (body["values"], body["seconds"], body["tokens"], body["cost_usd"], body["disagreed"]) == (3, 462, 1_180_000, 6.12, 1)
    capex = next(c for c in body["cells"] if c["company_id"] == "c1" and c["field"] == "Capex")
    assert capex["seconds"] == 48.0 and capex["steps"] == {"find": 0, "extract": 30.0, "check": 12.5, "combine": 5.5}
    assert next(c for c in body["cells"] if c["company_id"] == "c2")["seconds"] == 0
    assert body["reads"] == {"c1": None, "c2": None}  # no step tally was kept


def test_an_unknown_run_is_404(client):
    assert client.get("/api/argus/runs/nope/walkthrough").status_code == 404
