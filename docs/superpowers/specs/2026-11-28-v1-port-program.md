# Port the remaining v1 Argus and R&D Lab PRs to v2

Date: 2026-11-28
Slug: v1-port-program
Risk: this spec PR is `risk:low` (one docs file). Each port PR carries the risk label its row in the Ports table
gives.

Status: Approved on 2026-11-28 by the port session under the owner's standing instruction ("falls befunde auftreten in der spec critic, löse diese und geb frei"), after three spec-critic rounds whose findings were all fixed.

## Summary

ARP v2 was copied from v1 at the merge of v1 PR #747 (`00a56fd0`, 2026-11-26 07:05 +0100). Since then v1 has kept
merging Argus and R&D Lab work, and more of it is still open there. This spec lists every such v1 PR that v2 does
not have yet, says in which order each is ported, where its code goes under v2's rules, which risk label and
`Spec:` / `Rows:` lines its port PR carries, and which checks every port PR passes. The feature behaviour itself is
already defined by the v2 copies of the feature specs (approved in the Wave 0b batch, 2026-11-28); this spec adds
no product behaviour.

## Why

- The owner asked for v2 to reflect every Argus and R&D Lab PR opened or merged in v1 since the copy.
- A v1 diff does not drop into v2 as it is: v2 moved code (`arp.storage.xbrl_store`, `arp.job_runtime.trace`,
  `arp.orchestration.resume`), removed features (OpenSearch, Decision Studio, Portfolio Builder), enforces
  `arch_guard --strict` with an empty allowlist, a domain map (`LEGACY_DOMAINS`) and a shim ratchet, and uses
  `HashRouter` plus feature barrels in the frontend. The v2 feature specs already carry these amendments; the port
  PRs have to follow them.
- `git apply -3` of each v1 diff onto v2 `main` (`eb827ce6`) gives the conflict counts in the Ports table. Ports
  that touch the same files have to land in a fixed order.

## Already done (not part of this spec's work)

| v2 PR | v1 PR | Spec | State on 2026-11-28 |
|---|---|---|---|
| F1 (13 specs copied and amended) | specs #731 to #751 | all below | merged |
| F3 | #343 EXIOBASE sectors | | merged |
| #85 | #749 extraction trace ranks | `extraction-trace-parse-report` | open, CI running |
| #86 | #748 parse report (open in v1) | `extraction-trace-parse-report` | open, CI running |
| #87 | #752 signal store slice a (open in v1) | `theme-radar-signal-store` | open, CI running |
| #88 | #744 Thematic Universe quick fixes | `thematic-universe-quick-fixes` | open, CI running |
| #89 | #743 precision scorecard slice 1 | `theme-precision-scorecard` | open, CI running |
| #90 | #756 funnel on for tuned themes | `theme-funnel-tuning` | open, CI running |

## Goals

- G1: Every v1 Argus and R&D Lab PR merged since the copy, and every one still open there once it merges, has
  exactly one merged v2 port PR, plus at most one follow-up PR under rule 8 for v1 #748 and #752 (AC-3a, AC-3b,
  AC-4a to AC-4c, AC-19, Ports table).
- G2: Each port carries the v1 PR's behaviour and tests: every test the v1 PR adds exists and passes in v2 (AC-5,
  AC-6a, AC-6b) and the hidden rows it owes pass (AC-10a, AC-10b).
- G3: Each port keeps v2's architecture rules: layers, domain map, no new shims, no new cross-domain edges,
  C901 ≤ 15 (AC-1, AC-2, AC-8a, AC-8b, AC-12 to AC-15b).
- G4: The API contract stays in sync (AC-7).
- G5: A port changes nothing outside its v1 PR's scope (AC-9).
- G6: Each port is opened only after everything in its "Waits for" has merged (AC-11). Ports that share a file
  but have no "Waits for" link may land in either order; the later one merges `origin/main` in and resolves the
  conflict (Ports section, last paragraph).

