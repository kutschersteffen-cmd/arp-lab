# StewardIQ slice 3: split the stewardship router, fold `arp/engagement` into `arp/domains/stewardiq/agents`

Date: 2026-11-28
Slug: stewardiq-router-split-design
Parent: [`2026-11-28-stewardiq-slicing-design.md`](2026-11-28-stewardiq-slicing-design.md) (slice 3 of 13)
Risk: this spec PR is `risk:low` (one docs file). The slice 3 PR it describes is `risk:normal` (a move, no behaviour change).

Status: draft, waiting for the owner's approval.

## Summary

Slice 3 is a pure move. `backend/arp/api/routers/stewardship.py` (405 lines, six areas) becomes four area routers
plus a small file that composes them, and the six modules of `backend/arp/engagement/` move to
`backend/arp/domains/stewardiq/agents/`, with every importer updated and no compatibility shim left behind. Every
route, response, CLI command and OpenAPI byte stays the same. Later slices (5a to 10b) add their routes to an area
router or a new one instead of growing one file, and the engagement agents live inside the StewardIQ domain.

Source: PR #63 (`d179f8d`) split the router into ten files with a `_stewardship_common.py` and moved the agents to
`arp/stewardship/agents/`. This spec keeps the idea but not that layout: four files that match the areas on `main`
today, and the agents under `arp/domains/stewardiq/`, as the parent spec's slice table says.

Order: the slice 3 builder branches from `main` after slice 2 has merged, so `approve_draft` moves with slice 2's
check. If slice 2 has not merged, slice 3 waits.

## Why

- Every later StewardIQ slice adds routes under `/api/stewardship`. In one file that means merge conflicts between
  parallel slices and a file past 2,000 lines, as in #63.
- `arp/engagement` is a legacy package mapped to the `stewardiq` domain only through `LEGACY_DOMAINS`. Inside
  `arp/domains/stewardiq/` the layer rules apply to it directly, and its one cross-domain import goes through
  `arp.domains.argus.public` instead of a baseline entry.

## Goals

- G1: The stewardship routes live in four area routers composed by `stewardship.py`; the OpenAPI document and
  every route's behaviour are unchanged (AC-1 to AC-5, AC-16 to AC-20, AC-22).
- G2: `arp/engagement` is gone; its six modules are under `arp/domains/stewardiq/agents/` with the same names and
  contents except for import lines, and nothing imports the old path (AC-6 to AC-11).
- G3: The architecture baselines shrink and nothing else changes (AC-12 to AC-15, AC-21, AC-23, AC-24).

Anti-goals: renaming routes, functions, request models or modules beyond D1/D2; changing `main.py`; a
`_stewardship_common.py`; moving `arp/stewardship/*` (that package stays a legacy `stewardiq` package for now);
exporting the agents through `arp/domains/stewardiq/public.py`; any frontend change.

## Decisions

**D1. Router split.** `backend/arp/api/routers/` gets four area routers, each with
`router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])` and the section of today's `stewardship.py`
moved verbatim (functions, request models, private helpers, section comments), with only the imports each needs:

| New file | Section of today's `stewardship.py` | Routes |
|---|---|---|
| `stewardship_policies.py` | "Versioned house configs" and "House universe" (`_store`, `SavePolicyRequest`, `ActivateRequest`, `UniverseRequest`) | `GET /policies/{policy_id}`, `GET /policies/{policy_id}/versions/{version}`, `POST /policies/{policy_id}/versions`, `POST /policies/{policy_id}/activate`, `GET /universe`, `PUT /universe` |
| `stewardship_monitoring.py` | "Monitoring triggers" (`TriggerTransitionRequest`, `OpenFromTriggerRequest`) | `GET /studio/monitoring/triggers`, `GET /triggers`, `POST /triggers/{trigger_id}/transition`, `POST /monitoring/open-engagement` |
| `stewardship_reporting.py` | "Stewardship report" (`_deck_response`) | `GET /report`, `GET /report.pptx` |
| `stewardship_outreach.py` | "Outreach drafts" and "Closing engagements & E7 case studies" (`_drafts`, `_blocklist`, `StyleCheckRequest`, `CreateDraftRequest`, `UpdateDraftRequest`, `ApproveDraftRequest`, `SentRequest`, `CloseRequest`) | `POST /style/check`, `GET /drafts`, `POST /drafts`, `PUT /drafts/{draft_id}`, `POST /drafts/{draft_id}/approve`, `POST /drafts/{draft_id}/sent`, `POST /close`, `GET /case-study/{company_id}/{issue_id}` |

