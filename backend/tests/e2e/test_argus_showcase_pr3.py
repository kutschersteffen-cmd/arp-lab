"""showcase-argus-fixes, PR 3 in the browser: steps 4 and 5, the company link in the Data Library, XBRL Add one company.

Runs are seeded straight into the stack's store (no model call), as in test_argus_steps45.py."""

import json
import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from arp.argus.flows import FlowStore
from arp.config import Settings
from arp.schemas.common import CompanyRef, JobStatus, RunManifest
from arp.storage.run_store import RunStore

URL = os.environ.get("ARP_E2E_URL")
API = os.environ.get("ARP_E2E_API_URL", "http://127.0.0.1:8000")
DSN = os.environ.get("ARP_POSTGRES_DSN", "postgresql+psycopg://arp:arp@localhost:5432/arp_test")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not URL, reason="ARP_E2E_URL not set -- start backend/scripts/e2e_stack.sh"),
]

TAG = uuid4().hex[:6]
CODES = ("unreleased_version", "check_failed", "first_audit_pending", "below_auto_accept_min")


def _field(fid, value, route, *, period="2025-12-31", reasons=()):
    return {"field_id": fid, "field_name": fid.title(), "value": value, "citations": [], "confidence": 0.9, "grounded": True,
            "conflicting_sources": False, "value_state": "found", "route": route, "route_reasons": list(reasons), "period_end": period}


def _run(store, companies, *, status=JobStatus.COMPLETED, done=None, created=None):
    run_id = f"extraction_e2e3{uuid4().hex[:8]}"
    store.save_manifest(RunManifest(
        run_id=run_id, run_type="extraction", status=status, company_count=len(companies),
        completed_count=len(companies) if done is None else done, created_at=(created or datetime.now(UTC)).isoformat(),
        params={"schema_name": "Showcase", "schema_version": "sch_s:v1"}))
    store.save_companies(run_id, [CompanyRef(company_id=k, name=v) for k, v in companies.items()])
    (store.run_dir(run_id) / "start_request.json").write_text(json.dumps(
        {"profile": "custom", "companies": [{"company_id": k, "name": v} for k, v in companies.items()]}))
    return run_id


def _result(store, run_id, cid, name, fields, *, items=()):
    issuer = f"k{cid}"
    store.append_result(run_id, {"_key": cid, "company_id": cid, "name": name, "issuer_key": issuer, "schema_id": "sch_s",
                                 "run_id": run_id, "overall_confidence": 0.9, "needs_review": bool(items), "fields": fields})
    for f in fields:
        if f["field_id"] in items:
            store.append_review_item(run_id, {"item_key": f"{issuer}:{f['field_id']}:{f['period_end']}", "company_id": cid,
                                              "issuer_key": issuer, "field_id": f["field_id"], "period_end": f["period_end"], "field": f})


def _flow(run_id, step):
    from arp.api.auth import Principal

    flows = FlowStore(DSN, Settings().runs_dir / "_flows")
    flow = flows.create(Principal(user_id="dev", name="dev", role="approver"))
    flows.update(flow.flow_id, lambda f: (setattr(f, "run_id", run_id), setattr(f, "step", step)))
    return flow.flow_id


@pytest.fixture
def store():
    return RunStore(DSN, Settings().runs_dir)


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=Settings().chromium_path)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.set_default_timeout(15_000)
        page.console_errors = []
        page.on("console", lambda m: m.type == "error" and page.console_errors.append(m.text))
        yield page
        browser.close()


def _rows(page, table):
    t = page.get_by_role("table", name=table)
    t.locator("tbody tr:not(.argus-group-head)").first.wait_for()
    return t.locator("tbody tr:not(.argus-group-head)")


# --- Step 4 ---------------------------------------------------------------------------------------------------------









# --- Step 5 ---------------------------------------------------------------------------------------------------------





