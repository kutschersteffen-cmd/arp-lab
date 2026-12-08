"""Prep-only: build the demo database from empty, step by step, against the prep stack (prep_stack.sh up).

    source ../demo-data/prep/prep_env.sh && python ../demo-data/prep/build_demo_db.py [--only STEP ...]

From backend/. Model answers come from the claude CLI cache when the same call was made before, so a rebuild after a
first full run costs minutes, not hours. One line per step, `ok|FAIL <step>: <detail>`.
Steps, in order: showcase, argus, approve, capex, electrolyser, electrification, indicators, inputs, link_holdings,
nucor, war_room, triage.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

import httpx

BACKEND = Path.cwd()
REPO = BACKEND.parent
PREP = REPO / "demo-data" / "prep"
sys.path.insert(0, str(BACKEND / "scripts"))
API = "http://127.0.0.1:8000"
TOKENS = {"analyst": "t_analyst1", "approver": "t_approver1", "approver2": "t_approver2"}
ARGUS_COMPANIES = ["RWE", "EOAN", "ENGI", "BAS", "TKA", "HEI", "NEE", "DUK", "DOW"]  # Nucor stays for the live run
ELECTROLYSER_DOCS = Path(os.environ.get("ARP_PREP_ELECTROLYSER_DOCS", "/home/user/electrolyser-docs"))
STATE = PREP / "build_state.json"  # run ids of this build, read by later steps and by the README

ELECTRIFICATION = {
    "theme_name": "Electrification value chain", "theme_key": "grid_electrification",
    "scope": "Companies along the electrification value chain: upstream critical raw materials and components (copper, "
             "lithium, rare-earth magnets, grain-oriented steel, semiconductors for power electronics); midstream "
             "equipment makers (cables, transformers, switchgear, HVDC converters, batteries and storage systems, "
             "electric motors and drives, heat pumps, EV chargers, wind and solar equipment); downstream grid operators, "
             "utility-scale storage operators and installers of electrified heating and charging.",
    "guidance": "One activity per distinct product or service, no duplicates. Each activity names its value chain role "
                "(upstream, midstream, downstream). Cover grid transmission and distribution, storage, power "
                "electronics, end-use electrification and critical materials.",
    "value_chain": True,
}
# Fetchable authoritative pages (the cloud has no web search, and iea.org refuses automated fetches)
ELECTRIFICATION_SOURCES = [
    "https://energy.ec.europa.eu/topics/eus-energy-system/electrification_en",
    "https://single-market-economy.ec.europa.eu/industry/sustainability/net-zero-industry-act_en",
    "https://www.energy.gov/oe/grid-modernization-and-smart-grid",
    "https://single-market-economy.ec.europa.eu/sectors/raw-materials/areas-specific-interest/critical-raw-materials/critical-raw-materials-act_en",
    "https://ec.europa.eu/commission/presscorner/detail/en/ip_23_6044",
]
# The analyst's review of the first draft: entries that repeat another one under a combined or second name
ELECTRIFICATION_DROP = {
    "Industrial heat pumps and electric boilers",
    "Electric furnaces and boilers, demand flexibility and storage, and motor systems",
    "EV charging points and bi-directional charging equipment", "Phasor Measurement Unit (PMU) grid sensors",
    "Grid-connected batteries for energy storage", "Batteries for grid storage",
    "Critical raw materials extraction, processing and recycling", "Heat pumps",
}


def client(role: str = "approver") -> httpx.Client:
    return httpx.Client(base_url=API, timeout=600, headers={"Authorization": f"Bearer {TOKENS[role]}"})


def call(c: httpx.Client, method: str, path: str, **kw):
    r = c.request(method, path, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:500]}")
    return r.json() if r.content else {}


def state() -> dict:
    return json.loads(STATE.read_text()) if STATE.is_file() else {}


def save(**kw) -> None:
    STATE.write_text(json.dumps(state() | kw, indent=2))


def psql(sql: str) -> str:
    dsn = os.environ["ARP_POSTGRES_DSN"].replace("postgresql+psycopg://", "postgresql://")
    return subprocess.run(["psql", dsn, "-Atc", sql], capture_output=True, text=True, check=True).stdout.strip()


def wait_run(run_id: str, every: int = 30) -> str:
    while (status := psql(f"select status from runs where run_id = '{run_id}'")) in ("running", "queued", "pending", ""):
        time.sleep(every)
    return status


def arp(*args: str) -> subprocess.CompletedProcess:
    """An `arp` CLI command with the prep patches loaded (model calls through the claude CLI)."""
    code = f"import prep_patches, runpy, sys; sys.argv = ['arp', *{list(args)!r}]; runpy.run_module('arp', run_name='__main__')"
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)


# ---- steps -------------------------------------------------------------------------------------------------------

def showcase() -> str:
    out = []
    for step in ("companies", "universe", "documents", "portfolios"):
        done = subprocess.run([sys.executable, "scripts/load_showcase_pack.py", "--only", step], capture_output=True,
                              text=True, env=os.environ | {"ARP_SHOWCASE_TOKEN": TOKENS["approver"]})
        out.append(done.stdout.splitlines()[0] if done.stdout else f"FAIL {step}: {done.stderr[-300:]}")
    return "; ".join(out)


def argus() -> str:
    import load_showcase_pack as L

    from arp.config import get_settings

    with client() as c:
        ctx = L.Ctx(get_settings(), REPO / "demo" / "showcase", c, API, True)
        status, detail = L._argus(ctx, "transition_plan_indicators", ARGUS_COMPANIES)
        flow_id = detail.split("flow ")[-1].rstrip(")")
        flow = call(c, "GET", f"/api/argus/flows/{flow_id}")
    run_id = flow.get("run_id") or psql("select run_id from runs where run_id like 'extraction_%' order by created_at desc limit 1")
    save(argus_flow=flow_id, argus_run=run_id)
    final = wait_run(run_id)
    counts = psql(f"select completed_count || ' done, ' || failed_count || ' failed' from runs where run_id = '{run_id}'")
    return f"{run_id} {final}: {counts}"


def _decide(c: httpx.Client, run_id: str, key: str) -> dict:
    path = f"/api/review/runs/{run_id}/items/{quote(key, safe='')}"
    etag = call(c, "GET", path + "/context")["etag"]
    return call(c, "POST", path + "/decision", json={"decision": "approve", "reason_code": "confirmed", "context_etag": etag})


def approve(run_id: str | None = None) -> str:
    """Approves, with the four-eyes second step where asked, every value the pipeline raised no review reason for.
    Values with a reason (verifier disagrees, check failed, not grounded, low confidence) stay open in Needs you."""
    run_id = run_id or state()["argus_run"]
    keys = psql(f"select item_key from review_items where run_id = '{run_id}' and state = 'pending' "
                "and jsonb_array_length(coalesce(payload->'field'->'review_reasons', '[]'::jsonb)) = 0").splitlines()
    second = 0
    with client("approver") as a, client("approver2") as b:
        for key in keys:
            if _decide(a, run_id, key).get("state") == "first_done":
                _decide(b, run_id, key)
                second += 1
    left = psql(f"select count(*) from review_items where run_id = '{run_id}' and state = 'pending'")
    return f"{len(keys)} approved ({second} with a second approver), {left} left for review"


def capex() -> str:
    """Green CapEx: template `sch_transition_capex` on all 10 reports (Nucor too), approved like `approve`, exported
    as CSV (the run's own export, reviewed values) and XLSX (that CSV plus a company-by-field sheet)."""
    import load_showcase_pack as L
    from openpyxl import Workbook

    from arp.config import get_settings

    with client() as c:
        if not (flow_id := state().get("capex_flow")):  # a second call resumes this build's run
            ctx = L.Ctx(get_settings(), REPO / "demo" / "showcase", c, API, True)
            _, detail = L._argus(ctx, "sch_transition_capex", ARGUS_COMPANIES + ["NUE"])
            flow_id = detail.split("flow ")[-1].rstrip(")")
            time.sleep(10)
        run_id = call(c, "GET", f"/api/argus/flows/{flow_id}").get("run_id") or psql(
            "select run_id from runs where run_id like 'extraction_%' order by created_at desc limit 1")
        save(capex_flow=flow_id, capex_run=run_id)
        final = wait_run(run_id)
        companies = call(c, "GET", f"/api/extraction/runs/{run_id}/companies")["companies"]
        for failed in [x["company_id"] for x in companies if x["status"] == "failed"]:  # once, as an analyst would
            call(c, "POST", f"/api/argus/flows/{flow_id}/companies/{failed}/retry")
            time.sleep(5)
            final = wait_run(run_id)
        approved = approve(run_id)
        text = c.get(f"/api/runs/{run_id}/export.csv").raise_for_status().text
    out = REPO / "demo-data" / "argus"
    (out / "green_capex_2025.csv").write_text(text, encoding="utf-8")
    rows = list(csv.DictReader(text.splitlines()))
    # the export carries a value only once reviewed; the workbook adds what the model extracted for open ones
    extracted = {}
    for line in psql(f"select result from run_results where run_id = '{run_id}'").splitlines():
        rec = json.loads(line)
        for f in rec.get("fields", []):
            extracted[(rec["company_id"], f["field_name"], f.get("period_end"))] = f.get("value")
    for r in rows:
        r["extracted_value"] = extracted.get((r["company_id"], r["field_name"], r["period_end"] or None))
    wb = Workbook()
    ws = wb.active
    ws.title = "Values"
    ws.append(list(rows[0]))
    for r in rows:
        ws.append([str(v) if isinstance(v, (dict, list)) else v for v in r.values()])
    fields = list(dict.fromkeys(r["field_name"] for r in rows))
    grid = wb.create_sheet("By company")
    grid.append(["company_id", "name", *fields])
    grid.append(["", "Latest period; approved value, or the extracted value marked (open) while it waits for review"])
    for cid in dict.fromkeys(r["company_id"] for r in rows):
        cells = []
        for fname in fields:
            mine = sorted((r for r in rows if r["company_id"] == cid and r["field_name"] == fname),
                          key=lambda r: r["period_end"] or "", reverse=True)
            r = mine[0] if mine else None
            if r is None or r["value_state"] == "not_found":
                cells.append("—")
            elif r["review_status"] == "approve":
                cells.append(r["value"])
            else:
                cells.append(f"{r['extracted_value']} (open)")
        grid.append([cid, next(r["name"] for r in rows if r["company_id"] == cid), *cells])
    wb.save(out / "green_capex_2025.xlsx")
    return f"{run_id} {final}; {approved}; {len(rows)} rows -> demo-data/argus/green_capex_2025.csv|.xlsx"


def electrolyser() -> str:
    from arp.config import get_settings
    from arp.schemas.taxonomy import Taxonomy
    from arp.storage.taxonomy_store import TaxonomyStore

    set_dir = BACKEND / "tests" / "golden" / "exposure" / "electrolyser_makers"
    store = TaxonomyStore(dsn=get_settings().postgres_dsn)
    if store.get("tax_electrolyser_makers") is None:
        store._write_new_version(Taxonomy.model_validate_json((set_dir / "taxonomies" / "tax_electrolyser_makers" / "v1.json").read_text()))
    with client() as c:
        if store.get("tax_electrolyser_makers", 1).status != "ratified":
            call(c, "POST", "/api/taxonomies/tax_electrolyser_makers/ratify", json={"version": 1})
        call(c, "POST", "/api/extraction/schemas/sch_tax_electrolyser_makers_v1/versions/1/release")
    cases = [x for x in json.loads((set_dir / "cases.json").read_text())["cases"]
             if x["split"] == "holdout" and (ELECTROLYSER_DOCS / x["case_id"]).is_dir()]
    docs = Path(get_settings().documents_dir)
    universe = PREP / "electrolyser_holdout_universe.csv"
    with universe.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["company_id", "name", "isin"])
        for x in cases:
            subprocess.run(["cp", "-rn", str(ELECTROLYSER_DOCS / x["case_id"]), str(docs)], check=True)
            w.writerow([x["case_id"], x["company"], x.get("isin") or ""])
    run = arp("theme", "run", "--taxonomy", "tax_electrolyser_makers", "--universe", str(universe))
    run_id = next((ln.split("Run complete: ")[1].split()[0] for ln in run.stdout.splitlines() if "Run complete:" in ln), None)
    if run_id is None:
        raise RuntimeError(f"theme run: {(run.stdout + run.stderr)[-800:]}")
    score = arp("golden-set", "theme", "--set", "electrolyser_makers", "--documents-dir", str(docs), "--split", "holdout",
                "--out", str(PREP / "electrolyser_holdout_scorecard.json"))
    if score.returncode:
        raise RuntimeError(f"golden-set theme: {(score.stdout + score.stderr)[-800:]}")
    save(electrolyser_run=run_id)
    return f"run {run_id} on {len(cases)} companies; {score.stdout.strip().splitlines()[-1] if score.stdout.strip() else ''}"