`stewardship.py` keeps only a module docstring, `router = APIRouter()` (no prefix, no tags) and
`router.include_router(...)` for the four area routers in the order policies, monitoring, reporting, outreach.
It uses four explicit `router.include_router(<module>.router)` calls, no loop, so its only module-level names are
`annotations`, `APIRouter`, `router` and the four imported modules (AC-3). That order is today's route order, so
the live `/openapi.json` keeps its path order (AC-22) and the exported, key-sorted `openapi.json` stays
byte-identical (AC-1). Whatever slice 2 added to the outreach section (imports such as
`arp.domains.stewardiq.public`, helpers, the `responses=` argument of `approve_draft`) moves with it. `main.py` keeps `app.include_router(stewardship.router, dependencies=[Depends(authorize)])` unchanged.
Outreach and case studies share one file because both use `_blocklist`.

**D2. Engagement move.** `git mv` each of `backend/arp/engagement/{orchestrator,triggers,drafting_agent,
research_agent,reporting_agent,tracking_agent}.py` to `backend/arp/domains/stewardiq/agents/` under the same file
name; `backend/arp/engagement/__init__.py` (empty) is deleted and an empty
`backend/arp/domains/stewardiq/agents/__init__.py` is added. No module remains at the old path, and nothing
re-exports the old names.

**D3. Imports inside the moved modules.** Only import lines change:

- `drafting_agent.py`, `research_agent.py`: `from arp.llm.base import ...` becomes
  `from arp.platform.llm.base import ...` (the canonical module), and their two lines
  `arp.engagement.drafting_agent`, `arp.engagement.research_agent` leave `.github/arch_shims/arp.llm.base.txt`.
- `research_agent.py`: `format_evidence` comes from `arp.domains.argus.public`, which adds
  `from arp.extraction.extractor_agent import format_evidence` and `"format_evidence"` to `__all__`. The baseline
  line `arp.engagement.research_agent -> arp.extraction.extractor_agent` leaves `.github/arch_domain_baseline.json`.
- `triggers.py`: `from arp.engagement.orchestrator import is_stalled` becomes
  `from arp.domains.stewardiq.agents.orchestrator import is_stalled`.

**D4. Other importers.** Each `arp.engagement.<m>` becomes `arp.domains.stewardiq.agents.<m>` in
`backend/arp/api/routers/engagement.py`, `backend/arp/cli/engagement.py` (including its two function-level imports)
and the docstring of `backend/arp/schemas/engagement.py`. `.github/scripts/arch_guard.py` drops
`"engagement": "stewardiq"` from `LEGACY_DOMAINS` and the word "engagement" from the comment above it.
`docs/adr/0002-legacy-packages-mapped-to-domains.md` drops its `stewardiq → argus` row. `ruff check --fix` may
re-sort the import blocks it touches.

**D5. Tests.** Only import lines and module references change, no assertion and no test body:

| Test file | Change |
|---|---|
| `test_engagement_orchestrator.py`, `test_engagement_research_agent.py`, `test_engagement_tracking_agent.py`, `test_engagement_triggers.py`, `test_postgres_engagement_store.py`, `test_showcase_engagement_side.py` | `arp.engagement.<m>` → `arp.domains.stewardiq.agents.<m>` |
| `test_background_tasks.py`, `test_stewardship_client_report.py` | `arp.api.routers.stewardship` → `arp.api.routers.stewardship_reporting` |
| `test_stewardship_monitoring.py`, `test_stewardship_vote_ledger_feed.py` | → `arp.api.routers.stewardship_monitoring` |
| `test_stewardship_tracking.py` | → `arp.api.routers.stewardship_outreach` |
| `test_review_identity.py` | `SentRequest`, `mark_draft_sent`, `_drafts`, `_blocklist` from `arp.api.routers.stewardship_outreach`; `stewardship_router.router` stays |

Any other test on the merge base that
`git grep -nE 'routers\.stewardship\b|routers import stewardship\b' -- backend/tests` finds (for example one slice 2
added) gets the same kind of import-only change if it uses a name that moved. The slice 3 PR description lists each
changed test file. A test that only uses `stewardship.router` (for example
`test_actor_from_principal.py`) is not touched.

## Files the slice 3 PR touches

The files named in D1 to D5, and nothing else. `frontend/src/api/openapi.json` and `schema.gen.ts` do not change.

## Acceptance

"Main" is the merge base of the slice 3 PR with `main`. "Stack" is the app after
`bash backend/scripts/e2e_stack.sh up` (`ARP_AUTH_MODE` unset, so loopback requests are signed in as `dev`, role
`approver`), driven over HTTP from the same machine with no `Origin` and no `Authorization` header. Shell rows run
from the repo root.

