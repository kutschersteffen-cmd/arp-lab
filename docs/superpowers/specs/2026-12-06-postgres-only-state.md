# Postgres as the only state store (simplification wave C)

Status: Approved (self-approved after two spec-critic passes with all findings fixed, per the owner's rule of 2026-11-28), 2026-12-06. Slice 3 amendment (slice 4 merged in, observations added on the owner's tap): self-approved 2026-12-06 after spec-critic passes. Slice 5 amendment: self-approved 2026-12-06 after two spec-critic passes with all findings fixed.
Slug: `postgres-only-state`
Risk: `risk:normal` for slices 1 and 2 (no DDL); `risk:high` for slices 3 and 5 (Alembic revision, migration code).
Size: M as a feature, delivered as five slices. Slices 1 and 2 are specified to build. Slices 3 to 5 carry a design
sketch; each gets its acceptance rows in an amendment to this spec, with its own spec-critic pass, before its builder
starts.
Basis: the owner's go for wave C on 2026-12-06 16:18 Berlin (card "Welle C heute bauen") and the simplification plan
https://claude.ai/artifact/XQGzCVWsSfgyoKg7V6EVuL, wave C. Point C4 there (Neo4j to `company_relations`) is
already done: company-data-model slice 1 (#287) and the Neo4j removal (#296).

## Summary

Some state that other processes need still lives in files: the eight scheduler configurations (`schedule.json`), the
Argus draft flows (`runs/_flows/*.json`) and most of the portfolio store. Since #277 the schedulers run in the
separate `arp worker run` process, so a schedule saved in the UI reaches the worker only after the worker restarts.
This spec moves that state into Postgres, so the API, the worker and the CLI all read the same rows, and a new
install needs no shared data folder for it. It also makes Alembic the only way to build the schema: revision 0001
becomes a frozen SQL file and `postgres_schema.py` goes. Databases created before Alembic are no longer upgraded,
and the StewardIQ voice tables and columns of revision 0004 are declared on the ORM.

## Decisions for the owner

1. **Where the rows go.** Default taken: the existing `app_documents` JSONB table through
   `arp/db/json_document_repo.py` for configuration-like records (schedules, flows, portfolio groups, alert rules,
   holders). New tables only for append-only logs and bulk rows: `portfolio_events`, `holdings_revisions` and `portfolio_observations`, in one
   revision in slice 3 (slice 4 merged in). Slices 1 and 2 add no revision.
2. **Existing files.** Default taken: each store imports its old file the first time it finds no row, once, and
   leaves the file where it is (nothing is deleted). A later clean-up may remove the folders.
3. **Model result cache** (`cache_dir/models`). Not moved: it is a cache that can be deleted at any time. It stays a
   file cache.
4. **PDFs, XBRL downloads and exports** stay on disk (blob store), as the plan says.

## What exists today (`origin/main` `6691cbf`)

- `arp/platform/interval_scheduler.py::IntervalScheduler` keeps its config in `<state_dir>/schedule.json`, reads it
  once in `start()` and on `load_config()`. Eight subclasses: calibration, discovery, emerging themes, light scan,
  taxonomy researcher, publishing, review analytics, portfolio monitoring. `PUT …/schedule` routes call
  `save_config`, which writes the file and reschedules only in the process that handled the request (the API, which
  runs no scheduler since #277).
- `arp/argus/flows.py::FlowStore`: one JSON file per draft flow under `runs_dir/_flows/`, used by the Argus start
  screen (`/api/argus/flows…`).
- `arp/storage/postgres_portfolio_store.py::PostgresPortfolioStore` keeps portfolios, securities and companies in
  Postgres but still delegates 30 methods to the file `PortfolioStore` (`self._files`): observations, latest
  observations, news, flags, groups, alert rules, alert events, governance events, holdings revisions, holders,
  holdings audit.
- `arp/db/postgres_schema.py` (777 lines) builds and patches the schema: `create_all` of the current ORM, missing
  columns added, 24 recorded steps (2 pre-create, 22 after) in a `schema_migrations` table. `migrations/versions/0001_baseline.py` calls it
  (`ensure_schema_on_connection`), so what revision 0001 creates changes whenever the ORM changes. The 12 `stw_*`
  tables of the StewardIQ voice design (`stw_programmes` … `stw_report_runs`) are created only by Alembic `0004`
  and are not declared in `arp/db/postgres_models.py`; nor are the 59 columns `0004` adds to existing tables (`ADDED_COLUMNS`: 53 on `stw_*` tables, 6 on
  `vote_meetings`, `vote_items`, `vote_decisions`), so
  `arp db check-postgres` prints a `drift: … exists in the database but not in the models` line for each.

## Goals

1. A schedule saved through the API takes effect in a running worker within 60 seconds, without a restart (AC-1 to
   AC-11).
2. Draft Argus flows survive a change of `runs_dir` and are the same for every API process (AC-12 to AC-18).
3. `PostgresPortfolioStore` delegates nothing to the file store except saved analytics (slice 3, AC-38 to AC-62).
4. One way to build the schema: Alembic only (slice 5).

## Non-goals

- No change to any API request or response shape.
- No change to company tables, `observations.record` or `company_facts` (company-data-model owns them).
- No migration squash; `0001` keeps its revision id.
- XBRL store, taxonomy and topic stores, stewardship config/worklist files: later, outside this spec.

## Design

### Slice 1: schedules in Postgres (build now)

- **Seam.** `arp.platform` may import only platform and core, so
  `IntervalScheduler.__init__(state_dir, config_store, poll_seconds: float = 60)` takes a `config_store` with
  `get_with_version(key) -> (dict, int) | None` and `put(key, payload) -> int` (a `Protocol` in
  `interval_scheduler.py`). `arp.platform` imports nothing from `arp.db` or `arp.config`. Each of the eight
  subclasses' `__init__` gains a required keyword `config_store` and passes `poll_seconds` through; the builders
  (`arp/runtime/schedulers.py`, `arp/cli/discovery.py`, any other caller found by grep) pass
  `JsonDocumentRepo(require_dsn(settings), "schedules")` and `settings.schedule_poll_seconds`. Tests use an
  in-memory fake store; tests that assert on `schedule.json` contents are rewritten to assert on the store, and each
  test change is listed in the PR.
- **Key.** Each scheduler's row key is its class's existing `job_id` (eight keys, listed in AC-11). No `job_id`
  changes.
- **Load.** `load_config()` returns the row when there is one. With no row, and `<state_dir>/schedule.json`
  existing and parsing as the config model, it `put`s that content as the row (one-time import) and returns it. With
  no row and no valid file it returns the class default and writes nothing. The file is never changed or deleted.
- **Save.** `save_config` and the post-run write (`_write`, which records `last_run_id` / `last_calendar_fire`)
  `put` the row and remember the version `put` returned.
- **Poll.** `start()` reads `get_with_version` and remembers that version (None when there is no row), then also
  launches a poll task, cancelled in `shutdown()`. Every `poll_seconds` (setting `schedule_poll_seconds`, env
  `ARP_SCHEDULE_POLL_SECONDS`, int, default 60, minimum 1) the poll reads `get_with_version`. A missing row is
  ignored. A version equal to the remembered one is ignored. Any other version is applied (`_reschedule`) and
  remembered. Every `put` by this instance remembers the version it returned, so a run's own `last_run_id` write
  never starts another run.

### Slice 2: Argus flows in Postgres (build now)

- **Store.** `FlowStore(dsn: str, import_dir: Path)` keeps its public methods and return values (`create`, `get`,
  `save`, `list`, `update`, `delete`). Each flow is a row in `JsonDocumentRepo(dsn, "argus_flows")`, keyed by
  `flow_id`, payload `ArgusFlow.model_dump(mode="json")`. The file `KeyedLock` goes. `update` uses
  `JsonDocumentRepo.update` (advisory lock); on a missing `flow_id` it returns None and writes no row (the updater
  raises a private sentinel that `FlowStore` catches, rolling the transaction back). `delete` does its
  `only_empty` / `is_starting` check and the delete inside one `JsonDocumentRepo.update`-style locked transaction
  (add `JsonDocumentRepo.delete_if(key, predicate) -> bool | None`: None when missing, False when the predicate
  refuses, True when deleted).
- **Import, once per database.** On `list()` or `get()`, `FlowStore` checks a marker row
  `app_documents('argus_flows_import', 'done')`. Without it, it imports every `*.json` file directly in `import_dir`
  that parses as `ArgusFlow`, each with `put_if_absent(flow_id, …)` (an existing row is never overwritten), then
  writes the marker with `put_if_absent`. With the marker present it imports nothing, so a flow deleted after the
  import does not come back. A module-level set of `(dsn, import_dir)` pairs already checked avoids the marker
  query on every request. Files are never changed or deleted; a file that does not parse is skipped and logged.
- **Wiring.** `get_flow_store` and `arp/argus/run_review.py` (which builds a `FlowStore` directly) pass
  `require_dsn(settings)` and `settings.runs_dir / "_flows"`. Existing tests that build `FlowStore(path)` move to
  `FlowStore(dsn, path)` and are listed in the PR.
- **Out of scope.** `runs_dir/_flows/_checks` (the router's `checks_dir`) stays on disk: it is a cache of document
  checks that is rebuilt when missing.

### Slice 3: portfolio side records in Postgres (amendment, 2026-12-06; slice 4 merged in)

Basis: `origin/main` `83eee12c`. Slices 3 and 4 touch the same two store classes, so one builder builds them as
one PR (`risk:high`, it adds a revision). Slice 4 is retired as a separate slice.

**Moves** (every method `PostgresPortfolioStore` delegates to `self._files` today):

| Records | Today (under `ARP_PORTFOLIOS_DIR`, default `REPO_ROOT/portfolios`, i.e. `<repo>/portfolios`, not under `backend/`) | Postgres |
|---|---|---|
| Groups (all versions) | `groups.json` `{group_id: [version, …]}` | `app_documents` `portfolio_groups`, key `group_id`, payload `{"versions": [...]}` |
| Alert rules | `monitoring/rules.json` | `app_documents` `alert_rules`, key `rule_id` |
| Holders | `holdings/holders.json` | `app_documents` `holders`, key `<kind>:<holder_id>` |
| Alert events | `monitoring/<scope_id>/events.jsonl` | `portfolio_events`, `stream = 'alert'`, `scope_id` |
| Governance events | `governance/events.jsonl` | `portfolio_events`, `stream = 'governance'` |
| Holdings audit | `holdings/audit.jsonl` | `portfolio_events`, `stream = 'holdings_audit'` |
| News | `news/items.jsonl` | `portfolio_events`, `stream = 'news'`, `company_id` |
| Risk flags | `news/risk_flags.jsonl` | `portfolio_events`, `stream = 'risk_flag'`, `company_id` |
| Holdings revisions | `holdings/revisions/<kind>/<holder>/<date>.r<n>.jsonl` | `holdings_revisions` |

- **One revision**, the next free number when the PR opens (`main` is at `0015_bom_store` on 2026-12-06;
  `down_revision` = `main`'s head then; renumbered if another revision lands first), named `portfolio_records`,
  idempotent (`if_not_exists`), with a downgrade that drops its three tables (`portfolio_observations` below):
  - `portfolio_events`: `id BIGSERIAL PRIMARY KEY`, `stream TEXT NOT NULL`, `scope_id TEXT NULL`,
    `company_id TEXT NULL`, `payload JSONB NOT NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`; indexes
    `(stream, scope_id, id)` and `(stream, company_id, id)`. `payload` is exactly the JSON object the file line holds
    today (including `event_type` and `at` where the file has them). Lists return payloads in `id` order, which is
    the order lines were appended.
  - `holdings_revisions`: `kind TEXT`, `holder_id TEXT`, `as_of_date TEXT`, `revision INTEGER`, `holdings JSONB NOT
    NULL` (the list of `Holding` objects), `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`, primary key
    `(kind, holder_id, as_of_date, revision)`. `save_revision` stays write-once: a second save of the same key raises
    `FileExistsError` (same exception type as today, so callers don't change).
  - All three declared in `arp/db/postgres_models.py`.
- **`PostgresPortfolioStore`** implements these methods itself, with the same signatures and return types; the file
  `PortfolioStore` keeps its own implementation unchanged (it is still used for observations, link rules and by the
  parity test). `list_all_alert_scope_ids` = sorted distinct `scope_id` of `stream = 'alert'`.
- **Import of existing files**, once per database: the first call of any moved method checks a module-level set of
  `(dsn, portfolios_dir)` pairs already checked (as slice 2 does); for a new pair it reads the marker row
  `app_documents` `portfolio_import`/`done`. Without it, it holds `pg_advisory_lock(hashtext('portfolio_import'))` on
  one connection, reads the marker again, and if still absent reads every file in the table above that exists and
  writes its records, then writes the marker and releases the lock. Records are written only where none exist yet:
  documents with `put_if_absent`; alert events per `scope_id` (a scope with any `stream = 'alert'` row is skipped);
  governance, holdings_audit, news and risk_flag per stream (a stream with any row is skipped); revisions per
  `(kind, holder_id, as_of_date, revision)`. Unreadable lines or
  files are skipped with one warning each. Files are never changed or deleted. `arp portfolio import-files` runs the
  same import now and prints one line per kind, `  <kind>: <n> imported`, with kinds `groups`, `alert_rules`,
  `holders`, `alert`, `governance`, `holdings_audit`, `news`, `risk_flag`, `holdings_revisions`, `observations`; with the marker
  already set it prints `Already imported.` and exits 0.
- **Observations move too** (owner's card tap 2026-12-06 18:49 Berlin, "Heute mitbauen"). `DataPointObservation`
  histories (`datapoints/<company_id>/<field_id>.jsonl`, ~81k files on the showcase house) go into a third table of
  the same revision:
  - `portfolio_observations`: `id BIGSERIAL PRIMARY KEY`, `company_id TEXT NOT NULL`, `field_id TEXT NOT NULL`,
    `observed_at TEXT NOT NULL`, `source TEXT NOT NULL`, `payload JSONB NOT NULL` (the observation's JSON as the file
    line holds it), `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`; index `(company_id, field_id, id)`.
  - `append_observation` inserts one row. `load_observations(c, f)` returns the rows in `id` order.
    `list_observation_keys()` = sorted distinct `(company_id, field_id)`.
  - `latest_observation(c, f, as_of)` keeps today's rule: rows with `left(observed_at, 10) <= as_of` when `as_of` is
    not empty (`None` and `""` mean no filter, as today); among them the last appended (highest `id`) with `source <> 'simulated'`, else the last appended of all.
    One query, no process cache.
  - New bulk method on both stores: `latest_observations(as_of: str | None) -> dict[tuple[str, str],
    DataPointObservation]`, every recorded pair with the same rule. Postgres: one `SELECT DISTINCT ON (company_id,
    field_id) … ORDER BY company_id, field_id, (source = 'simulated'), id DESC`. File store: the loop over
    `list_observation_keys()` + `latest_observation` that callers run today, so its behaviour is unchanged.
  - Callers that loop over all keys use the bulk method: `arp/stewardship/universe.py::latest_observations` and
    `fill_observation_cache`, `arp/stewardship/worklist.py::latest_observations`. Per-pair callers
    (`companies.py`, `datapoint_mapping.py`, `showcase/load.py`, `data_hub/semantic`) stay as they are.
  - `PostgresPortfolioStore.seed_latest_observations()` returns `{}` and `save_latest_observations(…)` returns
    `False`, writing nothing; `observations_latest.json` is no longer written by it.
  - Import: a pair's file is imported, in line order, when that pair has no row yet. The import is part of the same
    one-time import (kind `observations`, counted in pairs). It writes in batches of at most 5,000 rows and logs one
    progress line per 10,000 pairs. `wait_for_fill` at API start-up waits for it as it waits for the cache fill today.
  - House build freshness: `arp/stewardship/universe.py::input_version` reads
    `(SELECT count(*), coalesce(max(id), 0) FROM portfolio_observations)` in place of the `datapoints` file scan
    (`_observation_files`, which goes), so a new observation still rebuilds the kept house build.
  - `scripts/demo_pack.py`: export drops `_leave_out_simulated` (the observations travel in the database dump);
    import runs `arp db upgrade` before `_write_simulated`, so a pack made before this change restores, upgrades,
    then writes the simulated observations into the new table. `showcase/load.py` already skips observations that
    exist, so a re-import adds no duplicate rows.
  - Supersedes, for the Postgres store only (their tests on the file `PortfolioStore` stay): workbench-review-fixes
    AC-4, AC-5, AC-8, AC-9 (the `observations_latest.json` compact file) and stewardship-house-universe-cache
    AC-31's file-unlink case, AC-39 and the symlinked-file check. The builder confirms the exact test names and
    lists them in the PR; their holdout tests are retired in the same change.
- **Not moved: saved analytics** (`analytics.json`): later, outside this spec. Link rules are already in Postgres
  (`LinkRuleModel`).

### Slice 5: one schema path (amendment, 2026-12-06)

Basis: `origin/main` `83eee12c` (Alembic head `0015_bom_store`). Not blocked: company-data-model has no `0012` any
more (its slice 2 is DDL-free and keeps the column names `company_uuid` / `company_id`).

- **Frozen baseline.** New file `backend/migrations/versions/0001_baseline.sql`, generated once from the PR's
  merge-base with `main`: a fresh database, `alembic upgrade 0001_baseline` with today's code, then
  `pg_dump --schema-only --no-owner --no-privileges --exclude-table=public.schema_migrations
  --exclude-table=public.alembic_version`, with Postgres 16 and pgvector as CI uses them (`pgvector/pgvector:pg16`).
  Remove from the dump every `SET …` line, every `SELECT pg_catalog.set_config(…)` line, every `COMMENT ON
  EXTENSION` line and every `\restrict` / `\unrestrict` line, so the Alembic connection's `search_path` is
  unchanged; turn `CREATE EXTENSION vector` into `CREATE EXTENSION IF NOT EXISTS vector`. The file's first comment line names the commit and the `pg_dump` version it came from.
  The file is never edited afterwards; schema changes are new revisions, as today.
- **`0001_baseline.upgrade()`** keeps its revision id and `down_revision = None`. Online: if `public.runs` already
  exists, it raises `RuntimeError` with the message in AC-30 and changes nothing; otherwise it runs the file with
  `bind.exec_driver_sql(sql)` (one call, no bind parameters). Offline (`--sql`): it emits the file's text with
  `op.execute`. It no longer imports `arp.db.postgres_schema`, `arp.db.models` or `arp.db.postgres_models`.
  The capex seed rows that `ensure_schema_on_connection` wrote are written by `0003` already (same rows), so 0001
  writes no rows.
- **Pre-Alembic databases are no longer upgraded; this is intended.** v2 has used Alembic since its first revision
  and every known install (demo stack, CI, the corporate workspace on `0008`) has an `alembic_version` row. The
  legacy renames, column reconciliation and the 24 recorded steps go with `postgres_schema.py`.
- **Proof of the freeze.** The PR body shows the AC-25 commands and their output; the reviewer reruns them.
  `0001_baseline.sql` is regenerated (same recipe) each time `origin/main` is merged into the branch, until the PR
  merges; from the merge on it is never edited.
- **`stw_*` in the ORM.** The 12 tables of `0004` (`stw_programmes`, `stw_objective_library`,
  `stw_programme_expectations`, `stw_programme_assessments`, `stw_sector_material_risks`,
  `stw_evidence_assessments`, `stw_validation_events`, `stw_objective_vote_links`, `stw_selection_reviews`,
  `stw_programme_lifecycle_events`, `stw_client_exceptions`, `stw_report_runs`) are declared in
  `arp/db/postgres_models.py` with the columns, types, nullability, primary keys, foreign keys (with
  `0004`'s names and `ON DELETE`), unique constraints and indexes (with `0004`'s names) that `0004` creates; and all
  59 `ADDED_COLUMNS` of `0004` are declared on their existing models (`stw_*` and `vote_*`; generated columns as
  `Computed(…, persisted=True)`). CHECKs, triggers, views and server defaults stay in `0004` only. No revision is added. This supersedes decision D1 of the
  StewardIQ voice schema spec ("none of this is declared on the shared ORM `Base`"); the `0004` file is left
  unchanged (AC-36).
- **`postgres_schema.py` deleted.** What callers still need moves:
  - `arp/db/company_rekey.py`: `rekey_company_ids`, `unmatched_company_rows`, `_REKEYED` and `_REKEY_ARGS`,
    unchanged. `arp db init-postgres` calls it from there.
  - `arp/db/schema_check.py`: `schema_gaps(dsn) -> (missing_tables, missing_columns, revision, head)` and
    `schema_report(dsn)`, comparing the database with the ORM (tables, columns, the two drift kinds of today) and
    the Alembic revision with the script head (`arp.db.migrations`). Recorded steps are gone from both.
  - `arp/db/postgres.py::ensure_schema` is removed; its callers call `arp.db.migrations.upgrade_head(dsn)`.
- **CLI.** `arp db init-postgres` = `upgrade_head`, then `rekey_company_ids`, then prints exactly two lines:
  `Postgres schema ready at <masked dsn>.` and `  Alembic revision: <revision>`. `arp db
  check-postgres` prints exactly these lines, in this order (`<rev>` is the recorded revision or `none`, `<head>`
  the script head; a list is comma-separated or `none`):
  ```
  Postgres schema at <masked dsn>:
    pgvector extension: present|MISSING
    alembic revision: <rev> (head <head>)
    missing tables: <list>
    missing columns: <list>
    drift: <note>                                    (one line per drift note, as today)
    rows without a company: <table>=<n> (matched by `arp db init-postgres` once the company exists)   (one per table, as today)
  ```
  then `Current -- the database is at the Alembic head and has every table and column the models define.` and exit
  0, or `NOT current -- run \`arp db init-postgres\` to apply what's missing.` on stderr and exit 1. Current means:
  pgvector present, revision = head, no missing table, no missing column. The startup check stays as lenient as
  today: `require_cutover` refuses only when a table or column is missing or the revision is `none`, not when the
  revision differs from head. The `applied schema steps` and
  `pending schema steps` lines go. `arp.db.session.require_cutover` uses the new `schema_gaps`; its message is
  `Not cut over to Postgres: the database schema is not current (alembic revision: <rev> (head <head>), missing
  tables: <list>, missing columns: <list>). Run \`arp db init-postgres\` (docs/INSTALLATION.md); set
  ARP_SKIP_CUTOVER_CHECK=1 to start anyway.`
- **0001 refusal message** (AC-30): `0001_baseline: this database already has ARP tables but no Alembic revision.
  Build a fresh database with \`arp db init-postgres\`, or run \`arp db stamp-head\` if it already has the
  current schema.`
- **Supersedes** these earlier rows (their hidden or repo tests are retired or rewritten in the same change):
  stewardiq-slicing AC-5; stewardiq-voice-schema AC-4 and AC-29; ci-hardening-hygiene AC-34 and AC-35;
  theme-radar-signal-store AC-41; embeddings-and-reranker AC-8.
- **Tests.** Every test that imports `arp.db.postgres_schema` or calls `arp.db.postgres.ensure_schema` moves to
  `upgrade_head`, `arp.db.schema_check` or `arp.db.company_rekey` (25 files on `main`, among them
  `test_alembic_pg.py`, `test_security_cli_ssrf.py`, `test_stewardship_vote_intake.py`,
  `test_embed_rerank_models.py`, `test_stewardiq_slicing_guards.py`, `test_semantic_layer.py`,
  `test_stewardship_tables.py`, `test_exiobase_migrate.py`, the `test_publish_*_pg.py` files). The tests of the recorded-step machinery and of pre-Alembic upgrades
  (`tests/test_postgres_schema.py`, the legacy-rename and step tests in `tests/db/test_schema.py`,
  `test_alembic_upgrade_from_unversioned_and_fresh_database`'s unversioned half, the `SCHEMA_STEPS` patch in
  `tests/db/test_runs.py`) test removed behaviour and are deleted or rewritten to the new path; the PR lists each
  one and carries `tests-weakened-ok`. Test databases are built with `upgrade_head` instead of `ensure_schema`
  (`tests/conftest.py`, `tests/postgres_helpers.py`); where a helper today calls `ensure_schema` to put back tables
  a downgrade test dropped (`tests/postgres_helpers.py`), it drops and recreates the test database and runs
  `upgrade_head` again.
- **Docs.** `README.md`, `docs/INSTALLATION.md`, `docs/DEPLOY_WITH_DOCKER.md`, `backend/.env.example`: the
  "database created before Alembic" wording goes; `init-postgres` stays the documented first-run command.
- **Not changed.** Revisions `0002` to `0015` (no byte changes), `arp db upgrade` / `current` / `stamp-head`,
  `arp/risk_view/facts_import.py::ensure_schema` (a different function).

## Slices

| # | What | Risk | Size | Rows |
|---|------|------|------|------|
| 1 | Schedules in `app_documents`, worker polls | normal | S | AC-1 to AC-11, AC-19, AC-23, AC-24 |
| 2 | Argus flows in `app_documents` | normal | S | AC-12 to AC-22 |
| 3 | Portfolio side records + `portfolio_events` / `holdings_revisions` tables + import | high | M | AC-38 to AC-62 (with b/c rows; AC-51 retired) |
| 4 | ~~`holdings_revisions` table + import~~ merged into slice 3 | | | |
| 5 | Freeze 0001, `stw_*` in ORM, delete `postgres_schema.py` | high | M | AC-25 to AC-37 (with b rows) |

Slices 1 and 2 are independent and can be built in parallel.

## Acceptance

Rows marked `holdout` drive the app started by `backend/scripts/e2e_stack.sh up` (database `arp_test`, default
state dirs under `backend/`). "No row for K" means no `app_documents` row with that namespace and `doc_key`; a test
may delete such a row first.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | No row `schedules`/`calibration-agent-schedule`, no `<calibration_agent_state_dir>/schedule.json` | `GET /api/calibration/schedule` | 200, body `{"enabled": false, "interval_hours": 24.0, "last_run_id": null}` | holdout |
| AC-2 | No row `schedules`/`calibration-agent-schedule` | `PUT /api/calibration/schedule` with `{"enabled": true, "interval_hours": 6}`, then `GET /api/calibration/schedule` | the `GET` body has `enabled: true` and `interval_hours: 6.0` | holdout |
| AC-3 | The state after AC-2 | the `app_documents` table is queried | exactly one row with `namespace = 'schedules'` and `doc_key = 'calibration-agent-schedule'`, payload `enabled: true`, `interval_hours: 6.0` | holdout |
| AC-4 | A row written as in AC-2 | a new calibration scheduler built with an empty, different `state_dir` and the same database calls `load_config()` | returns `enabled: true`, `interval_hours: 6.0` | unit |
| AC-5 | No row `schedules`/`discovery-schedule`; `backend/.discovery_state/schedule.json` = `{"enabled": false, "interval_hours": 12}` | `GET /api/discovery/schedule` | 200, body has `interval_hours: 12.0` | holdout |
| AC-6 | The state after AC-5 | the `app_documents` table is queried | one row `schedules`/`discovery-schedule` with payload `interval_hours: 12.0` | holdout |
| AC-7 | The state after AC-5 | the bytes of `backend/.discovery_state/schedule.json` are compared with the bytes written in AC-5's Given | identical | holdout |
| AC-8 | The calibration scheduler, no row, `schedule.json` = `not json` | `load_config()` | returns `enabled: false`, `interval_hours: 24.0`, raises nothing, and no row `schedules`/`calibration-agent-schedule` exists afterwards | unit |
| AC-9 | A test subclass of `IntervalScheduler` whose `_run` counts its calls, started with `enabled: false`, `interval_hours: 1`, `schedule_poll_seconds = 1` | a second instance on the same store calls `save_config` with `enabled: true`, `interval_hours: 1` | the started instance's `_run` count is 1 within 8 seconds, without `start()` being called again | unit |
| AC-10 | The subclass of AC-9, started with `enabled: true`, `interval_hours: 1`, poll 1 s | its first scheduled run finishes and writes `last_run_id` | the `_run` count is still 1 ten seconds after that run finished | unit |
| AC-11 | The eight schedulers built as the worker builds them, on an empty `schedules` namespace | each one's `save_config` is called with its default config | the namespace has exactly 8 rows with `doc_key`s `calibration-agent-schedule`, `taxonomy-researcher-schedule`, `discovery-schedule`, `publishing-schedule`, `review-analytics-schedule`, `portfolio-monitoring-schedule`, `emerging-themes-schedule`, `emerging-themes-light-scan` | unit |
| AC-12 | Namespace `argus_flows` has no row for the flow about to be created | `POST /api/argus/flows` as an analyst, then `GET /api/argus/flows` | the list contains the returned `flow_id` with `step: 1`, `companies: []`, `run_id: null`, `started_by` = the analyst's user id | holdout |
| AC-13 | The state after AC-12 | the `app_documents` table is queried | one row with `namespace = 'argus_flows'` and `doc_key` = that `flow_id` | holdout |
| AC-14 | A flow created as in AC-12 | the API is restarted with `bash backend/scripts/e2e_stack.sh restart-api` and `ARP_RUNS_DIR` set to a new empty folder, then `GET /api/argus/flows/{flow_id}` | 200, same `flow_id`, `step: 1` | holdout |
| AC-15 | No marker row `argus_flows_import`/`done`; `<runs_dir>/_flows/a1.json` and `b2.json` holding valid `ArgusFlow`s with `flow_id` `a1` (`step: 1`) and `b2` (`step: 2`), no rows for them | the API is restarted (`restart-api`), then `POST /api/argus/flows` as an analyst, then `GET /api/argus/flows` | the list contains `a1` with `step: 1`, `b2` with `step: 2`, and the posted flow | holdout |
| AC-16 | The state after AC-15 | the bytes of `a1.json` and `b2.json` are compared with the bytes written in AC-15's Given | identical, both files still exist | holdout |
| AC-17 | A flow | two `FlowStore.update` calls run at the same time, each appending one different `SkippedUpload` to `skipped_uploads` | after both return, the stored flow's `skipped_uploads` has length 2 and contains both | unit |
| AC-18 | A flow just created by `POST /api/argus/flows` (no companies, no documents) | `DELETE /api/argus/flows/{flow_id}` as an analyst, then `GET /api/argus/flows/{flow_id}` | 204, then 404 | holdout |
| AC-19 | Must not change: the API contract | `cd backend && python scripts/export_openapi.py --check` on the PR build | exits 0 (`frontend/src/api/openapi.json` unchanged) | unit |
| AC-20 | Must not change: the Argus start screen | an analyst opens Argus Start, creates a draft, reloads the page | the draft is still listed and opens on the same step | evaluator |
| AC-21 | `a1` imported as in AC-15 | `DELETE /api/argus/flows/a1` as an analyst, then `restart-api`, then `GET /api/argus/flows/a1` | 404 | holdout |
| AC-22 | No row for `nope` | `FlowStore.update("nope", fn)` | returns None and no `argus_flows` row `nope` exists afterwards | unit |
| AC-23 | `ARP_SCHEDULE_POLL_SECONDS` unset | `Settings()` | `schedule_poll_seconds == 60` | unit |
| AC-24 | `ARP_SCHEDULE_POLL_SECONDS=0` | `Settings()` | raises `ValidationError` | unit |

| AC-38 | No row `portfolio_groups`/the new group | `POST /api/portfolio/groups` as an analyst with `{"name": "G1", "kind": "companies", "members": ["c2", "c1"]}`, then `GET /api/portfolio/groups/{group_id}` | 200, `name: "G1"`, `members: ["c1", "c2"]` | holdout |
| AC-39 | The state after AC-38 | the `app_documents` table is queried | one row `namespace = 'portfolio_groups'`, `doc_key` = that `group_id`, `payload->'versions'` an array of length 1 | holdout |
| AC-40 | The group of AC-38 | `POST /api/portfolio/groups` as an analyst with `{"group_id": <id from AC-38>, "name": "G2", "kind": "companies", "members": ["c2", "c1"]}`, then `GET /api/portfolio/groups/{group_id}` | `name: "G2"`, and the row's `payload->'versions'` has length 2 | holdout |
| AC-41 | No rule `r-ac41` | `POST /api/portfolio/monitoring/rules` with `{"rule_id": "r-ac41", "name": "AC41", "rule_type": "concentration_threshold", "comparator": "gt", "threshold_value": 10}`, then `GET /api/portfolio/monitoring/rules` | the list contains `r-ac41`, and one `app_documents` row `alert_rules`/`r-ac41` exists | holdout |
| AC-42 | The rule of AC-41 with no live alerts | `DELETE /api/portfolio/monitoring/rules/r-ac41`, then `GET /api/portfolio/monitoring/rules` | 204, then the list has no `r-ac41`, and no row `alert_rules`/`r-ac41` exists | holdout |
| AC-43 | No holder `portfolio:h-ac43` | `PUT /api/holdings/holders/portfolio/h-ac43` as an approver with `{"name": "H", "source": "file"}` | 200; one row `holders`/`portfolio:h-ac43`; one new `portfolio_events` row with `stream = 'holdings_audit'` whose payload has `holder_id: "h-ac43"`, `action: "configure"`, `new_source: "file"` | holdout |
| AC-44 | A `PostgresPortfolioStore` on an empty `portfolio_events` table | `append_alert_event("c1", "alert_raised", {"alert_id": "a1"})`, then `append_alert_event("c1", "status_changed", {"alert_id": "a1"})`, then `list_alert_events("c1")` | two dicts, `event_type` `alert_raised` then `status_changed`, each with an `at` string | unit |
| AC-45 | Alert events appended for scopes `c2`, `c1`, `c2` | `list_all_alert_scope_ids()` | `["c1", "c2"]` | unit |
| AC-46 | News items for companies `c1` and `c2` appended | `list_news("c1")` and `list_news()` | one item, then both items in append order | unit |
| AC-46b | Risk flags for companies `c1` and `c2` appended | `list_flags("c1")` and `list_flags()` | one flag, then both flags in append order | unit |
| AC-46c | An empty `portfolio_events` table | `append_governance_event("load_recorded", {"x": 1})` twice, then `list_governance_events()` | two dicts in append order, each with `event_type: "load_recorded"`, `x: 1` and an `at` string | unit |
| AC-47 | A revision `("portfolio", "p1", "2026-10-31", 1)` saved | `save_revision` with the same key | raises `FileExistsError`; `load_revision` returns the first holdings unchanged | unit |
| AC-48 | Revisions 2 and 1 saved for `("portfolio", "p1", "2026-10-31")` | `list_revisions("portfolio", "p1", "2026-10-31")` | `[1, 2]` | unit |
| AC-49 | No marker row `portfolio_import`/`done`; under the API's `portfolios_dir` (`$ARP_PORTFOLIOS_DIR`, else `<repo>/portfolios`): `groups.json` with one group `grp_a49`, `monitoring/rules.json` with one rule `rule_a49`, `holdings/holders.json` with `portfolio:h49`, `holdings/revisions/portfolio/p49/2026-10-31.r1.jsonl` with 1 holding; no rows for any of them | the API is restarted (`restart-api`), then `GET /api/portfolio/groups/grp_a49`, `GET /api/portfolio/monitoring/rules`, `GET /api/holdings/holders` | 200 for the group; the rule list contains `rule_a49`; the holders list contains `h49`; one `holdings_revisions` row for `("portfolio", "p49", "2026-10-31", 1)` exists | holdout |
| AC-49b | The state after AC-49 | the bytes of the four files are compared with the bytes written in AC-49's Given | identical, all four still exist | holdout |
| AC-50 | The state after AC-49 | `arp portfolio import-files` | exits 0 and prints `Already imported.` | holdout |
| AC-50b | An empty database, no marker; under `portfolios_dir` one file of each of the ten kinds, 1 record each except 2 governance lines | `arp portfolio import-files` | exits 0 and prints exactly `  groups: 1 imported`, `  alert_rules: 1 imported`, `  holders: 1 imported`, `  alert: 1 imported`, `  governance: 2 imported`, `  holdings_audit: 1 imported`, `  news: 1 imported`, `  risk_flag: 1 imported`, `  holdings_revisions: 1 imported`, `  observations: 1 imported`, in that order; the marker row `portfolio_import`/`done` exists | unit |
| ~~AC-51~~ | retired 2026-12-06: observations move to Postgres (owner's card tap); replaced by AC-55 to AC-62 | | | |
| AC-52 | Must not change: the portfolio and holdings API contract | `python scripts/export_openapi.py --check` in `backend/`, and `git diff origin/main -- frontend/src/api/openapi.json frontend/src/api/schema.gen.ts` | exits 0, and the diff is empty | unit |
| AC-53 | Must not change: holdings intake. The e2e stack | the evaluator uploads a holdings file for a portfolio in the Holdings screen, then opens Portfolio monitoring | the upload is listed with its as-of date, and the monitoring rules list loads without an error | evaluator |
| AC-54 | The new revision applied to a database at `main`'s head | `alembic downgrade -1`, then `alembic upgrade head` | both exit 0; `portfolio_events` and `holdings_revisions` are absent after the downgrade and present after the upgrade | unit |
| AC-55 | A `PostgresPortfolioStore` over `portfolios_dir = tmp`, empty `portfolio_observations` | `append_observation` for `("c1", "f1")`, then `load_observations("c1", "f1")` | one observation equal to the appended one; one row in `portfolio_observations`; no file under `tmp/datapoints` | unit |
| AC-56 | For `("c1", "f1")` appended in this order: real `observed_at 2026-01-10`, simulated `2026-02-10`, real `2026-03-10` | `latest_observation("c1", "f1", "2026-02-28")`, then with `"2026-12-31"`, then with `None` | the `2026-01-10` one, then the `2026-03-10` one, then the `2026-03-10` one | unit |
| AC-57 | For `("c2", "f1")` only a simulated observation `2026-01-10` | `latest_observation("c2", "f1", "2026-12-31")` | that simulated observation | unit |
| AC-58 | 50 pairs with seeded random mixes of real and simulated observations and dates | `latest_observations(as_of)` for three `as_of` values and `None` | for every pair, equal to `latest_observation(c, f, as_of)`; pairs whose `latest_observation` is None are absent | unit |
| AC-59 | 81,000 pairs with 2 observations each in `portfolio_observations` (CI's Postgres service) | `latest_observations("2026-12-31")`, run 3 times | returns 81,000 entries; the median wall time is at most 2.0 s | unit |
| AC-60 | Pairs `("c2", "f1")`, `("c1", "f2")`, `("c1", "f1")` appended | `list_observation_keys()` | `[("c1", "f1"), ("c1", "f2"), ("c2", "f1")]` | unit |
| AC-61 | No marker row `portfolio_import`/`done`; `datapoints/c61/f61.jsonl` under the API's `portfolios_dir` with 2 valid observation lines; no rows for that pair | the API is restarted (`restart-api`), then `portfolio_observations` is queried for `company_id = 'c61'` | 2 rows, in the file's line order (ascending `id`), and the file's bytes are unchanged | holdout |
| AC-62 | Must not change: the stewardship worklist on the demo pack. The e2e stack with the demo pack imported (`demo_pack.py import`) | the evaluator opens the StewardIQ worklist | it loads, lists the same number of companies as on `main` with the same pack, and the climate columns show values | evaluator |
| AC-62b | A kept house build on the Postgres store (`house_universe()` called once) | `append_observation` for a held company's field, then `house_universe()` | the second call logs one new `House universe built` line and its result shows the new value | unit |
| AC-62c | A source install migrated to the new revision, with observations in `portfolio_observations` | `python scripts/demo_pack.py export` | exits 0, and `portfolio_observations` row count in the source database is unchanged | unit |
| AC-62d | A pack with `simulated_observations: true` whose database is at a revision before the new one | `python scripts/demo_pack.py import` | exits 0, and `portfolio_observations` holds one row per observation of `data/simulated/esg_simulated.csv` that `arp showcase load` writes | unit |
| AC-25 | Two empty databases; one built with `arp db upgrade` on the PR's merge-base with `main` and then `arp db upgrade` on the PR head, one built with `arp db upgrade` on the PR head only | each is dumped with `pg_dump --schema-only --no-owner --no-privileges --exclude-table=public.schema_migrations`, lines starting with `\restrict` or `\unrestrict` removed, and the two files are compared with `diff` | `diff` exits 0 | unit |
| AC-25b | The two databases of AC-25 | `SELECT programme_id, label FROM stw_programmes ORDER BY 1` and `SELECT count(*) FROM fields`, `… FROM field_definitions`, `… FROM data_schemas`, `… FROM data_schema_fields` in each | the results are equal | unit |
| AC-26 | The database of `backend/scripts/e2e_stack.sh up` | `arp db check-postgres` | exits 0, prints `  missing tables: none` and `  missing columns: none`, and its last line is `Current -- the database is at the Alembic head and has every table and column the models define.` | holdout |
| AC-27 | A database built with `arp db upgrade`, then `ALTER TABLE runs DROP COLUMN status` | `arp db check-postgres` | exits 1 and prints `  missing columns: runs.status` | unit |
| AC-28 | A database built with `arp db upgrade`, then `UPDATE alembic_version SET version_num = '0014_classification_backbone'` | `arp db check-postgres` | exits 1 and prints `  alembic revision: 0014_classification_backbone (head <head>)`, `<head>` being the PR's script head | unit |
| AC-28b | A database built with `arp db upgrade`, then `DROP TABLE alembic_version` | `arp db check-postgres` | exits 1 and prints `  alembic revision: none (head <head>)` | unit |
| AC-29 | The database of AC-27 (`runs.status` dropped), `ARP_SKIP_CUTOVER_CHECK` unset | `arp runs list` | exits non-zero; the error is `Not cut over to Postgres: the database schema is not current (alembic revision: <head> (head <head>), missing tables: none, missing columns: runs.status). Run \`arp db init-postgres\` (docs/INSTALLATION.md); set ARP_SKIP_CUTOVER_CHECK=1 to start anyway.` | unit |
| AC-29b | The database of AC-28 (revision one behind head, nothing missing), `ARP_SKIP_CUTOVER_CHECK` unset | `arp runs list` | does not fail with `Not cut over to Postgres` | unit |
| AC-30 | A database with table `runs` and no `alembic_version` table | `arp db upgrade` | exits non-zero and the error contains the full 0001 refusal message of Slice 5 | unit |
| AC-30b | The database of AC-30 | its table names are listed before and after `arp db upgrade` | the lists are equal | unit |
| AC-31 | A new database created with `CREATE DATABASE` on the e2e stack's Postgres server, `ARP_POSTGRES_DSN` pointing at it | `arp db init-postgres` | exits 0, its last line is `  Alembic revision: <head>` | holdout |
| AC-32 | The PR build | `python -c "import arp.db.postgres_schema"` in `backend/` | fails with `ModuleNotFoundError` | unit |
| AC-33 | The PR build | the names in `arp.db.postgres_models.Base.metadata.tables` are listed | the 12 `stw_*` names of `0004` are all present | unit |
| AC-34 | A database built with `arp db upgrade` | `arp db check-postgres` | prints no line starting `  drift: stw_` | unit |
| AC-34b | A database built with `arp db upgrade` | `alembic.autogenerate.compare_metadata` with `Base.metadata` (as `migrations/env.py` configures it); every diff entry, nested lists flattened, kept when its table name (`entry[2]` for column ops, `.table.name` or `.name` for index, constraint and table ops) starts with `stw_` | the kept list is empty | unit |
| AC-34c | A database built with `arp db upgrade` | `arp db check-postgres` | prints no line starting `  drift: vote_` | unit |
| AC-35 | Must not change: rekey on init. A database built with `arp db upgrade`; company C in `companies` with an active `company_identifiers` row `scheme = 'ISIN'`, `value = 'XS0000000001'` (as `tests/db/test_rekey.py` sets it up); a `holdings` row with that `isin` and `company_id` NULL | `arp db init-postgres` | that `holdings` row's `company_id` is C's id | unit |
| AC-36 | Must not change: later revisions | `git diff --name-only <merge-base>..HEAD -- backend/migrations/versions/` | exactly two lines: `backend/migrations/versions/0001_baseline.py` and `backend/migrations/versions/0001_baseline.sql` | unit |
| AC-37 | Must not change: `arp db current`. The database of AC-26 | `arp db current` | prints the PR's script head revision | unit |

Must not change: every schedule and flow route keeps its path, request and response models (AC-1, AC-18, AC-19,
AC-20).