def _authority_run(c: httpx.Client) -> str:
    run_id = call(c, "POST", "/api/authority-taxonomy/runs", json=ELECTRIFICATION)["id"]
    while call(c, "GET", f"/api/authority-taxonomy/runs/{run_id}")["stage"] == "discovering":
        time.sleep(3)
    call(c, "POST", f"/api/authority-taxonomy/runs/{run_id}/sources", json={"urls": ELECTRIFICATION_SOURCES})
    while (stage := call(c, "GET", f"/api/authority-taxonomy/runs/{run_id}")["stage"]) == "extracting":
        time.sleep(5)
    if stage != "awaiting_review":
        raise RuntimeError(f"authority run {run_id} ended at {stage}")
    return run_id


def electrification() -> str:
    with client() as c:
        accepted = _authority_run(c)
        draft = call(c, "GET", f"/api/authority-taxonomy/runs/{accepted}/draft")
        draft["activities"] = [a for a in draft["activities"] if a["name"] not in ELECTRIFICATION_DROP]
        call(c, "PUT", f"/api/authority-taxonomy/runs/{accepted}/draft", json=draft)
        taxonomy_id = call(c, "POST", f"/api/authority-taxonomy/runs/{accepted}/accept")["taxonomy_id"]
        call(c, "POST", f"/api/taxonomies/{taxonomy_id}/ratify", json={"version": 1})
        call(c, "POST", f"/api/extraction/schemas/sch_{taxonomy_id}_v1/versions/1/release")
        in_review = _authority_run(c)  # the same sources again, left in review for the live scene
    save(electrification_taxonomy=taxonomy_id, electrification_accepted_run=accepted, electrification_review_run=in_review)
    return f"{taxonomy_id} ratified with {len(draft['activities'])} activities; run {in_review} left in review"