AC-4's command and expected output (each area router's prefix, tags and paths, in order):

```bash
cd backend && for m in policies monitoring reporting outreach; do python3 -c "
from fastapi import FastAPI
from arp.api.routers import stewardship_$m as m
a = FastAPI(); a.include_router(m.router)
print('$m', m.router.prefix, m.router.tags, [(p, sorted(v)) for p, v in a.openapi()['paths'].items()])"; done
```

```text
policies /api/stewardship ['stewardship'] [('/api/stewardship/policies/{policy_id}', ['get']), ('/api/stewardship/policies/{policy_id}/versions/{version}', ['get']), ('/api/stewardship/policies/{policy_id}/versions', ['post']), ('/api/stewardship/policies/{policy_id}/activate', ['post']), ('/api/stewardship/universe', ['get', 'put'])]
monitoring /api/stewardship ['stewardship'] [('/api/stewardship/studio/monitoring/triggers', ['get']), ('/api/stewardship/triggers', ['get']), ('/api/stewardship/triggers/{trigger_id}/transition', ['post']), ('/api/stewardship/monitoring/open-engagement', ['post'])]
reporting /api/stewardship ['stewardship'] [('/api/stewardship/report', ['get']), ('/api/stewardship/report.pptx', ['get'])]
outreach /api/stewardship ['stewardship'] [('/api/stewardship/style/check', ['post']), ('/api/stewardship/drafts', ['get', 'post']), ('/api/stewardship/drafts/{draft_id}', ['put']), ('/api/stewardship/drafts/{draft_id}/approve', ['post']), ('/api/stewardship/drafts/{draft_id}/sent', ['post']), ('/api/stewardship/close', ['post']), ('/api/stewardship/case-study/{company_id}/{issue_id}', ['get'])]
```

AC-9's command (bash):