@pytest.fixture
def kept(store, page):
    """Apple in a new run; Microsoft set to "Skip, keep earlier results" with 4 values from the run of 2026-11-10."""
    a, m = f"apple{TAG}", f"msft{TAG}"
    old = _run(store, {m: "Microsoft"}, created=datetime(2026, 11, 10, 9, tzinfo=UTC))
    _result(store, old, m, "Microsoft", [_field(f"f{i}", i, "review" if i == 0 else "auto_accept") for i in range(4)], items=("f0",))
    new = _run(store, {a: "Apple"})
    _result(store, new, a, "Apple", [_field("capex", 7, "auto_accept")])
    fid = _flow(new, 5)

    def with_kept(route):  # the repeat rule needs kept files and schema versions; the flow is given its outcome
        flow = route.fetch().json()
        flow["companies"] = [{"company_id": a, "name": "Apple"}, {"company_id": m, "name": "Microsoft"}]
        flow["repeat"] = {m: "skip"}
        flow["repeat_rows"] = [{"company_id": m, "kind": "same", "added": 0, "run_id": old, "date": "2026-11-10", "approved": 3, "waiting": 1}]
        route.fulfill(json=flow)

    page.route(f"**/api/argus/flows/{fid}", with_kept)
    return fid, old, m






# --- Elsewhere ------------------------------------------------------------------------------------------------------

def test_the_company_link_opens_the_central_record(page, store):  # AC-127
    api = page.request
    fid = api.post(f"{API}/api/argus/flows").json()["flow_id"]
    name, isin = f"Apple {TAG}", f"XS{int(TAG, 16) % 10**10:010d}"  # its own company: the register is shared by every test
    r = api.post(f"{API}/api/argus/flows/{fid}/companies", data={"company": {"name": name, "isin": isin}})
    assert r.ok, r.text()
    central = r.json()["companies"][0]["entity_id"]
    assert central
    cid = f"apple-list-{TAG}"  # a key that names no register record
    run_id = _run(store, {cid: name})
    (store.run_dir(run_id) / "start_request.json").write_text(json.dumps(
        {"profile": "custom", "companies": [{"company_id": cid, "name": name, "entity_id": central}]}))
    _result(store, run_id, cid, name, [_field("capex", 1, "auto_accept")])
    page.goto(f"{URL}/#/library")
    page.locator(f"select:has(option[value='{run_id}'])").select_option(run_id)
    link = page.get_by_role("link", name=name, exact=True)
    link.wait_for()
    page.wait_for_function(f"() => document.querySelector('a[href=\"#/companies/{central}\"]')")
    link.click()
    page.get_by_role("heading", name=name).first.wait_for()
    page.get_by_text(isin).first.wait_for()


# --- Review round 1 (code and UI review on #446) --------------------------------------------------------------------

def _active(page):
    return page.evaluate("() => [document.activeElement.tagName, document.activeElement.textContent.trim()]")




@pytest.fixture
def failed(store):
    """A finished run whose Birch failed with an error Retry accepts."""
    a, b = f"alder{TAG}", f"birch{TAG}"
    run_id = _run(store, {a: "Alder", b: "Birch"}, status=JobStatus.PARTIALLY_COMPLETED, done=1)
    _result(store, run_id, a, "Alder", [_field("capex", 1, "auto_accept")])
    store.append_error(run_id, {"key": b, "error": "The model call timed out"})
    return _flow(run_id, 4)








def test_the_unit_note_reads_as_a_sentence_in_the_data_library(page, store):  # code review 1 (AC-116 on screen)
    a = f"steel{TAG}"
    run_id = _run(store, {a: "Steelco"})
    f = {**_field("emissions", 12.5, "review"),
         "verifier_notes": "No grounded citation supports this value. cannot convert 'short tons' to 'tCO2e' (unknown_unit)"}
    _result(store, run_id, a, "Steelco", [f])
    page.goto(f"{URL}/#/library")
    page.locator(f"select:has(option[value='{run_id}'])").select_option(run_id)
    page.get_by_role("link", name="Steelco", exact=True).wait_for()
    page.locator("tr.clickable-row").filter(has_text="Steelco").locator("td").nth(1).click()
    page.get_by_text('The unit "short tons" could not be converted to tCO2e.', exact=False).wait_for()
    assert "cannot convert" not in page.locator(".field-detail").first.inner_text()