INDICATORS = [
    ({"id": "tp_custom_coal_exit_date", "category": "target", "classification": "talk", "data_type": "boolean",
      "question": "Does the company disclose a date by which it will stop generating electricity from coal?",
      "guideline": "Count only a dated commitment to close or convert all coal-fired generation capacity the company "
                   "owns or operates (for example: exit coal by 2030). A target to reduce coal share without an end "
                   "date does not count. Answer no for a company with no coal-fired generation and say so in the basis."},
     True),
    ({"id": "tp_custom_pay_link", "category": "governance", "classification": "walk", "data_type": "boolean",
      "question": "Is part of the executive board's variable remuneration tied to a quantified GHG emission reduction target?",
      "guideline": "Count only a link the remuneration report states with a metric and a weight (for example: 15% of "
                   "the long-term incentive depends on Scope 1 and 2 reduction against the 2030 target). General "
                   "references to ESG or sustainability goals without a GHG metric do not count."},
     False),  # left proposed: the approver ratifies it live
]


def indicators() -> str:
    p = "/api/transition-projects/climate_transition/indicators"
    with client("analyst") as a, client("approver") as b:
        have = {i["id"] for i in call(a, "GET", p)}
        for body, ratify in INDICATORS:
            if body["id"] not in have:
                call(a, "POST", p, json=body)
            if ratify:
                call(b, "POST", f"{p}/{body['id']}/ratify")
    return "1 custom indicator ratified, 1 proposed"