Anti-goals: rewriting a v1 feature the v2 way beyond what the v2 feature spec asks; porting v1 factory or CI
changes (no row: they are simply not in the Ports table); using Antigravity's `feat/f5-desk-slices-2-3` as the
code source (AC-20, AC-21).

## Rules for every port PR

1. **One v1 PR, one port PR**, off `main`, opened only after everything in its Ports row's "Waits for" has merged. Title:
   `<v1 title> (port of v1 #<n>)`. Its description has the line `Port of v1 #<n> (merge <sha>)`, where `<sha>` is the
   v1 merge commit (a rule 8 follow-up says `Follow-up of v1 #<n> (merge <sha>)` instead), and the v1 PR's own
   `Spec:` line, and its `Rows:` line if the v1 PR had one, both verbatim.
2. **Source is the v1 merge diff**: `git diff <sha>^1 <sha>` in v1, applied with `git apply -3` onto v2 `main`,
   conflicts resolved by hand. Never merge a v1 branch. The session needs the v1 repo attached read-only and never
   the `holdout` repo.
3. **Follow the v2 feature spec where it differs from v1.** The v2 copies of the feature specs name the v2 homes
   (for example `arp.storage.xbrl_store` instead of `arp.xbrl_pipeline.store`, `arp.orchestration.resume`
   instead of `arp.orchestration.jobs`, `DocType.OTHER` in fixtures, the Typer CLI of `risk_view` in
   `arp/cli/risk_view.py`). Where the v1 diff imports a shim, the port imports the canonical module.
4. **Placement.** No new top-level package under `backend/arp/` except `risk_view` (P2), which is added to
   `LEGACY_DOMAINS` in `.github/scripts/arch_guard.py` as `"risk_view": "rd_lab"` (in the rd_lab block), and
   `docs/adr/0002-legacy-packages-mapped-to-domains.md` gets one appended sentence: "`risk_view` (v1 port P2) is
   mapped to `rd_lab`." Both in the P2 PR. Frontend screens go where the v2 feature spec says (desk pages exported lazily from
   `frontend/src/features/argus/index.ts`; R&D Lab pages from `frontend/src/features/rd_lab/index.ts`).
5. **No new shims, no new cross-domain edges, no allowlist entries.** `.github/arch_allowlist.json`,
   `.github/arch_domain_baseline.json` and `.github/arch_shims/*.txt` gain no lines.
6. **API contract.** A port that changes a router, request or response model runs
   `cd backend && python scripts/export_openapi.py` and `cd frontend && npm run gen:api` and commits both files.
   Conflicts in `openapi.json` and `schema.gen.ts` are resolved by regenerating, never by hand.
   A port that changes no model regenerates too; the files then stay unchanged.
