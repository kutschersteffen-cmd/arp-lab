# M2: tune the radar on 2007-2014 and register the protocol

Status: Approved by Steffen (card, 2026-12-08)
Plan: "Themen-Frühwarnung vor dem Markt" (https://claude.ai/artifact/KXxYT9CagXMYzcJ9TbW1kf), milestone M2, gate G2.
Builds on: `lab/early-warning/specs/m1-corpus-replay.md` (corpus, weekly replay, B1) and `m0_ground_truth/themes.csv`.
Folder: `lab/early-warning/m2_tuning/`. Lab process: short spec, build, own eval; no holdouts.

## Goal

The M1 replay works but flags mostly legal and accounting boilerplate and batches of near-identical filings
(720 flags 2006-2014: SOX, SFAS 123R, 19 Atlas drilling partnerships in one week). M2 measures how many of
the 13 tuning themes (first ETF prospectus 2007-2014) the radar flags at least 3 months early, tries a small,
fixed grid of filters and rankings against that measure, picks one setting by a rule written down here, and
commits it as the protocol that M3 runs on the test window. The M1 rule as it is becomes baseline B1, so the
gain over a plain word burst is measured, not assumed.

**Gate G2** passes when `m2_tuning/protocol.json` is committed on the PR branch and AC-1, AC-2, AC-3a and
AC-19a to AC-19c pass. Whether the chosen setting also meets the go threshold on tuning data is reported
(README prints `go: yes` or `go: no` per threshold, on point estimates), but it is not part of G2: going on
to M3 after a `no` is the owner's call.

## Non-goals

- Any document, flag or theme dated 2015-01-01 or later (M3). Matching terms for test themes (M3 spec).
- New data sources: no 8-Ks before 2015, no patents (B3), no Wikipedia page views (B2), no news (M1b/M3).
- Language models or embeddings anywhere in detection or matching; blind LLM judges come in M3.
- Changing M1 code or M1 outputs. M2 imports `corpus`, `phrases` and `replay` (for `Window`, `Doc`, `_ratio`,
  `_quarter`, `_evidence` and the constants) by putting `../m1_corpus_replay` first on `sys.path`. In
  `corpus.db` it adds only the table `company_sic`; everything else it writes goes under `.data/m2/`,
  `.data/runs/m2-*` and `m2_tuning/`.
- Any change outside `lab/early-warning/`.

## Inputs

- `corpus.db` from M1 (10-K Item 1 documents; M2 reads only documents published up to 2014-12-28).
- `m0_ground_truth/themes.csv`. While it is read, rows with `first_prospectus` on or after 2015-01-01 are
  dropped and reach no other function. Rows from 2007-01-01 to 2014-12-31 are the **tuning themes** (13 on
  2026-12-08), kept in file order. Rows before 2007-01-01 (5) are **already on the market**: they never count
  in recall or as a Precision@10 hit (their 2006 dates are series-ID starts, not launches; see M0 README).
- `m2_tuning/theme_terms.csv`, columns `theme,term`, one row per term, with exactly the terms in the table
  below (registered with this spec, so fixed before any M2 output exists; changing a term later means a new
  sweep, named in the README).
- SIC code per company, fetched once (Design §1).

### Matching terms

A term is 1 to 3 M1 tokens, lowercase. Taken from the theme name and its first fund's name, widened with
the usual synonyms; written before any M2 candidate or flag existed.

| theme (as in `themes.csv`) | terms |
|---|---|
| Clean energy | clean energy; renewable energy; renewable |
| Genomics and gene editing | genomics; genomic; genome; gene editing |
| Nanotechnology | nanotechnology; nanomaterials; nanoscale |
| Water | water treatment; water purification; water infrastructure; desalination |
| Infrastructure buildout | infrastructure spending; infrastructure investment; public infrastructure |
| Luxury | luxury |
| Agriculture and food innovation | agribusiness; agricultural; fertilizer; fertilizers; crop; crops; farmland |
| Uranium and nuclear | uranium; nuclear |
| Solar energy | solar; photovoltaic |
| Wind energy | wind energy; wind power; wind turbine; wind turbines; wind farm; wind farms |
| Smart grid and electrification | smart grid; smart meter; smart meters; smart metering; grid modernization |
| Rare earths and critical metals | rare earth; rare earths; critical minerals; critical metals; copper |
| Lithium and batteries | lithium; lithium-ion; battery; batteries |
| Cloud computing | cloud; cloud-based; saas; software-as-a-service |
| Social media | social media; social network; social networks; social networking |
| Robotics and automation | robot; robots; robotic; robotics; industrial automation; factory automation |
| Cybersecurity | cybersecurity; cyber; cyber-security; cyber-attack; cyber-attacks; data breach; data breaches |
| Carbon and climate | climate change; greenhouse gas; greenhouse gases; carbon emissions; carbon dioxide; cap-and-trade; emissions trading |

## Design

Stdlib-only Python 3.12 in `lab/early-warning/m2_tuning/`, like M1. Settings and data folder as in M1
(`FORESIGHT_DATA`, `FORESIGHT_SEC_UA`); one more base, env `FORESIGHT_SEC_DATA_BASE`, default
`https://data.sec.gov`, a leading `/` meaning a local folder with the same relative paths. Two path settings
let tests use stub files: env `FORESIGHT_M2_DIR` (default `Path(__file__).resolve().parent`, i.e.
`m2_tuning/`) is where `theme_terms.csv` is read and `protocol.json` written; env `FORESIGHT_THEMES` (default
`Path(__file__).resolve().parent.parent / "m0_ground_truth" / "themes.csv"`) names the themes file. SEC fair access as
in M1 (at most 4 requests at once, 8 per second, retries on 429, 5xx and network errors up to 4 tries; a 404
counts as missing).

**1. SIC codes (`sic.py fetch`).** For every distinct `cik` of a `10k_item1` document published before
2015-01-01 (21,662 CIKs) not yet in `company_sic`, read
`<FORESIGHT_SEC_DATA_BASE>/submissions/CIK<cik left-padded with zeros to 10 digits>.json` and store
`company_sic(cik TEXT PRIMARY KEY, sic TEXT)`: the `sic` field left-padded with zeros to 4 digits; `''` for a
404, an empty field or a non-numeric value. Last line: `sic: <n> fetched, <m> without code`, where `<n>` is
the rows written by this call and `<m>` the rows with `''` in the whole table. The **SIC group** of a company
is the first two characters of its stored code; a company with `''` or no row has no group.

**2. Candidate pass (`candidates.py run --from <Sunday> --to <Sunday>`).** The M1 replay loop (same windows,
same reading through `corpus.read`, same `Doc` phrases, same `Window` company counts), but instead of
flagging it writes, for every week, every phrase that meets the **candidate rule**: `now >= 5`,
`(now + 1) / (prior + 1) >= 2.0`, and `prior / prior_total <= 0.20` (M1's boilerplate rule; a week with
`prior_total` 0 writes no candidates, as in M1). Output `.data/m2/candidates.db`:
- `weeks(as_of TEXT PRIMARY KEY, now_total INTEGER, prior_total INTEGER)`: distinct CIKs in each window,
  one row per replayed week.
- `candidates(as_of TEXT, phrase TEXT, now INTEGER, prior INTEGER, sic2 INTEGER, PRIMARY KEY (as_of, phrase))`:
  `sic2` = number of distinct SIC groups among the now-window companies using the phrase.
Refusals exactly as M1 `replay.py run` (exit 2, nothing written): `<date> is not a Sunday`,
`test window starts 2015-01-01: replay it in M3`, and `candidates.db exists`; after those, also
`company_sic incomplete: run sic.py fetch` when some CIK of a `10k_item1` document published before
2015-01-01 has no `company_sic` row (or the table is missing).
Last line: `candidates: <rows> rows, <weeks> weeks`.

**3. Flagging a setting: `tune.flag(db_path, setting) -> list[dict]`.** A **setting** is four values. Reading
the candidate rows week by week in date order, it keeps the rows that pass the setting's filters and then
applies M1's rules unchanged: a phrase is flagged at most once; a kept row whose phrase contains or is
contained in an already flagged phrase is folded for the rest of the run; at most 20 flags per calendar
quarter; a kept row over budget stays eligible in later weeks. It returns the flags in the order written,
each `{"as_of", "week", "phrase", "now", "prior", "burst", "sic2"}` (`week` and `burst` as in M1).
- `rising_at` in {3.0, 2.0}: keep rows with `(now + 1) / (prior + 1) >= rising_at`.
- `min_sic2` in {1, 3, 5}: with 1, keep every row (no filter, also rows with `sic2` 0); with 3 or 5, keep rows
  with `sic2 >= min_sic2`.
- `max_now_share` in {1.00, 0.02, 0.01}: keep rows with `now / now_total <= max_now_share`.
- `rank` in {`burst`, `sic2`}: order of the kept rows within a week. `burst`: M1's order (unrounded burst
  descending, then `now` descending, then phrase ascending). `sic2`: `sic2` descending, then M1's order.