def inputs() -> str:
    """Nucor has no prepared Argus run, so Plan Analysis lists it from its inputs; the 9 come from approved values."""
    body = {"company": "Nucor Corp", "sector": "Steel", "region": "United States"}
    with client("analyst") as a:
        call(a, "PUT", "/api/transition-projects/climate_transition/companies/isin_US6703461052/inputs", json=body)
    return "Nucor seeded (Steel, United States)"


def link_holdings() -> str:
    """`arp showcase load` stores holdings by ISIN only; StewardIQ's portfolio views read `holdings.company_id`.
    Links every holding whose ISIN a registry company carries (DAX and EURO STOXX 50 hold RWE, BASF, E.ON, ...)."""
    n = psql("with u as (update holdings h set company_id = ci.company_id from company_identifiers ci "
             "where h.company_id is null and ci.scheme = 'ISIN' and ci.valid_to is null "
             "and ci.value = coalesce(h.isin, h.security_id) returning 1) select count(*) from u")
    total, linked = psql("select count(*) || ' ' || count(company_id) from holdings").split()
    return f"{n} linked now, {linked} of {total} holdings have a company"


def nucor() -> str:
    """Parses Nucor's report once, so the live run in the bank finds its text in document_store and skips docling."""
    import prep_patches  # noqa: F401

    from arp.cli._shared import _registry
    from arp.schemas.common import CompanyRef

    docs = asyncio.run(_registry().fetch_all(CompanyRef(company_id="NUE", name="Nucor Corp")))
    return f"{len(docs)} document(s) parsed: {', '.join(d.title for d in docs)[:200]}"


