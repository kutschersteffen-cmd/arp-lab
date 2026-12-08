"""The output catalog: every stored output one function produces and another can consume, in one shape, with what
uses it. Read-only and stateless: it reads the existing stores and the input links consumers already record; nothing
new is stored.

Kinds: universe (saved company lists), run, taxonomy.
"Used by" comes from: a run's universe_path / taxonomy_id (params or inputs.json), and a report's run refs.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from arp.storage.reporting_store import ReportingStore
from arp.storage.run_store import RunStore
from arp.storage.taxonomy_store import TaxonomyStore

KINDS = ("universe", "run", "taxonomy")


def _path_key(p: str) -> str:
    return str(Path(p).resolve())


def universe_label(path: str | Path) -> str:
    """A saved universe's name without its save time: `Showcase_companies_1795950919.json` -> `Showcase companies`."""
    stem, _, epoch = Path(path).stem.rpartition("_")
    return (stem if epoch.isdigit() else Path(path).stem).replace("_", " ")


def universes(runs_dir: Path) -> list[dict]:
    out = []
    for f in sorted((runs_dir / "_universes").glob("*.json")):
        epoch = f.stem.rpartition("_")[2]
        try:
            count = len(json.loads(f.read_text()))
        except (ValueError, OSError):
            continue  # not a universe file
        when = datetime.fromtimestamp(int(epoch), UTC).isoformat() if epoch.isdigit() else None
        out.append({"kind": "universe", "id": _path_key(str(f)), "name": f"{universe_label(f)} ({count} companies)",
                    "version": None, "as_of": when, "status": "saved", "by": None, "count": count})
    return out


def runs(run_store: RunStore) -> list[dict]:
    return [{
        "kind": "run", "id": m.run_id, "version": None, "as_of": m.created_at, "status": m.status.value,
        "name": f"{m.run_type.replace('_', ' ')} · {m.params.get('theme_name') or m.run_id}", "run_type": m.run_type,
        "by": m.params.get("triggered_by"),
    } for m in run_store.list_runs()]


def taxonomies(store: TaxonomyStore) -> list[dict]:
    return [{
        "kind": "taxonomy", "id": t.taxonomy_id, "version": t.version, "as_of": t.ratified_at or t.created_at,
        "status": str(getattr(t.status, "value", t.status)), "name": t.name, "by": t.ratified_by,
    } for t in store.list_all()]


def used_by(run_store: RunStore, reports: ReportingStore) -> dict[tuple[str, str], list[dict]]:
    """(input kind, input id) -> the consumers that recorded reading it."""
    links: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for m in run_store.list_runs():
        consumer = {"kind": "run", "id": m.run_id, "label": f"{m.run_type.replace('_', ' ')} run {m.run_id}"}
        inputs_file = run_store.run_dir(m.run_id) / "inputs.json"
        recorded = {**m.params, **(json.loads(inputs_file.read_text()) if inputs_file.exists() else {})}
        if recorded.get("universe_path"):
            links[("universe", _path_key(recorded["universe_path"]))].append(consumer)
        if recorded.get("taxonomy_id"):
            links[("taxonomy", recorded["taxonomy_id"])].append({**consumer, "version": recorded.get("taxonomy_version")})
    for rep in reports.list_reports():
        req = reports.load_request(rep.report_id)
        for ref in (req.run_refs if req else []):
            links[("run", ref.ref_id)].append({"kind": "report", "id": rep.report_id, "label": f"report {rep.title or rep.report_id}"})
    return links


def catalog(*, runs_dir: Path, run_store: RunStore, taxonomy: TaxonomyStore,
            reports: ReportingStore, kind: str | None = None) -> list[dict]:
    """Every output (or one kind), newest first, each with `used_by`."""
    sources = {
        "universe": lambda: universes(runs_dir), "run": lambda: runs(run_store),
        "taxonomy": lambda: taxonomies(taxonomy),
    }
    items = [i for k, load in sources.items() if kind in (None, k) for i in load()]
    links = used_by(run_store, reports)
    return sorted(({**i, "used_by": links.get((i["kind"], i["id"]), [])} for i in items), key=lambda i: i["as_of"] or "", reverse=True)