Setting id: `r<rising_at, 1 decimal>-s<min_sic2>-n<max_now_share, 2 decimals>-<rank>`, e.g.
`r3.0-s1-n1.00-burst`. **The grid** is the 36 settings in this order: `rising_at` 3.0 then 2.0; inside it
`min_sic2` 1, 3, 5; inside that `max_now_share` 1.00, 0.02, 0.01; inside that `rank` burst, sic2.
**B1** is the first setting, `r3.0-s1-n1.00-burst`: the M1 rule.

**4. Matching: `tune.matches(phrase, terms) -> set[str]`.** Returns the themes with a term whose tokens are a
contiguous run of the phrase's tokens (M1's `contains`). A phrase can match several themes.

**5. Metrics: `tune.metrics(flags, themes, terms, setting) -> dict`.** `themes` holds only the tuning themes, in
`themes.csv` file order; their number is `n` (13 today). Keys `recall_3m`, `themes_hit`,
`median_lead_months`, `precision_10`, `precision_hits`, `precision_taken`, `leads` (theme -> lead months,
rounded to 1 decimal). Months are days / 30.44.
- **Recall@3M** = `themes_hit` / `n`, where a tuning theme is hit when some matching flag has `as_of` at least
  91 days before the theme's `first_prospectus`. There is no upper bound on the lead.