# War-Room: commitment target dates (invented; commitment suffix -> date, c1 open, c2 fulfilled in
# seed_war_room_demo.py). The votes are the real N-PX records of iShares MSCI World (data/voting/npx_urth/).
WAR_ROOM_TARGETS = {"rwe": {"_c1": "2026-12-31", "_c2": "2026-06-30"},
                    "basf": {"_c1": "2027-03-31", "_c2": "2026-09-30"}}
# objective -> the issuer's latest remuneration report vote, which the engagement checks for alignment
WAR_ROOM_LINKS = {"wrdemo_rwe_e1_o2": "DE0007037129", "wrdemo_basf_e1_o1": "DE000BASF111"}


def war_room() -> str:
    """The Issuer War-Room issuers RWE and BASF (seed_war_room_demo.py, PR #160), plus what that seed leaves out:
    the vote ledger (N-PX), a vote linked to one objective each, and target dates on the commitments."""
    done = subprocess.run([sys.executable, "scripts/seed_war_room_demo.py", "--dsn", os.environ["ARP_POSTGRES_DSN"]],
                          capture_output=True, text=True, check=True).stdout.strip()
    if psql("select count(*) from vote_decisions") == "0":
        arp("stewardship", "load-npx", str(REPO / "data" / "voting" / "npx_urth"))
    sql = []
    for objective, isin in WAR_ROOM_LINKS.items():
        sql.append(f"insert into stw_objective_vote_links (objective_id, vote_item_id, link_type, link_note) "
                   f"select '{objective}', vi.item_id, 'alignment_check', 'Pay should follow the engagement objective' "
                   f"from vote_items vi join vote_meetings vm using (meeting_id) where vm.isin = '{isin}' "
                   f"and vi.description ilike 'approve remuneration report' order by vm.meeting_date desc limit 1 "
                   "on conflict do nothing;")
    for slug, targets in WAR_ROOM_TARGETS.items():
        for suffix, target in targets.items():
            sql.append(f"update stw_commitments set target_date = '{target}' where commitment_id = 'wrdemo_{slug}_e1{suffix}';")
    psql("\n".join(sql))
    n = psql("select count(*) from vote_decisions vd join vote_items vi using (item_id) join vote_meetings vm "
             "using (meeting_id) where vm.isin in ('DE0007037129', 'DE000BASF111')")
    t = psql("select count(*) from stw_commitments where source = 'war_room_demo' and target_date is not null")
    return f"{done}; {n} RWE/BASF votes, {t} commitments with a target date"