```bash
base=$(git merge-base origin/main HEAD); rc=0
for m in orchestrator triggers drafting_agent research_agent reporting_agent tracking_agent; do
  diff <(git show "$base:backend/arp/engagement/$m.py" | grep -vE '^\s*(from|import) ') \
       <(grep -vE '^\s*(from|import) ' "backend/arp/domains/stewardiq/agents/$m.py") || rc=1
done; exit $rc
```

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Slice 3 PR head | `cd backend && python scripts/export_openapi.py && cd .. && git diff --exit-code "$(git merge-base origin/main HEAD)" -- frontend/src/api/openapi.json frontend/src/api/schema.gen.ts` | Exit 0 (the exported document equals main's, byte for byte) | unit |
| AC-2 | Slice 3 PR head | `ls backend/arp/api/routers/stewardship_{policies,monitoring,reporting,outreach}.py` | Exit 0 | unit |
| AC-3 | Slice 3 PR head | `cd backend && python3 -c "from arp.api.routers import stewardship as s; print(sorted(n for n in vars(s) if not n.startswith('__')))"` | Prints `['APIRouter', 'annotations', 'router', 'stewardship_monitoring', 'stewardship_outreach', 'stewardship_policies', 'stewardship_reporting']` | unit |
| AC-4 | Slice 3 PR head | the AC-4 command above | Prints exactly the four lines above | unit |
| AC-5 | Slice 3 PR head | `git diff --exit-code origin/main...HEAD -- backend/arp/api/main.py` | Exit 0 | unit |
| AC-6 | Slice 3 PR head | `test -e backend/arp/engagement` | Exit 1 | unit |
| AC-7 | Slice 3 PR head | `ls backend/arp/domains/stewardiq/agents/{__init__,orchestrator,triggers,drafting_agent,research_agent,reporting_agent,tracking_agent}.py` | Exit 0 | unit |
| AC-8 | Slice 3 PR head | `git grep -n -e 'arp\.engagement' -e 'from arp import engagement' -e 'arp/engagement' -- backend .github` | Exit 1 (no match) | unit |
| AC-9 | Slice 3 PR head | the AC-9 command above | Exit 0 (only import lines differ in all six modules) | unit |
| AC-10 | Slice 3 PR head, backend installed with `pip install -e backend` from this same checkout (as in CI's Backend job) | `cd backend && python3 -c "import arp.engagement"` | Exit 1 with `ModuleNotFoundError: No module named 'arp.engagement'` in stderr | unit |
| AC-11 | Slice 3 PR head | `cd backend && python3 -c "import arp.cli.engagement, arp.api.routers.engagement"` | Exit 0 | unit |
| AC-12 | Slice 3 PR head | `python3 .github/scripts/arch_guard.py --strict` | Exit 0 | unit |
| AC-13 | Slice 3 PR head | `grep -c '' .github/arch_shims/arp.llm.base.txt` and `python3 -c "import json; print(len(json.load(open('.github/arch_domain_baseline.json'))['cross_domain_edges']))"`, compared with the same commands on main | Each is exactly main's value minus the lines named in D3 (2 shim lines, 1 baseline edge) | unit |
| AC-14 | Slice 3 PR head | `grep -n '"engagement"' .github/scripts/arch_guard.py` | Exit 1 | unit |
| AC-15 | Slice 3 PR head | `git diff --name-only origin/main...HEAD` | Lists only: the four new routers, `stewardship.py`, the 7 moved or added `agents/` files and the deleted `arp/engagement/__init__.py`, `api/routers/engagement.py`, `cli/engagement.py`, `schemas/engagement.py`, `domains/argus/public.py`, `arch_guard.py`, the two baseline files, the ADR, the 12 test files of D5, and the extra test files D5 allows | unit |
| AC-16 | Stack | `GET /api/stewardship/policies/phrase_blocklist` | `200`; body keys are exactly `policy_id`, `active_version`, `active`, `versions`, `activations`, and `policy_id` = `phrase_blocklist` | holdout |
| AC-17 | Stack | `GET /api/stewardship/drafts`, `GET /api/stewardship/report`, `GET /api/stewardship/universe` | Each `200` | holdout |
| AC-18 | Stack | `POST /api/stewardship/style/check` `{"text": "We expect a Paris-aligned plan."}` | `200`; `flags` has exactly 1 entry | holdout |
| AC-19 | Stack; `POST /api/engagement/records` `{"company_id":"<fresh id>","name":"S3"}`, then `POST /api/engagement/records/<id>/issues?name=S3` `{"theme":"climate_mitigation"}`; `<issue_id>` is the `issue_id` field of that response | `GET /api/engagement/records/<id>/issues/<issue_id>/next-action` | `200`; `action` = `dispatch_research` (the orchestrator answers from its new place) | holdout |
| AC-20 | Stack | `POST /api/stewardship/drafts/drf_doesnotexist/approve` `{"note":""}` | `404`, `detail` = `Unknown draft` | holdout |
| AC-21 | Slice 3 PR head | `cd backend && ruff check . && python3 -m pytest` with `ARP_TEST_POSTGRES_DSN` set (CI's Backend job) | Exit 0 except tests that fail the same way on main (a missing optional package such as `vl_convert`) | unit |
| AC-22 | Slice 3 PR head | `cd backend && python3 -c "from fastapi import FastAPI; from arp.api.routers import stewardship as s; a = FastAPI(); a.include_router(s.router); print(list(a.openapi()['paths']))"` | Prints the paths of AC-4's four lines, in that order: policies, monitoring, reporting, outreach (18 paths; the same as this command on the merge base) | unit |
| AC-23 | Slice 3 PR head | `grep -n 'engagement.research_agent' docs/adr/0002-legacy-packages-mapped-to-domains.md` | Exit 1 | unit |
| AC-24 | Slice 3 PR head | `git diff -U0 origin/main...HEAD -- .github/arch_shims/arp.llm.base.txt .github/arch_domain_baseline.json \| grep -E '^[+-][^+-]'` (`\|` is the pipe) | Prints exactly three lines: `-arp.engagement.drafting_agent`, `-arp.engagement.research_agent`, `-    "arp.engagement.research_agent -> arp.extraction.extractor_agent",` | unit |

Must not change: the OpenAPI document (AC-1), `main.py` (AC-5), the moved modules' code (AC-9), the CLI and router imports (AC-11),
the routes' answers (AC-16 to AC-20), and the test suite's results (AC-21). The parent spec's AC-1 to AC-14 apply to
this PR too; its AC-11, AC-13 and AC-14 are this spec's AC-1, AC-6 and AC-8.

## Non-goals

- Moving `arp/stewardship/*`, `arp/rfp/*` or `arp/refine/*` into `arp/domains/stewardiq/`.
- Splitting `stewardship_worklist.py`, `stewardship_intake.py` or `engagement.py`.
- Exporting the agents through `public.py`, or routing `arp.api` through `public.py`.
- Other docs under `docs/` that mention `arp.engagement` keep their old paths.
- Updating `openwiki/` by hand (the weekly `/context-refresh` regenerates it).