- **Lead** of a hit theme: days from its earliest matching flag's `as_of` to `first_prospectus`, in months.
  **Median lead** = median of the unrounded leads of hit themes; `None` when no theme is hit.
- **Precision@10**: for each quarter 2006Q1 to 2011Q4 (so a 36-month horizon ends by 2014-12-31), sort all
  of the quarter's flags by the setting's `rank` key, ignoring the week, and take the first 10 (all when
  fewer). A taken flag is a hit when it matches a tuning theme whose `first_prospectus` is after its `as_of` and at
  most 1,096 days later. `precision_taken` and `precision_hits` are pooled over the 24 quarters;
  `precision_10` = hits / taken, `None` when nothing is taken. This is the strict version: the plan's broader
  "taken up by the market" (Wikipedia, 1 % of 10-Ks) needs data M2 does not load and is left to M3.
- **Lift** of a setting: (its unrounded Recall@3M minus B1's unrounded Recall@3M) x 100, then rounded to 1
  decimal.
- **Intervals** (chosen setting only): 90 % bootstrap over 10,000 resamples of the `n` tuning themes with
  replacement, one `rng.choices(themes, k=n)` per resample from a single `random.Random(0)`; recall and lift
  use the same resample. On each resample recall = share of drawn themes hit by the chosen setting, and
  lift = (that share minus the share hit by B1) x 100, both unrounded. Bounds = items 0 and 18 of
  `statistics.quantiles(values, n=20, method="inclusive")`, then rounded (recall 3 decimals, lift 1).

**6. Choosing: `tune.choose(rows) -> str`.** Over the 36 `sweep.csv` rows, using the values exactly as written
there: highest `recall_3m`; ties go to the higher `median_lead_months` (empty is lowest), then the higher
`precision_10` (empty is lowest), then the earlier place in the grid.

**7. Sweep (`tune.py sweep`).** Refuses (exit 2, nothing written) with `protocol.json exists`, `run m2-b1
exists` or `run m2-chosen exists`, checked in that order. Reads `candidates.db`, `themes.csv`,
`theme_terms.csv`, and `corpus.db` only for evidence. Writes:
- `.data/m2/sweep.csv` (overwritten): one row per grid setting, in grid order, columns
  `setting,flags,recall_3m,themes_hit,median_lead_months,precision_10,precision_hits,precision_taken,lift_points`;
  written as `f"{x:.3f}"` for shares and `f"{x:.1f}"` for months and points (e.g. `0.500`, `5.0`, `-7.7`),
  `None` as the empty string.
- `.data/runs/m2-b1/` and `.data/runs/m2-chosen/`: `flags.jsonl` in M1's line format (`run_id` = folder
  name; the M1 keys only, in M1's key order; evidence by M1's `_evidence` over the now-window documents read
  with `corpus.read(as_of, as_of - 363 days)`) and `run.json`
  `{"run_id": <folder>, "setting": <id>, "flags": <number of lines>}`, 2-space indent, so M1's
  `replay.py check` runs on them. When B1 is chosen, both folders hold the same flags.