# Triage Inbox (PR #167): one row per category on the War-Room engagements, proposed by analyst1 so approver1 can
# ratify live (four-eyes), plus one VOICE item already ratified for the Ratified tab. Invented demo content.
TRIAGE_SQL = """
insert into stw_evidence_assessments (assessment_id, objective_id, engagement_id, assessment_date, assessed_by,
  investor_described_outputs, verifiable_outcomes, external_confounders, supporting_artifact_ref, influence_level,
  influence_rationale, validation_status, validator_name, validation_date) values
 ('wrdemo_rwe_e1_v3', 'wrdemo_rwe_e1_o1', 'wrdemo_rwe_e1', '2026-11-20', 'analyst1',
  'RWE named 2030 as its German coal exit date after our coalition letter and the CFO call',
  'Exit date in the 2025 annual report and the capital markets day deck', 'Federal coal exit law sets 2038 at the latest',
  'annual report 2025; meeting notes 2026-03', 3, 'Date moved after our ask; other investors asked too',
  'Pending Review', null, null),
 ('wrdemo_basf_e1_v4', 'wrdemo_basf_e1_o2', 'wrdemo_basf_e1', '2026-10-02', 'analyst1',
  'BASF published results of the electrified steam cracker pilot we asked for',
  'Pilot results in the 2025 report', 'EU funding required reporting anyway', 'annual report 2025', 4,
  'Company cited investor requests in the release', 'Approved', 'approver2', '2026-10-09')
on conflict do nothing;
insert into stw_activities (activity_id, source, engagement_id, occurred_at, activity_date, summary, logged_by, channel,
  e6_interaction_type, workflow_status) values
 ('wrdemo_rwe_e1_a2', 'war_room_demo', 'wrdemo_rwe_e1', '2026-11-25', '2026-11-25',
  'Draft letter to the RWE supervisory board: vote against the remuneration report unless pay is tied to the coal exit',
  'analyst1', 'Formal Letter', 'advocacy_pressure', 'draft'),
 ('wrdemo_basf_e1_a2', 'war_room_demo', 'wrdemo_basf_e1', '2026-11-27', '2026-11-27',
  'PM note: BASF IR says the scope 3 category 1 target slips to the 2026 report', 'analyst1', 'PM Voice Capture',
  'informational', 'draft')
on conflict do nothing;
insert into stw_commitments (commitment_id, source, engagement_id, text, status, made_at, target_date, recorded_by) values
 ('wrdemo_basf_e1_c3', 'war_room_demo', 'wrdemo_basf_e1', 'Disclose scope 3 category 1 baseline by Q3 2026', 'missed',
  '2026-02-10', '2026-09-30', 'analyst1')
on conflict do nothing;
"""


def triage() -> str:
    psql(TRIAGE_SQL)
    with client("approver") as c:
        q = call(c, "GET", "/api/stewardship/triage", params={"status": "all"}) if c.get(
            "/api/stewardship/triage").status_code == 200 else None
    if q is None:  # the API predates PR #167
        return "4 pending and 1 ratified triage rows written (no triage API to check against)"
    return f"{q['pending_count']} pending, {q['ratified_count']} ratified in the Triage Inbox"


