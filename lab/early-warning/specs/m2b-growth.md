# M2b: steady growth instead of a jump, co-filed texts as one company

Status: Approved (owner, card 2026-12-08 22:14 UTC)
Plan: "Themen-Frühwarnung vor dem Markt" (https://claude.ai/artifact/KXxYT9CagXMYzcJ9TbW1kf), milestone M2 round 2, gate G2b.
Builds on: `specs/m1-corpus-replay.md` (corpus, replay, flag rules), `specs/m2-tuning.md` (terms, metrics,
`protocol.json` of round 1) and `m0_ground_truth/themes.csv`.
Folder: `lab/early-warning/m2b_growth/`. Lab process: short spec, build, own eval; no holdouts.

## Goal

Round 1 (M2) caught 3 of 13 tuning themes (cloud, social media, climate). Three findings on the tuning data
explain most of the misses:

1. **Co-filed texts.** 10,251 of 92,529 10-Ks before 2015 (11 %) are byte-identical texts filed on the same day
   under several CIKs (one Berry Plastics text under 34 CIKs). Each copy counted as a company, so batch
   filings looked like a theme spreading.
2. **Legal language.** SOX, SFAS, EESA/TARP and Dodd-Frank phrases fill the top of every quarter.
3. **Themes grow, they do not jump.** Counting each theme's terms per year (deduplicated texts): wind
   26, 32, 37, 50, 66 companies 2003-2007 (launch 2008-05), solar 84, 95, 124 in 2005-2007 (launch 2008-02),
   cybersecurity 33, 50, 71, 85, 112, 144 in 2007-2012 (launch 2014-09). That is 1.1-1.5x a year for two
   years or more, never the 3x jump of M1's rule. Six themes do not rise at all before their ETF (luxury,
   agriculture, uranium, copper, lithium/batteries, robotics), so 10-K text alone can reach about 7 of 13.

M2b counts co-filed texts once, drops phrases with legal tokens, adds a rule for growth over 2 and 3 years,
and measures precision the way the plan defines it (a flagged phrase is later taken up by the market), so
the go threshold of 30 % becomes reachable. As in M2, a fixed grid is swept on the tuning window, one setting
is chosen by the rule written here, and `m2b_growth/protocol.json` registers it for M3.

**Gate G2b** passes when `m2b_growth/protocol.json` is committed on the PR branch and AC-1, AC-2 and AC-21
pass. The README prints `go: yes|no` per threshold; going on to M3 after a `no` is the owner's call.

## Non-goals

- Any document dated 2015-01-01 or later, any test theme, any test term (M3).
- New sources, language models, embeddings, clustering.
- Changing M0, M1 or M2 code, outputs or `protocol.json`. M2b imports `corpus`, `phrases`, `replay` (M1) and
  `tune` (M2; at least `load_themes`, `load_terms`, `matches`, `_hits`, `_subruns`, `intervals`, `go_lines`,
  `rank_key`, `_fmt`, `_write_run`, `GO_THRESHOLD`, `EARLY_DAYS`, `HORIZON_DAYS`, `DAYS_PER_MONTH`; any other
  `tune` function may be reused) by appending `../m1_corpus_replay` and `../m2_tuning` to `sys.path` after
  its own folder. M2b's module names (`growth_candidates`, `growth`, `term_years`) differ from M2's. It writes nothing to `corpus.db`; its outputs go under `.data/m2b/`, `.data/runs/m2b-*` and
  `m2b_growth/`.
- Event clustering of flags (folding phrases that share a company set). Left for a later round if legal
  language still dominates after the stoplist.
- Any change outside `lab/early-warning/`.

## Inputs

- `corpus.db`: only `10k_item1` documents published before 2015-01-01 are read (the corpus also holds 2015+
  documents for M3; they are never read here). `company_sic` from M2.
- `themes.csv` and `m2_tuning/theme_terms.csv` exactly as M2 reads them (`tune.load_themes`,
  `tune.load_terms`): 13 tuning themes, 5 already on the market, the same 77 terms.
- `.data/runs/m2-b1/flags.jsonl`: baseline B1 (the M1 rule) from round 1.

## Design

