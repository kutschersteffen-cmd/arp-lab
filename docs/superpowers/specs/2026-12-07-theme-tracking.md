# Theme tracking: one theme definition feeds the text search and the company search

Status: Draft, waiting for the owner's approval (three spec-critic passes, all findings resolved)
Slug: `theme-tracking`
Risk: `risk:normal` for every slice (no new table, no Alembic revision: tracking lives in `app_documents`).
Size: M as a feature, delivered as four slices of size S (see `## Slices`).
Plan: https://claude.ai/artifact/8UTtteqmoCg2SZEdz5DRfw (owner's choices on 2026-12-07: build the tracking first,
start with about 20 reviewed theme definitions, regulatory/political/technology drivers come afterwards in their own
spec).
Basis: the owner's comparison with Robeco's Dynamic Theme Machine (2026-12-07). Robeco follows a mostly fixed list of
about 100 themes and measures in texts how each develops and which companies belong to it. The owner's rule
(17:04 Berlin): the basis is a clear definition of a theme and its activities, and that definition is the input to the
news search and, at the same time, to the company search.

## Decisions for the owner

1. **Which definition is tracked.** Default taken: the latest *ratified* version of the taxonomy a catalog candidate
   was drafted into. A theme is tracked only after someone marks it (`arp theme-catalog track`), and only while it has a
   ratified version. Drafts are never tracked.
2. **When a text counts for an activity.** Default taken: the rule the revenue-share resolver already uses for
   segments (`activity_match` in `arp/research/keywords.py`): one of the activity's `seed_keywords`
   occurs as whole words and none of its `exclusion_keywords` does. No model and no embeddings decide a match, so a
   match can always be explained by the keyword that made it.
3. **Which texts.** Default taken: every item in the signal store (`signal_items`) whose `item_at` falls in the ISO week,
   not only the radar run's capped sample. The radar's sources additionally search for the tracked definitions'
   keywords (slice 2).
4. **Company roles.** Default taken: the radar's `classify_company_role`, one call per theme-company pair, at most
   `theme_tracking_max_role_calls` (default `100`) per tracking run, most mentioned pairs first.

## Why

The catalog lists 193 themes but measures none. The radar measures texts but invents its themes anew in every scan and
searches with five generic phrases (`_DEFAULT_QUERY_TERMS`: "strategic partnership", "capacity expansion", …), so it
cannot say how a theme we know is developing. Taxonomies already hold what a definition needs (activities with in- and
out-of-scope text, seed, contextual and exclusion keywords, core sectors), and the company search (theme runs, Argus)
already uses them. This spec makes the same definition drive the text search and the measurement, and joins the
results with the company search.

## What the user can do afterwards

1. Mark a catalog theme with a ratified definition as tracked, and unmark it.
2. After every full radar run (`execute_emerging_themes_run`; light scans do not track), see for each tracked theme and each of its activities how many of the week's texts match,
   the share of all texts, and a trend flag (`new`, `accelerating`, `rising`, `steady`, `cooling`), with up to six
   weeks of history.
3. Run the tracking by hand for any ISO week the signal store holds.
4. Let the radar's news and filing searches ask for the tracked definitions' keywords.
5. See per theme which companies the texts name, with a role, quoted evidence, and whether the company search (the
   theme run of that definition) included the company too.
6. See per company, in its ledger, the tracked themes it appears in.
7. Promote a radar candidate and find it in the catalog straight away.

## What exists today (`origin/main` `504744c`)

- Catalog: `arp/domains/rd_lab/theme_catalog.py`, namespace `theme_catalog` in `app_documents`, record fields as in
  spec `theme-catalog` (`candidate_id`, `name`, `status`, `taxonomy_id`, …), `normalise`, `load_records`, `import_rows`,
  `list_lines`; CLI `arp theme-catalog`; API `GET /api/theme-catalog`; page `#/taxonomy/catalog`
  (`frontend/src/components/ThemeCatalogView.tsx`).
- Taxonomies: `TaxonomyStore` (`arp/storage/taxonomy_store.py`) with `get`, `list_versions`, `ratify`; `Taxonomy.status`
  is `draft` or `ratified`; `ThemeDefinition.activities` are `ActivityDefinition`s (`arp/schemas/thematic.py`) with
  `activity_id`, `name`, `seed_keywords`, `contextual_keywords`, `exclusion_keywords`.