DEDUPE_SQL = """
create temp table dup as
  select d.doc_id as old, k.doc_id as keep, d.local_path from documents d
  join lateral (select doc_id from documents k where k.company_id = d.company_id and k.content_key = d.content_key
                order by (select count(*) from value_citations v where v.doc_id = k.doc_id) desc, k.doc_id limit 1) k on true
  where d.doc_id <> k.doc_id;
update value_citations v set doc_id = dup.keep from dup where v.doc_id = dup.old;
update run_results r set result = replace(r.result::text, dup.old, dup.keep)::jsonb from dup where r.result::text like '%' || dup.old || '%';
delete from documents d using dup where d.doc_id = dup.old;
select coalesce(string_agg(local_path, E'\\n'), '') from dup;
"""


def dedupe_documents() -> str:
    """The theme runs register a report the Argus run already holds under a second folder (rwe/, heidelberg_materials/),
    so the company page says "Documents 2". Keeps the document with the most citations per company and file, repoints
    the citations and run results to it, and removes the copy; also drops the generic exchange page (stock.html) the
    electrolyser run saved for two Chinese issuers, which no value cites."""
    paths = [p for p in psql(DEDUPE_SQL).splitlines() if p.startswith("/")]
    stock = psql("delete from documents d where local_path like '%/stock.html' and not exists "
                 "(select 1 from value_citations v where v.doc_id = d.doc_id) returning local_path").splitlines()
    stock = [p for p in stock if p.startswith("/")]
    for p in paths + stock:
        Path(p).unlink(missing_ok=True)
    dups = psql("select count(*) from (select 1 from documents group by company_id, content_key having count(*) > 1) x")
    return f"{len(paths)} duplicate and {len(stock)} stock.html documents removed, {dups} duplicates left"


def drop_fund_positions() -> str:
    """MSCI EM's holdings file lists two other index funds (Xtrackers MSCI China A and MSCI Brazil) as positions. The
    demo shows no fund of the bank's own group, so they go: their holdings rows, securities and legacy company rows."""
    out = psql("with s as (select security_id, company_id from securities where name ilike '%xtrackers%'), "
               "h as (delete from holdings where security_id in (select security_id from s) returning 1), "
               "d as (delete from securities where security_id in (select security_id from s) returning company_id) "
               "select (select count(*) from h) || ' ' || (select count(*) from d)")
    held, secs = out.split()
    legacy = psql("with d as (delete from legacy_companies where name ilike '%xtrackers%' returning 1) select count(*) from d")
    return f"{held} holdings rows, {secs} securities and {legacy} legacy company rows of Xtrackers funds removed"


def risk_facts() -> str:
    """US risk factors (20 SEC 10-Ks, demo-data/us-risk-factors) as company facts. Run it once on a database without
    them: a second import of changed views leaves the earlier risks in place."""
    out = arp("risk-view", "import", "--dir", str(PREP.parent / "us-risk-factors"))
    if out.returncode:
        raise RuntimeError(f"risk-view import: {(out.stdout + out.stderr)[-800:]}")
    return out.stdout.strip().splitlines()[-1]


RADAR_SCANS = ["2026-11-15T23:59:00+00:00", "2026-11-22T23:59:00+00:00", "2026-11-29T23:59:00+00:00"]  # Sundays of KW46, KW47, KW48