- `m2_tuning/protocol.json`, keys sorted, 2-space indent, `None` as `null`, JSON numbers from `round(x, 3)`
  for shares and `round(x, 1)` for months and points, intervals as `[low, high]`:
  `chosen` (setting id); `parameters` (`rising_at`, `min_sic2`, `max_now_share`, `rank`, `min_companies` 5,
  `boilerplate_share` 0.2, `budget_per_quarter` 20, `now_days` 364, `prior_days` 364); `grid` (the 36 ids in
  grid order); `terms_sha256` (sha256 hex of the `theme_terms.csv` bytes); `themes_sha256` (sha256 hex of the
  UTF-8 bytes of the header line and the tuning-row lines of `themes.csv`, in file order, each without its
  line ending (`\r\n` or `\n`), joined with `\n`, no trailing newline); `tuning` (`recall_3m`, `recall_3m_interval`, `median_lead_months`, `precision_10`, `lift_points`,
  `lift_interval`); `b1` (`recall_3m`, `median_lead_months`, `precision_10`); `go_threshold`
  (`recall_3m` 0.5, `median_lead_months` 6.0, `precision_10` 0.3, `lift_points` 10.0);
  `counted_test_runs_allowed` 3; `commit` (git HEAD at sweep time).
- Last line: `chosen: <id>`.

**8. Report.** `sic.py fetch` and `candidates.py run` print, on the line before their last line, a JSON object
`{"wall_seconds": <1 decimal>, "peak_rss_mb": <integer>}` measured as in M1's `run.json`. `m2_tuning/README.md`
is written by hand after the Commands have run, from their outputs, `sweep.csv`, `protocol.json` and the two
run folders. It holds: the G2 result; four lines, one per go threshold in the order recall,
median lead, precision, lift, each `go: <yes|no> <key> <value> >= <threshold>` with `<key>` and `<value>` from
`protocol.json` `tuning` (`recall_3m`, `median_lead_months`, `precision_10`, `lift_points`), `yes` when
`value >= threshold` on those rounded values, `no` when it is smaller or `null` (printed `null`); `tune.go_lines(protocol) -> list[str]` makes them; the sweep table (all 36 rows);
per tuning theme for B1 and the chosen setting: `missed` unless the theme is hit (Recall@3M definition),
else its earliest matching flag (week, phrase) and its lead from `leads`;
for B1 and chosen, the first 10 flags of 2007Q1, 2009Q3 and 2011Q4, each quarter's flags sorted by the
setting's `rank` key ignoring the week (as in Precision@10); costs (SIC fetch time, candidate
pass wall time and peak memory, `candidates.db` size); the `check` output for both runs; the limits (13
themes, so intervals are wide; 36 settings tried on the same 13 themes, so the tuning recall is optimistic
and only M3 counts; no upper bound on lead; SIC codes are today's, not the filing year's; matching by
terms, not by judges).