- `kw_match(keyword, text)` and `activity_match(activity, text)` in `arp/research/keywords.py` (moved there from the revenue-exposure resolver in slice 1, as public names).
- Signal store: `SignalStore(dsn)` (`arp/emerging_themes/signal_store.py`) with `add_items(list[RawMention])` and
  `read_items(since=, until=)` returning `SignalItem`s (`content_hash`, `source` (a `MentionSourceType`), `title`,
  `text`, `url`, `raw_entity_names`, `published_at`, `item_at`) and `source_type` (a `SignalSourceType`: `news`,
  `filings`, `regulators`, `research`, `jobs`). `MentionSourceType` values are `gdelt`, `edgar_fts`, `regulatory_rss`.
- Radar: `execute_emerging_themes_run` (`arp/emerging_themes/pipeline.py`) with `current_period()` (ISO week key
  `2026-W49`); sources from `default_sources(settings)` in `arp/emerging_themes/scheduler.py`:
  `EdgarFullTextSearchSource(user_agent, query_terms=None, …)` and `GdeltSource(query_terms=None, max_records=…)` fall
  back to their `_DEFAULT_QUERY_TERMS` when `query_terms` is None.
- Radar trend constants in `arp/emerging_themes/radar.py`: `BASELINE_SCANS = 4`, `SD_FLOOR = 0.01`,
  `ACCELERATING_AT = 8.0`, `RISING_AT = 3.0`, `COOLING_Z = -1.0`, `HISTORY_SCANS = 6`, flag order
  `accelerating, rising, new, steady, cooling`.
- `classify_company_role(company, company_tags, theme_name, theme_description, llm)`
  (`arp/emerging_themes/company_role.py`) reads `claim` and `quote` of the `ExtractedTag`s it gets and returns
  `(CompanyRoleAssessment, LLMUsage)` (`role`, `rationale`) or `None`.
- Company search results: a `theme` run (`runs.run_type = 'theme'`, `runs.params.taxonomy_id`) writes `run_results`
  rows with `company_id` (company UUID) and `result.company_matches`, a list of `CompanyMatch` with `verdict`
  `include`, `exclude` or `uncertain`.
- `resolve_ref(session, "UNIVERSE:<id>")` / `"TICKER:<t>"` (`arp/db/company_view.py`) map a universe company to its UUID.
  `load_company_universe(path)` (`arp/universe.py`) reads a universe file into `CompanyRef`s.
- Company Ledger tab `activities` (`_activities` in `arp/db/company_ledger.py`, `ActivitiesContent`, `LedgerTabs.tsx`,
  label "Activities & themes").
- `promote_candidate` (`arp/emerging_themes/pipeline.py`), called only by
  `POST /api/emerging-themes/runs/{run_id}/candidates/{theme_id}/promote` (body `{"reason": ...}`); its activities come
  from one model call with output model `_SynthesizedActivityDraftList`.
- `ARP_STANDINS_DIR` (`arp/standins.py`) answers model calls from `model/<OutputModel>.json`.

## Goals

- G1: a tracked set of catalog themes, each tied to the latest ratified version of its taxonomy.
- G2: per tracked theme, activity and ISO week: matching texts, share, source mix, evidence; across weeks a trend flag
  computed exactly like the radar's.
- G3: tracking runs after every radar scan and by hand for any week; a rerun of a week replaces it.
- G4: the radar's EDGAR and GDELT searches ask for the tracked definitions' keywords as well as their defaults.
- G5: companies named in matching texts, with role, evidence and whether the theme run of that taxonomy included them.
- G6: an API, the catalog page and the Company Ledger show the results.
- G7: a promoted radar candidate becomes a `drafted` catalog candidate.

## Non-goals

- No sentiment, stock score, optimizer, portfolio or backtest.
- No new sources (transcripts need a licence first).
- No drivers (regulatory, political, technology changes): the plan's building block 2, its own spec later.
- No drafting, reviewing or ratifying of definitions in this spec: that stays `arp theme-catalog draft` and
  `arp taxonomy ratify`. Choosing and ratifying the 20 start themes is work done with these commands after slice 1.
- No change to the radar's clusters, flags, candidates or page; no embeddings or model call for matching.
- No new table or Alembic revision; no editing of tracked data in the UI.

## Anti-goals (must stay true)

- A tracking or query-building error never fails or changes the radar run.
- With no tracked theme, the radar's sources search exactly their default terms, as today.
- `GET /api/emerging-themes/radar`, `GET /api/theme-catalog` (apart from the new `tracked` field) and the ledger's other
  content answer as today.

## Design