Stdlib-only Python 3.12, settings as in M2 (`FORESIGHT_DATA`, `FORESIGHT_THEMES`; env `FORESIGHT_M2B_DIR`,
default `Path(__file__).resolve().parent`, is where `protocol.json` is written).

**1. Filers.** Before the pass, every `10k_item1` document published up to `--to` gets a **filer**: the
documents sharing the same `published_at` and the same sha256 of the stored `text` blob form a group, and
every document of the group gets the group's smallest CIK (compared as integers). All counting below uses
the filer instead of the CIK, so a co-filed text counts as one company.

**2. Windows and shares.** For a Sunday `as_of` and k = 0, 1, 2, 3, window `w_k` holds the documents
published from `as_of - 363 - 364k` days to `as_of - 364k` days, both included (w0 and w1 are M1's now and
prior windows). `T_k` = distinct filers in `w_k`; `c_k(p)` = distinct filers in `w_k` with phrase `p` (M1's
`phrases`). Smoothed share `s_k(p) = (c_k(p) + 1) / T_k`, defined only when `T_k > 0`.
**Growth over n years** (n = 1, 2, 3) of `p`: `g_n(p) = s_0(p) / s_n(p)`. `p` **grows steadily over n years**
when `T_1 ... T_n > 0` and `s_0 > s_1 > ... > s_n` (strict).

**3. Candidate pass (`growth_candidates.py run --from <Sunday> --to <Sunday>`).** M1's weekly loop with four
windows instead of two (documents read once through `corpus.read`, moved from `w_k` to `w_k+1` as they age,
dropped after `w3`). A phrase is written for a week when all of: `c_0 >= 5`; `c_1 / T_1 <= 0.20` (M1's
boilerplate rule, `T_1 > 0`); and for some n in {1, 2, 3} it grows steadily over n years with
`g_n >= 1.5`. Output `.data/m2b/candidates.db`:
- `weeks(as_of TEXT PRIMARY KEY, t0 INTEGER, t1 INTEGER, t2 INTEGER, t3 INTEGER)`, one row per replayed week.
- `candidates(as_of TEXT, phrase TEXT, c0 INTEGER, c1 INTEGER, c2 INTEGER, c3 INTEGER, sic2 INTEGER,
  PRIMARY KEY (as_of, phrase))`, `sic2` as in M2 (distinct SIC groups among the `w0` filers using it; a
  filer's group is its CIK's group).
- `crossings(phrase TEXT, as_of TEXT, up INTEGER, PRIMARY KEY (phrase, as_of))`: a phrase is **adopted** in
  a week when `c_0 / T_0 >= 0.01` (1 % of filers). One row with `up` 1 for each week in which a phrase is
  adopted and was not in the week before (in the first replayed week, every adopted phrase), one row with
  `up` 0 for each week in which it is not adopted and was the week before. The flags of any rule can be
  checked against this table, so M3 also uses it for baselines. Adoption is checked every week for every
  phrase with `c_0 >= 1`, not only for candidate rows.