## Commands

```bash
cd lab/early-warning/m2_tuning
python3 sic.py fetch                                        # ~45 min at 8 requests/s, resumable
python3 candidates.py run --from 2006-01-01 --to 2014-12-28 # one pass, about 1.5-3 h
python3 tune.py sweep                                       # writes sweep.csv, two runs, protocol.json
python3 ../m1_corpus_replay/replay.py check --run-id m2-chosen
python3 -m pytest test_m2.py -q
```

## Acceptance

Rows marked (pilot) run on the real corpus; the rest use stub corpora or stub `candidates.db` files built in
the tests, with `FORESIGHT_DATA`, `FORESIGHT_M2_DIR` and `FORESIGHT_THEMES` pointing at a temp folder. Unless a row says otherwise, a stub corpus has a prior window (2008-03-10 to 2009-03-08) with
10-Ks of 30 companies that use none of the row's phrases, a now window (2009-03-09 to 2010-03-07) with the
documents the row names plus 10-Ks of 1,000 other companies using none of its phrases, the run is
`--from 2010-03-07 --to 2010-03-07`, a row's phrases share no token, and every stub company has a
`company_sic` row (`''` unless the row says otherwise).

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | (pilot) `candidates.db` for 2006-01-01 to 2014-12-28 | `tune.py sweep` | `.data/runs/m2-b1/flags.jsonl` equals M1's `runs/pilot-1/flags.jsonl` line for line after dropping `run_id` from every line | unit |
| AC-2 | (pilot) The sweep of AC-1 | `replay.py check --run-id m2-chosen` | Prints `leak: 0` and `budget: 0`, exits 0 | unit |
| AC-3a | (pilot) The same inputs | `tune.py sweep` twice, removing `protocol.json` and `runs/m2-*` in between | The two `sweep.csv` files are byte-identical | unit |
| AC-3b | As AC-3a | As AC-3a | The two `protocol.json` files are identical apart from `commit` | unit |
| AC-4 | A stub `candidates.db` with one row: `as_of` 2010-03-07, phrase "cloud computing", `now` 6, `prior` 0, `sic2` 5, `now_total` 1,000; a `themes.csv` copy with every row dated 2015-01-01 or later deleted, plus one added row `Cloud computing,2016-01-01,X,X,1` | `tune.py sweep` on the original, then on the copy (`FORESIGHT_THEMES`) after removing `protocol.json` and `runs/m2-*` | The two `sweep.csv` files are byte-identical, and B1's row has `themes_hit` 1 | unit |
| AC-5 | — | `candidates.py run --from 2014-12-07 --to 2015-01-04` | Exit 2, prints `test window starts 2015-01-01: replay it in M3`, no `candidates.db` | unit |
| AC-6 | "smart grid" used by 8 now-window and 2 prior-window companies; "grid modernization" by 6 and 2 | `candidates.py run` | `candidates` has the rows ("smart grid", 8, 2) and ("grid modernization", 6, 2) for `as_of` 2010-03-07 | unit |
| AC-7 | As AC-6, plus "energy storage" used by 6 now-window and 3 prior-window companies (burst 1.75) | `candidates.py run` | No row for "energy storage" | unit |
| AC-8 | Stub `candidates.db`: one row, `sic2` 0, `now` 6, `prior` 0; `now_total` 1,000 | `tune.flag` with `r3.0-s1-n1.00-burst`, then with `r3.0-s3-n1.00-burst` | One flag, then none | unit |
| AC-9 | `company_sic`: of 5 now-window companies using "smart grid" (prior 0), 3 have SIC 4911, 4931 and 3825 and 2 have `''` | `candidates.py run` | The "smart grid" row has `sic2` 2 | unit |
| AC-10 | Stub `candidates.db`: `now_total` 1,000 and two rows with `prior` 0, `sic2` 1, `now` 15 and `now` 25 | `tune.flag` with `r3.0-s1-n0.02-burst` | One flag, the phrase with `now` 15 | unit |
| AC-11 | Stub `candidates.db`: `now_total` 1,000 and three rows in one week with `prior` 0: A `now` 9 `sic2` 2, B `now` 6 `sic2` 6, C `now` 7 `sic2` 6 | `tune.flag` with `r3.0-s1-n1.00-burst`, then with `r3.0-s1-n1.00-sic2` | Phrases in order A, C, B; then C, B, A | unit |
| AC-12 | Terms for "Wind energy": `wind energy` | `tune.matches` on "wind energy projects", "wind down", "energy wind" | {"Wind energy"}, then the empty set twice | unit |
| AC-13 | A tuning theme with `first_prospectus` 2009-08-25 and one matching flag | `tune.metrics` with the flag's `as_of` 2009-05-24 (93 days before), then 2009-05-31 (86 days) | `themes_hit` 1 and `leads` {theme: 3.1}, then `themes_hit` 0 | unit |
| AC-14 | 12 flags with `as_of` 2008-04-06, ranks distinct: rank 1 matches a theme with `first_prospectus` 2010-10-06 (913 days later), rank 2 matches only a theme with `first_prospectus` 2007-05-17, ranks 3-10 match no theme, ranks 11-12 match a theme with `first_prospectus` 2009-04-06 | `tune.metrics` | `precision_hits` 1, `precision_taken` 10 | unit |
| AC-15 | Stub `candidates.db` with rows only in 2012-2014 | `tune.py sweep` | `precision_10` is the empty string in every `sweep.csv` row | unit |
| AC-16 | Stub inputs where B1 hits 2 of 13 tuning themes and `r2.0-s3-n0.02-sic2` hits 5 | `tune.py sweep` | That setting's `lift_points` in `sweep.csv` is 23.1 | unit |
| AC-17 | `sweep.csv` rows where the 2nd and 30th settings share the highest `recall_3m` and `median_lead_months`, with `precision_10` 0.100 and 0.200 | `tune.choose` | Returns the 30th setting's id | unit |
| AC-18a | Stub submissions folder with `CIK0000320193.json` (`"sic": "3571"`), `CIK0000000100.json` (`"sic": "100"`), `CIK0000000555.json` and `CIK0000000777.json` (`"sic": "1311"`), none for CIK 999; CIKs 320193, 100 and 999 have 10-Ks published before 2015, CIK 555 only a 10-K published 2015-03-02, CIK 777 only an `8k_ex99` document | `sic.py fetch` | Last line `sic: 3 fetched, 1 without code` | unit |
| AC-18b | As AC-18a | `sic.py fetch` | `company_sic` holds exactly the rows (100, 0100), (320193, 3571), (999, '') | unit |
| AC-18c | As AC-18a, after the first call | `sic.py fetch` again | Last line `sic: 0 fetched, 1 without code` | unit |
| AC-19a | (pilot) The sweep of AC-1 | Read `protocol.json` | Its top-level keys are exactly `b1`, `chosen`, `commit`, `counted_test_runs_allowed`, `go_threshold`, `grid`, `parameters`, `terms_sha256`, `themes_sha256`, `tuning` | unit |
| AC-19b | As AC-19a | Read `protocol.json` | `grid` is the 36 ids in grid order, starting `r3.0-s1-n1.00-burst`, `r3.0-s1-n1.00-sic2`, `r3.0-s1-n0.02-burst` and ending `r2.0-s5-n0.01-sic2` | unit |
| AC-19c | As AC-19a | Read `protocol.json` | `terms_sha256` equals `sha256sum theme_terms.csv`; `themes_sha256` equals the sha256 of the UTF-8 bytes of the header and the 13 tuning lines, each without its `\r\n`, joined with `\n` | unit |
| AC-20 | (pilot) The sweep of AC-1 | Last line of `tune.py sweep` | `chosen: <id>` with `<id>` equal to `tune.choose` on `sweep.csv` | unit |
| AC-21 | Stub inputs where every setting hits every tuning theme | `tune.py sweep` | `protocol.json` has `recall_3m_interval` [1.0, 1.0] and `lift_interval` [0.0, 0.0] | unit |
| AC-22 | The stub corpus of AC-6 | `candidates.py run` and `tune.py sweep` in one subprocess that then prints `sorted(sys.modules)` | None of `arp`, `fastembed`, `anthropic`, `google.genai`, `openai`, `psycopg`, `sqlalchemy` (or a submodule) is in the list | unit |
| AC-23 | The M2 build | `git diff --name-only 582d4fe...HEAD` | Every path starts with `lab/early-warning/`, none with `lab/early-warning/m1_corpus_replay/` | unit |
| AC-24 | (pilot) `corpus.db` before M2 | All M2 commands ran | `documents`, `ingest_skips` and `fetched_filings` have the same row counts as before, and the sha256 of `documents`' `doc_id, published_at` ordered by `doc_id` is unchanged | unit |
| AC-25 | As AC-24 | All M2 commands ran | The only table added to `corpus.db` is `company_sic` | unit |
| AC-26 | Folder `runs/m2-b1` exists, no `protocol.json` | `tune.py sweep` | Exit 2, prints `run m2-b1 exists`, no `protocol.json`, `sweep.csv` unchanged | unit |
| AC-27 | `protocol.json` exists | `tune.py sweep` | Exit 2, prints `protocol.json exists`, the file is unchanged | unit |
| AC-29 | The real `themes.csv` and a stub `candidates.db` with one row: `as_of` 2006-03-05, phrase "clean energy", `now` 6, `prior` 0, `sic2` 5, `now_total` 1,000 | `tune.py sweep` | B1's `sweep.csv` row has `themes_hit` 0, `precision_hits` 0, `precision_taken` 1 | unit |
| AC-30 | `protocol.json` `tuning` with `recall_3m` 0.538, `median_lead_months` 5.9, `precision_10` null, `lift_points` 10.0 | `tune.go_lines` on it | Exactly `go: yes recall_3m 0.538 >= 0.5`, `go: no median_lead_months 5.9 >= 6.0`, `go: no precision_10 null >= 0.3`, `go: yes lift_points 10.0 >= 10.0` | unit |
| AC-31 | Stub inputs where B1 hits 1 of 13 tuning themes and the chosen setting 7 | `tune.py sweep` | The chosen setting's `lift_points` in `sweep.csv` is 46.2 | unit |
| AC-32 | Stub inputs with 3 tuning themes in file order A, B, C; B1 hits only A, the chosen setting hits all three | `tune.py sweep` | `protocol.json` has `recall_3m_interval` [1.0, 1.0] and `lift_interval` [33.3, 100.0] | unit |
| AC-33 | The stub corpus of AC-6 with `company_sic` holding every CIK but one | `candidates.py run` | Exit 2, prints `company_sic incomplete: run sic.py fetch`, no `candidates.db` | unit |
| AC-28 | (pilot) Sweep done | Read `m2_tuning/README.md` | It holds the G2 result, four `go:` lines, the 36-row sweep table equal to `sweep.csv`, the per-theme table for B1 and chosen, the 3 sample quarters, the costs, both `check` outputs and the limits list of Design §8 | unit |

Must not change: M1's replay output for the same input (AC-1), M1 code (AC-23), the M1 corpus (AC-24, AC-25).