Code: `arp/domains/rd_lab/theme_tracking.py`, re-exported from `arp/domains/rd_lab/public.py`; CLI
`arp/cli/theme_tracking.py` as `arp theme-tracking`; router `arp/api/routers/theme_tracking.py`. The radar pipeline is
a legacy package and may not import a domain, so the live step (slice 1) and the query terms (slice 2) reach it through
hooks in `arp.platform.hooks` registered in `runtime/container.py::wire()`, like `register_extraction_runner`.
`kw_match` and `activity_match` move unchanged, as public names (no leading underscore), to `arp/research/keywords.py`; the resolver and
`arp/domains/rd_lab/theme_tracking.py` import them from there.

### Settings (`arp/config.py`)

| Setting | Default | Meaning |
|---------|---------|---------|
| `theme_tracking_enabled` | `true` | track after every full radar run |
| `theme_tracking_query_terms_per_activity` | `2` | seed keywords per activity added to the radar's searches; `0` adds none |
| `theme_tracking_max_query_terms` | `40` | cap on the extra terms after deduplication |
| `theme_tracking_max_role_calls` | `100` | role calls per tracked week (a live run tracks two weeks, so at most twice this); `0` means none |

### Tracked set (slice 1)

Catalog records get `tracked: bool` (missing = false). `arp theme-catalog track <candidate_id>`: errors, exit 1, nothing
written, in this order: `unknown candidate <id>`, `not drafted` (status is not `drafted`), `no ratified version of
<taxonomy_id>` (no version of the record's taxonomy has status `ratified`). Else sets `tracked` true and prints
`tracking <candidate_id> with <taxonomy_id> v<n> (<k> activities)` (`n` = highest ratified version). `untrack
<candidate_id>`: `unknown candidate <id>` as above; else sets false and prints `stopped tracking <candidate_id>`.
`arp theme-catalog list` adds ` [tracked]` at the end of a tracked candidate's line. `GET /api/theme-catalog` records
carry `tracked`.

The *definition* of a tracked theme = its taxonomy's highest ratified version at the time a week is tracked.

### Tracking one week (slice 1)

Input: the tracked themes with their definitions; the signal store's items with `item_at` in
`[Monday 00:00 UTC, next Monday 00:00 UTC)` of the ISO week; a universe (slice 3; none in slices 1–2).

1. Item text = `title` + `"\n"` + `text`. An item matches an activity when `activity_match(activity, item text)` is
   true. An item matches a theme when it matches at least one of its activities.
2. Per theme: `mention_count` = matching items; `total_mentions` = all items of the week; `share = mention_count /
   total_mentions`; `source_counts` = matching items per `item.source_type`. Per activity of the theme:
   `activity_id`, `name`, `mention_count`, `share` the same way.
3. Evidence per theme: up to 5 matching items ordered by `published_at` descending (none last), then `content_hash`,
   each `{content_hash, title, url, published_at, activity_id, keyword, snippet}`: `activity_id` and `keyword` = the
   first activity (definition order) and its first seed keyword (keyword order) that match; `snippet` = the sentence
   of the item text holding that keyword's first occurrence: sentences end after `.`, `!` or `?` followed by a space,
   or at a line break; the end mark is kept, the following space or line break is not; the result is stripped and, if
   longer than 300 characters, cut to its first 300.
4. Stored with `JsonDocumentRepo(dsn, "theme_tracking")`, key = the week key, one document: `{period, tracked_at,
   total_mentions, themes: [{candidate_id, name, taxonomy_id, taxonomy_version, mention_count, share, source_counts,
   activities, evidence, companies}]}`, every tracked theme included (also with `mention_count` 0), sorted by
   `candidate_id`; `companies` is `[]` until slice 3. A second tracking of the same week replaces the document.

`arp theme-tracking run [--period <YYYY-Www>] [--universe <file>]`: period defaults to `current_period()`. Errors,
exit 1, nothing written, in this order: `bad period` (not `^\d{4}-W\d{2}$` or not a real ISO week), `no tracked
themes`, `no texts in <period>`. Success, exit 0: `tracked <period>: <k> of <c> themes matched in <n> texts` (`k` themes
with `mention_count > 0`, `c` tracked themes, `n` = `total_mentions`).

Live: at every return of `execute_emerging_themes_run` after ingest (including the early returns for no mentions or too
few tags) for a run that had a signal store, when `theme_tracking_enabled` is true,
the hook tracks the run's period and the ISO week before it, with the run's companies (slice 3); a week with no texts
is skipped. No tracked theme means nothing is written. Any exception in the hook is logged and swallowed.

### Trend (slice 1)

Periods = the stored documents' keys, sorted; `shown` = the last `HISTORY_SCANS`. For a theme (or activity) at period
index `i`: `share(p)` its stored share, `0` when the document lacks it. `baseline` = the shares at the up to
`BASELINE_SCANS` periods before `i`. With no baseline: `burst = z = mean = 0`. Else `mean` = their mean,
`z = (share(p_i) − mean) / max(pstdev(baseline), SD_FLOOR)`; for a theme `h` = the entropy of its `source_counts` at
`p_i` divided by `ln 5` (`0` with no mentions), for an activity `h = 0`; `burst = max(0, z) · (1 + h) ·
ln(1 + mention_count)`. Flag at the latest period: `new` when the first stored period with `mention_count > 0` is the
latest; else `accelerating` when `burst >= ACCELERATING_AT`; else `rising` when `burst >= RISING_AT`; else `cooling`
when `z <= COOLING_Z`; else `steady`. A theme with `mention_count` 0 in every shown period has flag `quiet`. Output
numbers are rounded to 4 decimals.

`arp theme-tracking list`: no document → exit 1 `no tracking`. Else one line per theme in API order (below):
`<flag>  <share of the latest period as percent, 1 decimal>%  <name>  (<mention_count> texts, <company count>
companies)`; last line `<t> themes over <p> weeks` (`p` = stored documents).

### Query terms from the definitions (slice 2)

`default_sources(settings)` (used by full runs and light scans alike, so both fetch the extra terms into the signal
store) asks a hook for extra terms: for each tracked theme's definition, for each activity, the first
`theme_tracking_query_terms_per_activity` of its `seed_keywords`. Terms are deduplicated case-insensitively (first
spelling kept), in catalog list order of the themes (normalised name, then `candidate_id`, as `sort_key`) then
definition order, then cut to the first
`theme_tracking_max_query_terms`. With at least one term,
`EdgarFullTextSearchSource` and `GdeltSource` get `query_terms` = their `_DEFAULT_QUERY_TERMS` followed by these terms;
with none, `query_terms` stays None. `RegulatoryRssSource` is unchanged. A hook error is logged and the sources get
None. `arp theme-tracking terms` prints one term per line, then `<n> terms`.

### Companies, roles and the company search (slice 3)

1. Universe: the run's companies (live) or `--universe` (CLI); without one, `companies` stays `[]`.
2. A company is named in an item when one of the item's `raw_entity_names` resolves to it with
   `resolve_mention_companies`, or when its `name` normalised with `normalise` (at least 4 characters) occurs as whole
   words in the normalised item text.
3. Per theme, companies named in its matching items: `{company_id, company_uuid, name, mention_count, role,
   role_rationale, in_company_search, evidence}`; `company_uuid` = `resolve_ref` of `UNIVERSE:<company_id>`, else of
   `TICKER:<ticker>` when the company has one, else null; `evidence` = up to 3 of the theme's matching items naming it,
   same order and fields as theme evidence. Sorted by `mention_count` descending, then `name`.
4. `in_company_search` = true when the company has a `company_uuid` and the latest (by `runs.created_at`, ties by
   `run_id`) `theme` run with status `completed` whose `params.taxonomy_id` is the theme's taxonomy has a `run_results` row for that UUID with at least one
   `company_matches` entry of verdict `include`; else false.
5. Roles: pairs ordered by `mention_count` descending, then theme name, then `company_id`; the first
   `theme_tracking_max_role_calls` get one `classify_company_role` call with the tracked definition's `theme.name` and `theme.description` and one
   `ExtractedTag` per evidence item (`mention_id` = `content_hash`, `label` = theme name, `claim` = `quote` = `snippet`).
   The result sets `role` and `role_rationale`; `None` or an exception leaves both null.

### API (slice 3; every endpoint needs an authenticated user, else 401)

- Listed themes = the catalog candidates with `tracked` true now; a theme untracked since leaves the API, the pages and
  the ledger, its stored weeks stay.
- `GET /api/theme-tracking` → `{"periods": shown, "themes": [{candidate_id, name, taxonomy_id, flag, share,
  baseline_share, burst, mention_count, company_count, activities: [{activity_id, name, flag, share, mention_count}],
  history: [{period, mention_count, share}] one per shown period}]}`; values of the latest period (0 when absent);
  `baseline_share` = `mean`. Sorted by flag order `accelerating, rising, new, steady, cooling, quiet`, then `burst`
  descending, then `candidate_id`. No document → `{"periods": [], "themes": []}`.
- `GET /api/theme-tracking/themes/{candidate_id}` → `{candidate_id, name, flag, period, activities, companies,
  evidence}`; `activities` as in `GET /api/theme-tracking` (with `flag`); `companies` and `evidence` from the latest period in which the theme has `mention_count > 0`. A theme with none, or not tracked →
  404 `{"detail": "Theme not tracked"}`.
- Ledger: `ActivitiesContent` gets `tracked_themes` (default `[]`). `arp/db/company_ledger.py` may not import a domain,
  so the router `GET /api/companies/{ref}/ledger` fills it for `tab=activities` from `arp.domains.rd_lab.public`: [{candidate_id, name, flag, period, mention_count, role,
  role_rationale, in_company_search, evidence}]`: per theme of `GET /api/theme-tracking`, the latest period whose
  document has a company entry with this company's UUID, values from that entry. Sorted by flag order, then `name`.

### Promotion into the catalog (slice 3)

After the promote endpoint succeeds, the router writes the catalog row: name = `theme_name`, description =
`description`, source `arp-radar`, url empty, matched as `import` matches. A new or matched `candidate`/`failed`
candidate becomes `drafted` with the promoted `taxonomy_id`; a matched `drafted` candidate keeps its own. When the request has a `taxonomy_id` (a new version of an existing taxonomy), no catalog row is written. A catalog
error is logged; the promotion answers as today.

### Pages (slice 4)

- `#/taxonomy/catalog`: columns after Status: `Tracked` (`yes` or empty), `Trend` (flag, `—` when not tracked), `Share`
  (latest share, percent, 1 decimal, `—` when not tracked), `Companies` (latest count, `—` when not tracked). A tracked candidate without stored weeks shows Tracked `yes` and `—`
  in Trend, Share and Companies. A tracked
  row has a `Details` button that expands below it: one line per activity (name, flag, share), the companies (name, a
  link to `#/companies/<company_uuid>` when set, role or `no role`, `also in company search` when
  `in_company_search`), and the evidence (title linked to `url`, matched keyword, snippet).
- Company Ledger, "Activities & themes": a section `Tracked themes` after the existing content, one row per
  `tracked_themes` entry (name, flag, role or `no role`, `also in company search` when true, texts, week) with its
  evidence titles linked to their urls; `No tracked themes yet.` when empty.

## Slices

| Slice | Content | Rows | Risk |
|-------|---------|------|------|
| 1 | Settings, `track`/`untrack`, tracking per week, trend, `run`, `list`, live hook, keyword helpers moved | AC-1..AC-18, AC-21, AC-22 (with AC-1b, AC-5b, AC-21b, AC-21c), AC-42d, AC-49, AC-49b, AC-51 | normal |
| 2 | Query terms from definitions, `terms` | AC-23..AC-27, AC-50 | normal |
| 3 | Companies, roles, company-search link, API, ledger content, promotion into catalog | AC-19, AC-20, AC-28..AC-42 (with AC-41b, AC-42b, AC-42c, AC-42e, AC-42f), AC-48, AC-52, AC-53 | normal |
| 4 | Catalog page, ledger section | AC-43..AC-47 | normal |

## Acceptance

Fixtures. "Taxonomy E" = a taxonomy named `Electrolysers` with activities `a1` (`Electrolyser manufacturing`, seed
keywords `electrolyser`, `electrolyzer`, exclusion `chlor-alkali`) and `a2` (`Green hydrogen production`, seed
`green hydrogen`), version 1 ratified. "Taxonomy S" = `Solar PV`, activity `s1` (seed `solar module`), version 1
ratified. "Catalog C" = candidates `Electrolysers` (`drafted`, taxonomy E, tracked) and `Solar PV` (`drafted`, taxonomy
S, tracked) and `Water` (`candidate`). "Week W" = `2026-W49` (2026-11-30 to 2026-12-06). "Items I" = `RawMention`s added with
`SignalStore.add_items`, all `published_at` `2026-12-02T09:00:00Z`, `text` `""`, `url` `https://example.test/i<n>`, titles:
i1 (`gdelt`) `Acme opens electrolyser plant`, i2 (`gdelt`) `Beta signs green hydrogen offtake`, i3 (`edgar_fts`) `Acme
8-K: solar module supply`, i4 (`gdelt`) `Electrolyzer used in chlor-alkali plant`, i5 (`gdelt`) `Quarterly results`.
`gdelt` items get `source_type` `news`, `edgar_fts` items `filings`. "Universe U" = `ACME` (name `Acme`, ticker `ACM`) and `BETA`
(name `Beta`). Unless a row says otherwise `ARP_THEME_TRACKING_MAX_ROLE_CALLS=0`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | taxonomy E ratified v1; candidate `Electrolysers` `drafted` with taxonomy E | `arp theme-catalog track <id>` | exit 0; prints `tracking <id> with <E id> v1 (2 activities)` | holdout |
| AC-1b | AC-1 done | `arp theme-catalog list` | the `Electrolysers` line ends ` [tracked]` | holdout |
| AC-2 | candidate `Water` (`candidate`) | `track <Water id>` | exit 1; prints `not drafted` | holdout |
| AC-3 | drafted candidate whose taxonomy has only a draft v1 | `track <id>` | exit 1; prints `no ratified version of <taxonomy id>` | holdout |
| AC-4 | any catalog | `track tc_000000000000` | exit 1; prints `unknown candidate tc_000000000000` | holdout |
| AC-5 | AC-1 done | `untrack <id>` | exit 0; prints `stopped tracking <id>` | holdout |
| AC-5b | AC-5 done | `list` | the `Electrolysers` line does not end ` [tracked]` | holdout |
| AC-6 | taxonomy E with ratified v1 and draft v2 | `track` | prints `… v1 (2 activities)` | holdout |
| AC-7 | catalog C, items I | `arp theme-tracking run --period 2026-W49` | exit 0; prints `tracked 2026-W49: 2 of 2 themes matched in 5 texts` | holdout |
| AC-8 | AC-7 done | read `app_documents` `theme_tracking` key `2026-W49` | `total_mentions` 5; `Electrolysers` `mention_count` 2, `share` 0.4; `Solar PV` `mention_count` 1, `share` 0.2; no entry for `Water` | holdout |
| AC-9 | AC-7 done | same document | `Electrolysers` activities: `a1` `mention_count` 1 (i1; i4 excluded by `chlor-alkali`), `a2` `mention_count` 1 (i2) | holdout |
| AC-10 | AC-7 done | same document | `Electrolysers` `source_counts` `{"news": 2}`; `Solar PV` `{"filings": 1}` | holdout |
| AC-11 | AC-7 done | same document | `Electrolysers` evidence has 2 entries; the i1 entry has `activity_id` `a1`, `keyword` `electrolyser`, `snippet` `Acme opens electrolyser plant` | holdout |
| AC-12 | AC-7 done, then i6 (`gdelt`, `Gamma builds electrolyser line`, same week) added | `run --period 2026-W49` again | prints `tracked 2026-W49: 2 of 2 themes matched in 6 texts`; the namespace has one document for `2026-W49`, in it `Electrolysers` `mention_count` 3 | holdout |
| AC-13 | any | `run --period 2026-W54` | exit 1; prints `bad period` | holdout |
| AC-14 | no tracked theme, items I | `run --period 2026-W49` | exit 1; prints `no tracked themes`; namespace `theme_tracking` empty | holdout |
| AC-15 | catalog C, no items in `2026-W48` | `run --period 2026-W48` | exit 1; prints `no texts in 2026-W48` | holdout |
| AC-16 | AC-7 done | `arp theme-tracking list` | 3 lines: `new  40.0%  Electrolysers  (2 texts, 0 companies)` and `new  20.0%  Solar PV  (1 texts, 0 companies)` in ascending `candidate_id` order (whichever id sorts first; both `new`, burst 0), then `2 themes over 1 weeks` | holdout |
| AC-17 | no tracking document | `list` | exit 1; prints `no tracking` | holdout |
| AC-18 | AC-7 done, then items in `2026-W50`: 4 news items, none matching | `run --period 2026-W50`, then `list` | a line `cooling  0.0%  Electrolysers  (0 texts, 0 companies)`; last line `2 themes over 2 weeks` | holdout |
| AC-19 | catalog C; documents `2026-W45`..`2026-W49`; in W45–W48 `Electrolysers` has `mention_count` 2, `share` 0.1, `source_counts` `{"news": 2}`; in W49 `mention_count` 8, `share` 0.5, `{"news": 8}` | `GET /api/theme-tracking` | `Electrolysers` `flag` `accelerating`, `baseline_share` 0.1, `burst` 87.8890 | holdout |
| AC-20 | documents for 7 weeks, `Solar PV` matched only in the first | `GET /api/theme-tracking` | `periods` = the last 6 keys; `Solar PV` `flag` `quiet` | holdout |
| AC-21 | catalog C; items I; clock frozen at `2026-12-03T12:00:00Z`; a radar run through `execute_emerging_themes_run` with a signal store, `theme_tracking_enabled` true | the run finishes | status `completed`; a document for `2026-W49` with `Electrolysers` `mention_count` 2 | unit |
| AC-21b | as AC-21 | the run finishes | no document for `2026-W48` (no texts that week) | unit |
| AC-21c | as AC-21 with `ARP_THEME_TRACKING_ENABLED=false` | the run finishes | namespace `theme_tracking` empty | unit |
| AC-22 | as AC-21 with the hook patched to raise | the run finishes | status `completed`; its clusters are saved as without tracking | unit |
| AC-23 | catalog C, `ARP_THEME_TRACKING_QUERY_TERMS_PER_ACTIVITY=2` | `arp theme-tracking terms` | lines `electrolyser`, `electrolyzer`, `green hydrogen`, `solar module`, `4 terms` | holdout |
| AC-24 | as AC-23 with `…_PER_ACTIVITY=1` | `terms` | lines `electrolyser`, `green hydrogen`, `solar module`, `3 terms` | holdout |
| AC-25 | catalog C | `default_sources(settings)` | the EDGAR and GDELT sources' query terms are their `_DEFAULT_QUERY_TERMS` followed by the 4 terms of AC-23 | unit |
| AC-26 | no tracked theme | `default_sources(settings)` | both sources' query terms equal their `_DEFAULT_QUERY_TERMS` | unit |
| AC-27 | the terms hook patched to raise | `default_sources(settings)` | both sources' query terms equal their `_DEFAULT_QUERY_TERMS`; no exception | unit |
| AC-28 | catalog C, items I, universe U | `run --period 2026-W49 --universe U` | `Electrolysers` companies are `Acme` (from i1) and `Beta` (from i2), each `mention_count` 1 | holdout |
| AC-29 | AC-28 done | `list` | a line `new  40.0%  Electrolysers  (2 texts, 2 companies)` | holdout |
| AC-30 | as AC-28, `ARP_THEME_TRACKING_MAX_ROLE_CALLS=100`, `model/CompanyRoleAssessment.json` = `{"output": {"role": "enabler", "rationale": "Builds plants."}}` | `run … --universe U` | every company entry has `role` `enabler`, `role_rationale` `Builds plants.` | holdout |
| AC-31 | as AC-30 with `…_MAX_ROLE_CALLS=1` | `run … --universe U` | exactly one entry has a role: `Acme` under `Electrolysers` | holdout |
| AC-32 | as AC-30 with stand-in `{"error": "boom"}` | `run … --universe U` | exit 0; every `role` null | holdout |
| AC-33 | AC-28 plus company `ACME` in the database with identifier `UNIVERSE:ACME` | `run … --universe U` | `Acme`'s `company_uuid` is that UUID; `Beta`'s is null | holdout |
| AC-34 | AC-33 plus a `completed` `theme` run with `params.taxonomy_id` = E whose `run_results` row for ACME's UUID has a `company_matches` entry with verdict `include` | `run … --universe U` | `Acme` under `Electrolysers` has `in_company_search` true; `Beta` false | holdout |
| AC-35 | as AC-34 but the verdict is `exclude` | `run … --universe U` | `Acme` has `in_company_search` false | holdout |
| AC-36 | AC-28 done | `GET /api/theme-tracking` as a logged-in user | 200; `themes` holds `Electrolysers` and `Solar PV` in ascending `candidate_id` order (whichever sorts first); `Electrolysers` `activities` has `a1`, `a2` each `flag` `new` | holdout |
| AC-37 | not logged in | `GET /api/theme-tracking` | 401 | holdout |
| AC-38 | no document | `GET /api/theme-tracking` | 200; `{"periods": [], "themes": []}` | holdout |
| AC-39 | AC-28 done | `GET /api/theme-tracking/themes/<Electrolysers id>` | 200; `period` `2026-W49`; `companies` names `Acme`, `Beta`; `evidence` has 2 entries | holdout |
| AC-40 | AC-28 done | `GET /api/theme-tracking/themes/<Water id>` | 404; `{"detail": "Theme not tracked"}` | holdout |
| AC-41 | AC-34 done | `GET /api/companies/<ACME UUID>/ledger?tab=activities` | `content.tracked_themes` has 2 entries, `Electrolysers` then `Solar PV`, each `flag` `new`, `period` `2026-W49`; `Electrolysers` has `in_company_search` true | holdout |
| AC-41b | AC-34 state; the same request saved before `run` | request again after `run` | `content.classifications` and `content.themes` equal the saved response's | holdout |
| AC-42 | empty catalog; an `emerging_themes` run R whose candidates (`load_candidates_with_status`) include `Tidal Power` (theme_id T); `model/_SynthesizedActivityDraftList.json` gives one activity | `POST /api/emerging-themes/runs/R/candidates/T/promote` with `{"reason": "test"}` | 200; `arp theme-catalog list` shows `Tidal Power` `drafted` with `-> <the promoted taxonomy id>` | holdout |
| AC-42b | catalog has `Tidal Power` `drafted -> tax_X`; as AC-42 otherwise | promote | `list` still shows `Tidal Power` `-> tax_X` | holdout |
| AC-42c | as AC-42 with the catalog write patched to raise | promote | 200; body has `status` `promoted`, `promoted_to_taxonomy_id` set and a `dossier_id` | unit |
| AC-42d | catalog C | `GET /api/theme-catalog` | each record has exactly the keys it has on `main` plus `tracked` | holdout |
| AC-42e | AC-28 done | `untrack` `Solar PV`, then `GET /api/theme-tracking` and `GET /api/theme-tracking/themes/<Solar PV id>` | `themes` holds only `Electrolysers`; the second answers 404 | holdout |
| AC-43 | demo data plus AC-34's state | open `#/taxonomy/catalog` | `Electrolysers` row shows Tracked `yes`, Trend `new`, Share `40.0%`, Companies `2`; `Water` row shows `—` in Trend, Share and Companies | evaluator |
| AC-44 | same | click `Details` on `Electrolysers` | below the row: activity lines `Electrolyser manufacturing` and `Green hydrogen production`; `Acme` with `no role` and `also in company search`, linked to its ledger; `Beta` with `no role`, no link; 2 evidence titles linked to their urls | evaluator |
| AC-45 | AC-34's company | open `#/companies/<ACME UUID>`, tab "Activities & themes" | section `Tracked themes` with rows `Electrolysers` and `Solar PV`, each `new`, `no role`, `1` text, `2026-W49` | evaluator |
| AC-46 | a company with no tracked theme | same tab | the section reads `No tracked themes yet.` | evaluator |
| AC-47 | catalog C, no `theme_tracking` document | open `#/taxonomy/catalog` | `Electrolysers` row: Tracked `yes`, `—` in Trend, Share and Companies; `Water` row: Tracked empty; no error shown | evaluator |
| AC-48 | items I; `GET /api/emerging-themes/radar` saved before `run` | `run --period 2026-W49 --universe U`, then the same request | the response equals the saved one | holdout |
| AC-49 | the helpers moved to `arp/research/keywords.py` | run `backend/tests/test_theme_revenue_share.py` | it passes unmodified | unit |
| AC-49b | `activity_match` with seed `electrolyser`, exclusion `chlor-alkali` | texts `Electrolyser plant`, `electrolyser for chlor-alkali`, `electrolysers` | `true`, `false`, `false` (whole words only) | unit |
| AC-42f | catalog C; as AC-42 | `POST …/promote` with `{"reason": "test", "taxonomy_id": "<E id>"}` | 200; `arp theme-catalog list` has the same candidates as before | holdout |
| AC-50 | catalog C plus 25 tracked themes with 2 distinct seed keywords each; defaults | `arp theme-tracking terms` | 40 term lines, then `40 terms` | holdout |
| AC-51 | as AC-11 but i1 `text` `Plant opens. Acme builds an electrolyser line! More.` and title `Acme news` | `run --period 2026-W49` | the i1 evidence `snippet` is `Acme builds an electrolyser line!` | holdout |
| AC-52 | catalog C, items I, universe U, `ARP_THEME_TRACKING_MAX_ROLE_CALLS=100`, role stand-in as AC-30, clock as AC-21 | a radar run tracks `2026-W49` and `2026-W48` | the `2026-W49` document has exactly 3 company entries, each `role` `enabler`; no `2026-W48` document | unit |
| AC-53 | AC-28 done | `GET /api/theme-tracking/themes/<Electrolysers id>` | `activities` entries `a1`, `a2` each have `flag` `new` | holdout |

Must not change: the radar run (AC-22), the radar's default searches (AC-26), the radar API (AC-48), the
revenue-share keyword rule (AC-49), the ledger's existing activities content (AC-41b), the catalog records (AC-42d).