The work is `growth_candidates.run(first, last, out_path) -> dict` (no refusals, so M3 can call it on the test
window); the CLI writes to `.data/m2b/candidates.db` and refuses (exit 2, nothing written), in this order: `<date> is not a Sunday`, `test window starts
2015-01-01: replay it in M3` (when `--to` is on or after 2015-01-01), `candidates.db exists`,
`company_sic incomplete: run ../m2_tuning/sic.py fetch` (some filer's CIK has no `company_sic` row).
Before its last line it prints `{"wall_seconds": <1 decimal>, "peak_rss_mb": <integer>}` as in M2; last line
`candidates: <rows> rows, <weeks> weeks, <crossings> crossings`.

**4. Stoplist.** `m2b_growth/legal_tokens.txt`, one lowercase token per line, registered with this spec:
`act acts section sections sfas fas fasb gaap ifrs asu asc eitf sab fin statement statements standard
standards pronouncement pronouncements interpretation codification topic amendment amendments amended rule
rules regulation regulations sarbanes-oxley sarbanes oxley sox dodd-frank tarp eesa sec commission accounting`
(40 tokens), read from `growth.py`'s own folder (`Path(__file__).resolve().parent`), never from
`FORESIGHT_M2B_DIR`. A phrase is **legal** when one of its tokens is in the list. Chosen from M2's tuning-window flags;
frozen here, so M3 cannot change it.

**5. Flagging a setting: `growth.flag(db_path, setting) -> list[dict]`.** A setting is five values:
- `g` in {2.0, 1.5}, `n` in {1, 2, 3}: keep rows where `p` grows steadily over `n` years with `g_n >= g`.
- `min_sic2` in {1, 5}: 1 keeps every row; 5 keeps rows with `sic2 >= 5`.
- `stop` in {on, off}: on drops legal phrases.
- `rank` in {sic2, growth}: order of kept rows within a week. `growth`: `g_n` descending, then `c0`
  descending, then phrase ascending. `sic2`: `sic2` descending, then the `growth` order. The same order on a
  flag dict is `growth.rank_key(rank, flag) -> tuple` (`growth` = the flag's `growth` value); M3 calls it.
Then M1's rules as in `tune.flag`: once per phrase, containment folding with `tune._subruns`, at most 20 flags
per calendar quarter, an over-budget row stays eligible later. Each flag `{"as_of", "week", "phrase", "c0",
"c1", "c2", "c3", "growth", "sic2"}`, `growth` = `g_n` rounded to 4 decimals.
Setting id `g<g, 1 decimal>-y<n>-s<min_sic2>-<stop>-<rank>`, e.g. `g2.0-y1-s1-off-growth`. **The grid** is
the 48 settings in this nested order: `g` 2.0, 1.5; `n` 1, 2, 3; `min_sic2` 1, 5; `stop` off, on; `rank`
growth, sic2.

**6. Metrics: `growth.metrics(flags, themes, terms, setting, crossings) -> dict`.** Recall@3M, lead, median lead
and `leads` exactly as M2 (`tune._hits`). Precision is computed twice over the same taken flags: per quarter
2006Q1 to 2011Q4, the quarter's flags sorted by the setting's `rank` key ignoring the week, first 10 taken.
- `precision_strict`: hit when the phrase matches a tuning theme launching after the flag's `as_of` and at
  most 1,096 days later (M2's `precision_10`).
- `precision_10` (the plan's definition, used for go and for choosing): hit when the phrase is not adopted
  at `as_of` (its latest `crossings` row on or before `as_of` is missing or has `up` 0) and `crossings` has an
  `up` 1 row for it whose `as_of` is after the flag's `as_of` and at most 1,096 days after it.
`crossings` is a dict phrase -> list of (`as_of` string, `up` int) sorted by `as_of`, as returned by
`growth.load_crossings(db_path)`. `setting` is an M2b grid id or the string `"b1"`; with `"b1"` (B1's flags
in M1 format: `now`, `prior`) the rank key is `tune.rank_key("burst", phrase, now, prior, 0)`, else
`growth.rank_key` with the setting's rank.
`None` when nothing is taken. Lift = (recall minus B1's recall) x 100, B1's recall = `tune._hits` on
`runs/m2-b1/flags.jsonl` divided by 13. Intervals as `tune.intervals`, with B1's hit set from the same file.

**7. Choosing: `growth.choose(rows) -> str`** (a setting id). Among the 48 `sweep.csv` rows with
`precision_10 >= 0.300`, the highest `recall_3m`; when no row reaches 0.300, the highest `recall_3m` of all
rows. Ties: higher `median_lead_months`, then higher `precision_10` (empty counts lowest for both), then the
earlier grid place.

**8. Sweep (`growth.py sweep`).** Refuses (exit 2, nothing written), in this order: `protocol.json exists`,
`run m2b-chosen exists`, `run m2-b1 missing` (no `.data/runs/m2-b1/flags.jsonl`).
Writes `.data/m2b/sweep.csv` (columns `setting,flags,recall_3m,themes_hit,median_lead_months,precision_10,
precision_hits,precision_taken,precision_strict,lift_points`, formats as M2), `.data/runs/m2b-chosen/`
(by `growth.write_run(run_id, setting, flags)`: maps `now` = `c0`, `prior` = `c1`, `burst` =
`round(replay._ratio(c0, c1), 4)` and calls `tune._write_run`, so `flags.jsonl` has M1's line format and
evidence and `replay.py check` runs on it; M3 calls it too), and `m2b_growth/protocol.json`
(M2's keys and formats; `parameters`: `growth_at` 2.0 or 1.5, `years` 1, 2 or 3, `min_sic2` 1 or 5, `stop`
"on" or "off", `rank` "growth" or "sic2", plus `min_companies` 5, `boilerplate_share` 0.2,
`budget_per_quarter` 20, `window_days` 364, `adoption_share` 0.01, `legal_tokens_sha256`, `filer_rule` "same
published_at and text sha256"; `b1`: `recall_3m`, `median_lead_months`, `precision_10`, `precision_strict`,
recomputed by §6 on `runs/m2-b1/flags.jsonl`; `m2_chosen`: round 1's `tuning` block from
`m2_tuning/protocol.json` with its `precision_10` key renamed `precision_strict` (that is what it measured);
`tuning` adds `precision_strict` to M2's keys; `go_threshold` as M2; `counted_test_runs_allowed` 3). Read
from `FORESIGHT_M2_DIR` as in M2. Last line `chosen: <id>`.

**9. Term years (`term_years.py`).** Prints, per tuning theme in file order, the number of distinct filers
(§1) of `10k_item1` documents published in each calendar year 2003-2014 in which one of its terms occurs:
the term's tokens appear contiguously in one of the document's token runs (M1's `_runs`, so "non-nuclear"
is one token and does not match "nuclear"), plus a `TOTAL` line of distinct filers per year;
tab-separated, header `theme\t2003\t...\t2014`. It shows which themes 10-K text can reach at all.

**10. README** (`m2b_growth/README.md`, by hand from the outputs): G2b result; the four `go:` lines
(`tune.go_lines` on the new protocol); the 48-row sweep; per tuning theme the chosen setting's hit and lead
next to round 1's; the `term_years.py` table; the first 10 flags of 2007Q1, 2009Q3 and 2011Q4 for the chosen
setting, sorted by its rank key ignoring the week (as in §6); costs (wall time, peak memory, `candidates.db` size); `check` output; limits (13 themes; 48 settings
tried on them so tuning recall is optimistic; adoption at 1 % of 10-K filers is a proxy for "taken up by the
market"; six themes do not rise in 10-Ks; `w3` and `w2` are only full from about 2007 and 2006 because the
corpus starts with 2003 filings, so `y3` and `y2` settings can flag less in 2006).
Headings, in this order: `## G2b`, `## Go`, `## Sweep`, `## Themes`, `## Term years`, `## Flags`,
`## Costs`, `## Check`, `## Limits`.

## Commands

```bash
cd lab/early-warning/m2b_growth
python3 growth_candidates.py run --from 2006-01-01 --to 2014-12-28   # about 1-1.5 h, up to ~10 GB
python3 growth.py sweep
python3 ../m1_corpus_replay/replay.py check --run-id m2b-chosen
python3 term_years.py > ../.data/m2b/term_years.tsv
python3 -m pytest test_m2b.py -q
```

## Acceptance

Rows marked (pilot) run on the real corpus; the rest use stub corpora built in the tests with
`FORESIGHT_DATA`, `FORESIGHT_M2B_DIR`, `FORESIGHT_THEMES` and `FORESIGHT_M2_DIR` (the row's stub
`theme_terms.csv`, and round 1's `protocol.json` for sweep rows) pointing at a temp folder, set before `tune`
and `growth` are imported (or `tune.M2_DIR` and `tune.THEMES` monkeypatched). Unless a row says
otherwise, a stub corpus has, in each of w1, w2 and w3, 10-Ks of 100 companies that use none of the row's
phrases, and in w0 the row's documents plus 10-Ks of 100 other such companies; the run is
`--from 2010-03-07 --to 2010-03-07`; every stub company has a `company_sic` row (`''` unless said).

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | (pilot) `candidates.db` for 2006-01-01 to 2014-12-28 | `growth.py sweep` | Exit 0, last line `chosen: <id>` with `<id>` one of the 48 grid ids, and `m2b_growth/protocol.json` exists | unit |
| AC-2 | (pilot) After AC-1 | `replay.py check --run-id m2b-chosen` | Prints `leak: 0` and `budget: 0`, exits 0 | unit |
| AC-3 | (pilot) The same inputs | `growth.py sweep` twice, removing `protocol.json` and `runs/m2b-chosen` in between | The two `sweep.csv` files are byte-identical | unit |
| AC-4 | w0 holds one text containing "smart grid", filed 2009-06-01 under CIKs 300, 200 and 100 (same bytes), plus "smart grid" in 4 other companies' 10-Ks; w1..w3 none | `growth_candidates.py run` | The "smart grid" row has `c0` 5 | unit |
| AC-5 | As AC-4, but the copy under CIK 300 has one extra space | `growth_candidates.py run` | The "smart grid" row has `c0` 6 | unit |
| AC-6 | "wind energy" used by 9 companies in w0, 6 in w1, 4 in w2, 3 in w3 (each window 100 other companies) | `growth_candidates.py run` | Row ("wind energy", 9, 6, 4, 3) | unit |
| AC-7 | The `candidates.db` of AC-6 (`T` = 109, 106, 104, 103, so `g1` 1.3893, `g2` 1.9083, `g3` 2.3624) | `growth.flag` with `g1.5-y1-s1-off-growth` | No flag | unit |
| AC-8 | As AC-7 | `growth.flag` with `g1.5-y2-s1-off-growth`, then `g2.0-y2-s1-off-growth`, then `g2.0-y3-s1-off-growth` | One flag with `growth` 1.9083; no flag; one flag with `growth` 2.3624 | unit |
| AC-9 | Stub `candidates.db`, one week, `t0..t3` = 100, row "solar modules" `c0..c3` = 9, 6, 7, 3, `sic2` 5 | `growth.flag` with `g1.5-y3-s1-off-growth` | No flag (not steady: s1 < s2) | unit |
| AC-10 | Stub `candidates.db`, one week, `t0..t3` = 100, rows "sarbanes-oxley compliance" and "cloud services", both `c0..c3` = 9, 4, 2, 1, `sic2` 5 | `growth.flag` with `g1.5-y1-s1-off-growth`, then `g1.5-y1-s1-on-growth` | Two flags, then only "cloud services" | unit |
| AC-11 | Stub `candidates.db`, one week, `t0..t3` = 100: A `c0..c3` = 8, 2, 1, 0, `sic2` 2 (g1 3.0); B 9, 4, 2, 1, `sic2` 9 (g1 2.0); C 9, 3, 2, 1, `sic2` 9 (g1 2.5) | `growth.flag` with `g1.5-y1-s1-off-growth`, then `g1.5-y1-s1-off-sic2` | A, C, B; then C, B, A | unit |
| AC-11b | Stub `candidates.db`, one week, `t0..t3` = 100, rows D (`sic2` 4) and E (`sic2` 5), both `c0..c3` = 9, 4, 2, 1 | `growth.flag` with `g1.5-y1-s5-off-growth` | Only E | unit |
| AC-12 | Flag "smart meters" at 2008-03-02; `crossings` holds ("smart meters", 2010-06-06, 1) | `growth.metrics` | `precision_hits` 1 | unit |
| AC-13 | As AC-12 but the crossing is on 2011-03-06 (1,099 days later) | `growth.metrics` | `precision_hits` 0 | unit |
| AC-14 | As AC-12 plus an earlier row ("smart meters", 2007-09-02, 1) | `growth.metrics` | `precision_hits` 0 | unit |
| AC-15 | "data analytics" in 6, 11, 9, 13 of exactly 1,000 w0 filers in four consecutive weeks (the stub adds and drops other filers to keep `T0` at 1,000) | `growth_candidates.py run --from <week 1> --to <week 4>` | `crossings` for the phrase is exactly (week 2, 1), (week 3, 0), (week 4, 1) | unit |
| AC-15b | "data analytics" in 12 of exactly 1,000 w0 filers in the first replayed week | `growth_candidates.py run` for that one week | `crossings` holds (that week, 1) for it | unit |
| AC-15c | Flag "smart meters" at 2008-03-02 (rank 1 of its quarter); a tuning theme matching it launches 913 days later, then (second call) 1,099 days later | `growth.metrics` | `precision_strict` 1.0, then 0.0 | unit |
| AC-16 | Sweep rows at grid places 3 (`g2.0-y1-s1-on-growth`) recall 0.538 precision 0.250, 7 (`g2.0-y1-s5-on-growth`) recall 0.462 precision 0.310, 9 (`g2.0-y2-s1-off-growth`) recall 0.385 precision 0.400; the other 45 rows recall 0.000, precision empty | `growth.choose` | `g2.0-y1-s5-on-growth` | unit |
| AC-17 | All 48 rows below precision 0.300; places 4 (`g2.0-y1-s1-on-sic2`) and 12 (`g2.0-y2-s1-on-sic2`) share the highest recall and lead, precision 0.100 and 0.200 | `growth.choose` | `g2.0-y2-s1-on-sic2` | unit |
| AC-18 | `--to 2015-01-04` | `growth_candidates.py run` | Exit 2, prints `test window starts 2015-01-01: replay it in M3`, no `candidates.db` | unit |
| AC-19 | Stub windows taken relative to 2014-12-28 (100 companies each, none using "fuel cells"), plus 10-Ks published 2015-02-01 using "fuel cells" in 50 other companies | `growth_candidates.py run --from 2014-12-28 --to 2014-12-28` | No `candidates` or `crossings` row mentions "fuel cells"; `weeks.t0` is 100 | unit |
| AC-20 | `protocol.json` exists | `growth.py sweep` | Exit 2, prints `protocol.json exists`, file unchanged | unit |
| AC-20b | No `protocol.json`, no `runs/m2-b1` | `growth.py sweep` | Exit 2, prints `run m2-b1 missing`, no `protocol.json` | unit |
| AC-20c | `candidates.db` exists | `growth_candidates.py run` | Exit 2, prints `candidates.db exists`, file unchanged | unit |
| AC-21 | (pilot) After AC-1 | Read `protocol.json` | Keys exactly `b1`, `chosen`, `commit`, `counted_test_runs_allowed`, `go_threshold`, `grid`, `m2_chosen`, `parameters`, `terms_sha256`, `themes_sha256`, `tuning`; `terms_sha256` and `themes_sha256` equal round 1's; `parameters.legal_tokens_sha256` equals `sha256sum legal_tokens.txt` | unit |
| AC-22 | The stub corpus of AC-6, plus a stub `runs/m2-b1/flags.jsonl` and `FORESIGHT_M2_DIR` holding round 1's `protocol.json` and `theme_terms.csv` | `growth_candidates.py run` and `growth.py sweep` in one subprocess printing `sorted(sys.modules)` | None of `arp`, `fastembed`, `anthropic`, `google.genai`, `openai`, `psycopg`, `sqlalchemy` | unit |
| AC-23 | The M2b build | `git diff --name-only 60bdfb4...HEAD` | Every path starts with `lab/early-warning/`; none starts with `lab/early-warning/m0_ground_truth/`, `lab/early-warning/m1_corpus_replay/` or `lab/early-warning/m2_tuning/` | unit |
| AC-24 | (pilot) `corpus.db` | All M2b commands ran | The sha256 over the lines `<doc_id>\t<published_at>\n` of `documents` rows published before 2015-01-01, ordered by `doc_id`, is `53b18db10692e061b07d7b2cbeecb6f5fb17e4706364b2f5ddc214779ec2d78d` (92,529 rows, taken 2026-12-08 before the build), and the table list is `company_sic`, `documents`, `fetched_filings`, `ingest_skips` | unit |
| AC-25 | (pilot) After AC-1 | Read `m2b_growth/README.md` | It has the nine headings of Design §10 in order, the four lines of `tune.go_lines` on `protocol.json`, and a Sweep table whose 48 data rows equal `sweep.csv` cell for cell | unit |
| AC-26 | Stub corpus: "wind turbine" in 10-Ks published in 2005 by 3 filers (one text co-filed under CIKs 100 and 101, so 4 CIKs) and in 2006 by 1 filer; "non-nuclear" in one 2005 10-K | `term_years.py` with stub themes "Wind energy" (term `wind turbine`) and "Uranium and nuclear" (term `nuclear`) | The "Wind energy" line has 3 under 2005 and 1 under 2006; "Uranium and nuclear" has 0 under 2005 | unit |

Must not change: round 1's protocol and runs (AC-23), the pre-2015 corpus (AC-24), M1 and M2 code (AC-23).