7. **Tests.** Every test the v1 PR adds or changes is ported with it. A v1 test that cannot run in v2 as written
   (removed feature, moved module) is adapted, not dropped, and the PR lists each adapted test with the reason.
   No existing v2 test is deleted or weakened. A `# noqa` comment in the v1 diff for a rule v2's ruff does not
   select (for example `BLE001` in v1 #763) is dropped; any other `noqa` is a spec question (`factory:blocked`).
8. **v1 PRs still open** (Wave 3) are ported only after they merge in v1. If a v1 PR that v2 already ported while
   it was open (#748 → #86, #752 → #87) changes before its v1 merge, the difference between the head v2 ported and
   the v1 merge commit is ported as one follow-up PR with the same `Spec:` line, the `Rows:` line of the v2 PR it
   follows up (#86 or #87), and that PR's risk label. If nothing changed, there is no follow-up. A follow-up waits for
   the v1 merge of #748 or #752 and for v2 #86 or #87 to be merged.
10. **Cross-domain calls in two ports.**
    - P8: v1 #766 makes `research/match_graph.py` (rd_lab) import `field_evidence` from `arp.extraction.field_graph`
      (argus). The port adds `field_evidence` to `backend/arp/domains/argus/public.py` (re-exported like
      `build_walkthrough`, listed in `__all__`) and `match_graph.py` imports it from `arp.domains.argus.public`.
    - P12: v1 #765 calls `arp.xbrl_pipeline.views.query_facts(store, cik, annual_only=True, ...)`, which v2 removed
      (commit `9a7806bb`). The port adds a private helper `_annual_facts(store, cik10) -> list[FactView]` to
      `backend/arp/research_desk/turn.py` with v1's semantics: the rows of `XbrlStore.read_facts(cik10)` whose `form` is
      in `arp.ingestion.xbrl._ANNUAL_FORMS` or equals `"ESEF"`, whose `fiscal_period == "FY"` and for which
      `arp.ingestion.xbrl_models._full_year({"start": row.period_start, "end": row.period_end})` is true, each as a
      `FactView` whose `label` comes from `store.read_catalog(cik10)` (`f"{taxonomy}:{concept}"` → `label`), sorted by
      `period_end` descending. `XbrlStore` and `FactView` come from `arp.storage.xbrl_store` and
      `arp.storage.xbrl_models`.
9. **Reviews and gates** are the factory's usual ones: `Code review (factory)` on every port, `UI review
   (factory)` when `frontend/src/**` changes, and the evaluator for specs with `evaluator` rows owed by the PR.
   The Code review checks every row of the Acceptance table whose Given matches this port (AC-1 to AC-18, AC-20,
   AC-21) and quotes each command's result. Every port PR merges with a merge commit (`merge_method: merge`, or
   "Create a merge commit" on GitHub for a `risk:high` port).

## Ports

Wave 2 can start as soon as the PRs in "Waits for" have merged. Wave 3 waits in addition for the v1 merge.
Conflicts are the files `git apply -3` could not merge on v2 `main` `eb827ce6`, generated API files included.

| ID | Wave | v1 PR | Content | `Spec:` | `Rows:` (verbatim from the v1 PR) | Risk | Conflicts | Waits for |
|---|---|---|---|---|---|---|---|---|
| P1 | 2 | #761 (merged, `662a79b0`) | Retrieval bundle: field query, rerank small pieces, overlap removal, all off by default | `extraction-retrieval-bundle` | none | `risk:normal` | `retrieval/select_evidence.py` | v2 #85 |
| P2 | 2 | #754 (merged, `b4d0c5bb`) | Company risk view CLI. `backend/arp/risk_view/` stays pure logic and data; v1's `risk_view/cli.py` moves to `backend/arp/cli/risk_view.py`; `risk_view` mapped to `rd_lab` (rule 4) | `theme-risk-mode` | AC-1 to AC-18, AC-17b, AC-91 (v1 lists them one by one) | `risk:high` (edits `.github/scripts/arch_guard.py`) | `cli/__init__.py` | none |
| P3 | 2 | #755 (merged, `dda849c5`) | Company exposure rollup endpoint | `theme-company-exposure` | AC-1 to AC-30, AC-36 to AC-40 | `risk:normal` | API files only | none |
| P4 | 2 | #764 (merged, `b7bcd608`) | Calibrated confidence for theme matches. The calibration reader lives in `arp/research/` or `arp/schemas/`, never imported from `arp/golden_set/` | `theme-precision-scorecard` | AC-20, AC-21, AC-22, AC-22b, AC-23 to AC-27, AC-27b, AC-40, AC-42 | `risk:normal` | `cli/golden_set.py`, `config.py`, `research/match_graph.py` | v2 #89, v2 #90 (the `logger` in `match_graph.py` comes with v1 #756) |
| P5 | 2 | #745 (merged, `77bfa6ae`) | Research Desk slice 2: turn event stream, `DeskStart`, `DeskChat`, `OrbChat`, `ScopeChips`, `StageList`, `FigureCheck`, `CitationPanel`, desk route | `research-desk-wave1` | AC-32 to AC-49 | `risk:normal` | `tests/test_desk_api.py`, `App.tsx`, `api/client.ts`, `api/contract.ts`, API files | none |
| P6 | 3 | #763 (open) | `arp golden-set funnel-tune` | `theme-funnel-tuning` | AC-1 to AC-10, AC-19, AC-20 | `risk:normal` | `cli/golden_set.py` | v1 merge, v2 #89, v2 #90 |
| P7 | 3 | #769 (open) | Run quality box and calibrated confidence on theme results (scorecard slice 3) | `theme-precision-scorecard` | AC-28 to AC-39, AC-42 | `risk:normal` | `pages/ThemeBuilder.tsx`, API files | v1 merge, P4 |
| P8 | 3 | #766 (open) | Matcher on the shared retrieval path, evidence record; `field_evidence` through `arp.domains.argus.public` (rule 10) | `matcher-shared-retrieval` | none | `risk:normal` | `research/match_graph.py` | v1 merge, P1, P4 |
| P9 | 3 | #762 (open) | Risk mode for theme runs (risk-mode slice 2) | `theme-risk-mode` | AC-30 to AC-47, AC-50 to AC-56, AC-91, AC-92 | `risk:normal` | `api/routers/themes.py`, `research/pipeline.py`, `tests/test_path_guard.py`, API files | v1 merge, P2, P3 |
| P10 | 3 | #753 (open) | Theme Radar slice 1: theme ids, burst flag, growing themes, `GET /radar` | `theme-radar-screen` | AC-1 to AC-17, AC-19 to AC-27 | `risk:normal` | `api/routers/emerging_themes.py`, `emerging_themes/clustering.py`, `emerging_themes/pipeline.py`, `api/contract.ts`, API files | v1 merge, v2 #87 |
| P11 | 3 | #757 (open) | Theme revenue share slice 1 from XBRL segments | `theme-revenue-share` | AC-1 to AC-39, AC-44, AC-45 | `risk:high` (index maths) | none on `eb827ce6` | v1 merge, P4, P8 |
| P12 | 3 | #765 (open) | Research Desk slice 3: reviewed values and XBRL facts as sources, saved data panel; `_annual_facts` instead of `query_facts` (rule 10) | `research-desk-wave1` | AC-51 to AC-60 | `risk:normal` | stacked on #745 in v1, so it applies only after P5 | v1 merge, P5 |

"AC-a to AC-b" in this table stands for the full list the v1 PR spells out; the port PR copies the v1 line
verbatim. A port's risk label is at least the one in its row; a push that touches a `risk:high` path relabels it.

Order inside a wave follows "Waits for"; other ports may run in parallel. A port that is behind `main` when it is
ready to merge merges `origin/main` in, regenerates the API files (rule 6), and merges only once its checks are green
again on that head.

## Acceptance

These rows hold for every port PR (and every rule 8 follow-up). Each port also owes the hidden rows of its `Rows:`
line (AC-10a, AC-10b). Terms: `<n>` and `<sha>` are the port's v1 PR number and v1 merge commit; `V1` is a checkout
of the v1 repo whose remote `origin` is v1; "head" is the port PR's head commit in a v2 checkout; "base" is
`git merge-base origin/main HEAD`. In the table, `\|` stands for the shell pipe `|`. All rows are `unit` on purpose:
they are repo and CI facts, checked by the port's `Code review (factory)`, which quotes each command's output.
Product behaviour is checked by the feature specs' own rows.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Head | `python3 .github/scripts/arch_guard.py --strict` | Exit 0 | unit |
| AC-2 | Head | `git diff base HEAD -- .github/arch_allowlist.json .github/arch_domain_baseline.json '.github/arch_shims/*.txt' \| grep -c '^+[^+]'` | Prints `0` | unit |
| AC-3a | The port PR's description | read it | It has exactly one line matching `Port of v1 #<n> (merge <sha>)` or `Follow-up of v1 #<n> (merge <sha>)`; for `Port of`, `<n>` is the v1 PR of one Ports row; for `Follow-up of`, `<n>` is 748 or 752 | unit |
| AC-3b | AC-3a's `<sha>` | `git -C V1 merge-base --is-ancestor <sha> origin/main` | Exit 0 | unit |
| AC-4a | The port PR's description | compare with its Ports row (for a follow-up: with v2 #86 or #87) | Exactly one `Spec:` line, equal to the row's `Spec:` value | unit |
| AC-4b | Same | same | A `Rows:` line is present exactly when the row gives one, and is identical to the v1 PR's line (for a follow-up: to the v2 PR's line) | unit |
| AC-4c | The port PR's labels | same | Its `risk:` label is at least the row's (low < normal < high) | unit |
| AC-5 | `V1` at `<sha>`; head | for each test function the v1 diff adds (file `F` under `backend/tests/`, name `N`, from the lines of `git -C V1 diff <sha>^1 <sha> -- F` matching `^\+\s*(async )?def (test_\w+)`), run `git grep -q -P '^\s*(async )?def N\b' HEAD -- F`, or the same grep on the v2 path the PR lists for `F` under rule 7 | Exit 0 for every (`F`, `N`) | unit |
| AC-6a | Head | CI runs `Backend (lint + tests)` and, when the PR changes a file under `backend/tests/e2e/`, `E2E (browser)` | Each of those jobs concludes `success` | unit |
| AC-6b | Head | `git diff base HEAD -- backend/tests \| grep -cE '^\+.*(pytest\.mark\.(skip\|xfail)\|pytest\.skip\()'` | Prints the same number as the same `grep` on `git -C V1 diff <sha>^1 <sha> -- backend/tests` | unit |
| AC-7 | Head | `cd backend && python scripts/export_openapi.py && cd ../frontend && npm run gen:api && git diff --exit-code src/api/openapi.json src/api/schema.gen.ts` | Exit 0 | unit |
| AC-8a | Head | `cd backend && ruff check .` | Exit 0 | unit |
| AC-8b | Head | `git diff base HEAD \| grep -c '^+.*noqa'` | Prints `0` | unit |
| AC-9 | Head | `git diff --name-only base HEAD` | Every path is in `git -C V1 diff --name-only <sha>^1 <sha>`, or is a v2 home the v2 feature spec or rule 10 names for one of those files, or is one of: for P2 `backend/arp/cli/risk_view.py`, `.github/scripts/arch_guard.py`, `docs/adr/0002-legacy-packages-mapped-to-domains.md`; for P5 `frontend/src/features/argus/index.ts`; for P8 `backend/arp/domains/argus/public.py`; or a test file listed as adapted under rule 7 | unit |
| AC-10a | Port PR with a `Spec:` line | the `Holdout acceptance` check runs on head | It concludes `success`, or it concludes `failure` and every failing result line is a row named in a `Holdout exception: AC-<n> (<reason>)` line of the PR description | unit |
| AC-10b | Any port PR | read the `Holdout acceptance` log | It has one result line per `holdout` row the PR owes (the rows of its `Rows:` line, or every `holdout` row of its `Spec:` when it has no `Rows:` line), and each ends in `pass`, except a row accepted under the Holdout exception below | unit |
| AC-11 | Port PR (for a follow-up: what rule 8 says it waits for) | compare `merged_at` of each item in its "Waits for" with the port PR's `created_at` | Every v2 PR named there, and every v1 PR behind "v1 merge", has a `merged_at` earlier than the port PR's `created_at` | unit |
| AC-12 | P2 head | `test -e backend/arp/risk_view/cli.py` | Exit 1 | unit |
| AC-13 | P2 head | `git grep -n -e 'import typer' -e 'from typer' -e 'from arp.cli' -- backend/arp/risk_view` | Exit 1 | unit |
| AC-14 | P2 head, from the repo root | `python3 -c "import sys; sys.path.insert(0, '.github/scripts'); import arch_guard; print(arch_guard.LEGACY_DOMAINS['risk_view'])"` | Prints `rd_lab` | unit |
| AC-15a | P2 head, backend installed | `arp risk-view --help` | Exit 0 | unit |
| AC-15b | Same | same | The output's command list names `run`, `batch` and `golden` | unit |
| AC-16a | P5 head | `grep -c DeskStart frontend/src/features/argus/index.ts` | Prints a number ≥ 1 | unit |
| AC-16b | P5 head | `grep -c DeskChat frontend/src/features/argus/index.ts` | Prints a number ≥ 1 | unit |
| AC-17 | Head of any port | `git grep -ci -e retrieval_backend -e opensearch -- backend/arp \| awk -F: '{s+=$NF} END{print s+0}'` | Prints the same number on head as on base | unit |
| AC-18 | Head of any port | `git grep -c -e 'arp.xbrl_pipeline.store' -e 'arp.xbrl_pipeline.models' -e 'arp.xbrl_pipeline.views' -e 'from arp.xbrl_pipeline import' -- backend \| awk -F: '{s+=$NF} END{print s+0}'` | Prints the same number on head as on base | unit |
| AC-19 | v2 `main` once every Ports row has a merged port PR; checked by the session that drives this spec (the port thread, or `/factory v1-port-program`) the first time it sees all 12 merged, posted as a comment on the spec PR | for each `<n>` in the Ports table, `git log origin/main --merges --grep "(port of v1 #<n>)" --format=%h \| wc -l` | Prints `1` for each `<n>` | unit |
| AC-20 | P5 or P12 head | `git merge-base --is-ancestor d481916 HEAD` (`d481916` is the tip of `feat/f5-desk-slices-2-3`) | Exit 1 | unit |
| AC-21 | P5 or P12 head | `test -e backend/arp/research_desk/saved.py` | Exit 1 | unit |

**Holdout exception** (owner, 2026-11-28): when a hidden row fails because of the CI environment, or the hidden
test itself is wrong or stricter than its row and cannot be fixed in the port, the port may merge with that row
named in its PR description as `Holdout exception: AC-<n> (<reason>)`, and the hidden test is fixed in the
`holdout` repo by a test-writer session the same night. A failure that shows a real bug in the port is never an
exception. Owner decision 2026-11-28: the session driving these ports merges every port PR itself once its checks
are green (or green except a named Holdout exception), `risk:high` ports included.

Must not change: layer rules, domain map ratchet and shim baselines (AC-1, AC-2; AC-14 adds only the one key);
files outside each port's scope (AC-9); removed OpenSearch code stays removed (AC-17); no new imports of the XBRL
shims or of the removed XBRL views (AC-18); every existing v2 test (rule 7, the `No tests removed` check).

## Non-goals

- New product behaviour. Anything a port needs beyond its v1 diff and its v2 feature spec is a spec question
  (`factory:blocked`), not a decision the builder takes.
- Research Desk slice 4 (uploads, `risk:high`): no v1 PR exists yet. It gets ported like P12 once v1 merges one.
- v1 factory and process PRs (#767, #768, #770) and v1 CI-only or pre-copy PRs (#353, #374, #502, Dependabot
  #725 to #730). v2's process files are changed by their own PRs.
- Antigravity's `feat/f5-desk-slices-2-3` branch. It rewrote the desk differently from v1 (`saved.py`, 4 real
  test failures after fixing `create_run`); P5 and P12 port v1 #745 and #765 instead.
- Antigravity's `test/e2e-v2-roadmap` suite as a CI gate. It stays a target suite until most of it passes.
- Closing v1 PR #343. That is the owner's call in v1.