def _prefetch_signals() -> None:
    """Fetch the three radar sources for the scan clock set in `radar_as_of` into the signal store, here and not in the
    run: GDELT answers a busy address with 429 or a reset, so each source is asked again until it answers every query."""
    import prep_patches  # noqa: F401 -- the scan clock, GDELT pacing and retry delays

    from arp.config import get_settings
    from arp.emerging_themes import pipeline
    from arp.emerging_themes.scheduler import default_sources
    from arp.runtime.schedulers import get_signal_store

    settings, store = get_settings(), get_signal_store()
    since = pipeline.datetime.now(pipeline.UTC) - pipeline.timedelta(days=settings.emerging_themes_lookback_days)  # the patched clock

    sources = []
    for source in default_sources(settings):  # GDELT one query at a time: a reset connection costs one query, not four
        if source.name == "gdelt":
            terms = source._query_terms
            sources += [type(source)(query_terms=[t], max_records=settings.emerging_themes_gdelt_max_records) for t in terms]
        else:
            sources.append(source)

    async def fetch_all() -> None:
        for source in sources:
            gdelt = source.name == "gdelt"
            for _ in range(40 if gdelt else 3):
                items = await source.fetch(since)
                new = store.add_items(items)
                print(f"  {source.name} {getattr(source, '_query_terms', '')}: {len(items)} items, {new} new, {source.failed_requests} failed queries", flush=True)
                if not source.failed_requests:
                    break
                await asyncio.sleep(90 if gdelt else 10)
            else:
                if gdelt:
                    raise RuntimeError(f"gdelt query {source._query_terms} still fails after 40 attempts")
                print(f"  {source.name}: some queries still fail, the scan goes on without them", flush=True)

    asyncio.run(fetch_all())


def radar() -> str:
    """Three real Theme Radar scans over the showcase companies, one per ISO week (KW46 to KW48 of 2026), oldest first,
    so the radar has three periods and shows flags and growth. Each scan reads what GDELT, SEC EDGAR and the regulator
    feeds really published up to the end of its week: prep_patches.py sets the scan's clock from the file `radar_as_of`.
    Needs internet and the `emerging_themes` and `embeddings` extras; a scan that returns nothing fails the step."""
    from arp.universe import load_company_universe

    companies = [c.model_dump(mode="json") for c in load_company_universe(REPO / "demo" / "showcase" / "companies.csv")]
    marker = Path(os.environ["ARP_DEMO_STATE"]) / "radar_as_of"
    run_ids = []
    try:
        with client() as c:
            for as_of in RADAR_SCANS:
                marker.write_text(as_of)
                _prefetch_signals()
                run_id = call(c, "POST", "/api/emerging-themes/runs", json={"companies": companies, "fetch": False})["run_id"]
                if (status := wait_run(run_id)) not in ("completed", "partially_completed"):
                    raise RuntimeError(f"scan {run_id} (as of {as_of}) ended {status}: check the run's fetch failures")
                run_ids.append(run_id)
                print(f"  scan as of {as_of[:10]}: run {run_id}", flush=True)
            themes = call(c, "GET", "/api/emerging-themes/radar")["themes"]
    finally:
        marker.unlink(missing_ok=True)
    if not themes:
        raise RuntimeError(f"scans {run_ids} left no themes on the radar: check the runs' fetch failures")
    save(radar_runs=run_ids)
    return f"runs {', '.join(run_ids)}, {len(themes)} themes on the radar"


STEPS = {"showcase": showcase, "argus": argus, "approve": approve, "capex": capex, "electrolyser": electrolyser,
         "electrification": electrification, "indicators": indicators, "inputs": inputs, "link_holdings": link_holdings, "nucor": nucor,
         "war_room": war_room, "triage": triage, "dedupe_documents": dedupe_documents,
         "drop_fund_positions": drop_fund_positions,
         "risk_facts": risk_facts, "radar": radar}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--only", nargs="+", choices=list(STEPS))
    args = p.parse_args()
    failed = False
    for name in args.only or list(STEPS):
        t = time.time()
        try:
            print(f"ok {name}: {STEPS[name]()} ({time.time() - t:.0f} s)", flush=True)
        except Exception as e:  # noqa: BLE001 -- the next step still runs
            failed = True
            print(f"FAIL {name}: {e}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
