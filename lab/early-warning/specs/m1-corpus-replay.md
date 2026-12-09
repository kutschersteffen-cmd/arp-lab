# M1: point-in-time corpus and radar replay without a model

Status: Approved by Steffen (card, 2026-12-08)
Plan: "Themen-Frühwarnung vor dem Markt" (https://claude.ai/artifact/KXxYT9CagXMYzcJ9TbW1kf), milestone M1, gate G1.
Folder: `lab/early-warning/m1_corpus_replay/`. Lab process: short spec, build, own eval; no holdouts.

## Goal

A corpus in which every document carries the date it became public, and a weekly replay that, for any past
week, sees only documents up to that week and flags phrases that suddenly spread across companies. No
language model and no embedding model take part in detection, so a flag cannot come from hindsight.
M1 proves the machinery on a pilot: no leaks, same input gives the same flags, and measured ingest and
replay cost so M1b can be sized.

## Non-goals

- PatentsView, OpenAlex and GDELT adapters; 10-Ks filed 2021-2024; 8-Ks outside 2015 Q1 (all M1b).
- Matching flags to ETF themes, metrics, baselines, the report against the ground truth (M2/M3).
- Replaying any week of the test window 2015-2024 (M3, after parameters are registered).
- Naming flags with a model, embeddings, clustering (later variants; detection here is counts only).
- Any change outside `lab/early-warning/`.

## Scope of the pilot

- **10-K Item 1 (business description), fiscal years 2002-2019 (filed about 2003-2020)**, from the public EDGAR-CORPUS dataset
  (`eloukas/edgar-corpus` on Hugging Face, Apache-2.0). Its records carry `cik`, `year` and `section_1`.
  `year` is the fiscal year of the report, not the filing year: `1527599_2015` says "As of December 31, 2015"
  and was filed 2016-03-30. They are streamed with stdlib `urllib`
  line by line from `<FORESIGHT_HF_BASE>/<year>/<split>.jsonl`
  for the splits `train`, `validate` and `test`; only `section_1` is kept. A record with an empty
  `section_1` is skipped and counted as `skipped_empty` before dating is tried; only non-empty records can
  count as `skipped_no_filing_date`.
- **8-K Exhibit 99 (press releases), filed 2015 Q1**, from the EDGAR archive, to measure speed and size.
  This is corpus only: the replay stops before 2015, so these documents are not replayed in M1.
- **Replay runs only up to 2014-12-31** (tuning window).

## Design

All code is stdlib-only Python 3.12 in `lab/early-warning/m1_corpus_replay/`; no requirements file.
`lab/early-warning/.gitignore` gets the line `.data/`. The data folder is env `FORESIGHT_DATA`, default
`Path(__file__).resolve().parent.parent / ".data"` (that is `lab/early-warning/.data/`).
Network bases are settings so tests can point them at local stub files: env `FORESIGHT_HF_BASE` (default
`https://huggingface.co/datasets/eloukas/edgar-corpus/resolve/main`) and env `FORESIGHT_EDGAR_BASE`
(default `https://www.sec.gov/Archives`); a base starting with `/` is read as a local folder with the same
relative paths. A missing `form.idx` or split file (HTTP 404, or no file under a local base) counts as empty.

**Dates.** `published_at` is an ISO date `YYYY-MM-DD` with no time: the "Date Filed" of the filing in the
EDGAR full index (`<FORESIGHT_EDGAR_BASE>/edgar/full-index/<year>/QTR<n>/form.idx`). SEC's quarterly files
for 2012 Q2-Q4 are empty (found during the build), so a quarter whose `form.idx` has no rows is read from the
daily indexes `edgar/daily-index/<year>/QTR<n>/form.YYYYMMDD.idx` listed in that folder's `index.json`;
their `YYYYMMDD` dates are written as `YYYY-MM-DD`.

**10-K dating.** A 10-K record of CIK `c` and fiscal year `y` gets the latest "Date Filed" in year `y + 1`'s
four `form.idx` files among rows with CIK `c` and form `10-K`, `10-K405`, `10-KSB` or `10-KT`. No such row:
the record is skipped and counted as `skipped_no_filing_date` (no fallback to year `y`, which could pick the
previous year's report). Why: a report for fiscal year `y` is filed after that year ends, so in `y` (fiscal
year ending mid-year) or `y + 1` (most companies). Taking the last filing of `y + 1` is never early as
long as the `y` report was filed by the end of `y + 1`; a report filed even later is dated early. Companies
that file their `y` report within `y` get the date of their next report, up to a year late; `form.idx`
cannot tell them apart. The README names both limits and counts records whose CIK has more than one
matching row in `y + 1`. `--from` and `--to` of `ingest-10k` are
fiscal years, so `--to 2019` also reads the 2020 index. `company` is that `form.idx` row's Company Name and
`url` is `https://www.sec.gov/Archives/` + its File Name.

**8-K fetch.** The rows of `form.idx` for the quarter whose form is exactly `8-K` (no `8-K/A`), grouped by
accession: each accession is fetched once, and its documents take `cik`, `company` and `url` from the
group's first row in `form.idx` order; per filing one request for its complete submission
`.txt` (the path in `form.idx`). Every `<DOCUMENT>` whose `<TYPE>` starts with `EX-99` becomes one corpus
document; others are dropped. The `<TEXT>` wrapper is removed. A document whose text contains `<html` (any case) is HTML and is reduced
to text with stdlib `html.parser` (each tag replaced by one space, entities decoded); others are kept as they are. Whitespace is
collapsed to single spaces and stripped at both ends in both cases. `published_at` is the filing's "Date Filed"; `company` and `url` come from the
`form.idx` row. An EX-99 whose text is empty after cleanup is not
stored and is counted as `skipped_empty`; `ingest-8k` keeps one `ingest_skips` row per quarter, stored as
(`8k_ex99`, `<year> * 10 + <quarter>`), with `skipped_no_filing_date` 0. `ingest-8k` skips a filing whose accession is in table `fetched_filings(accession TEXT
PRIMARY KEY)`; the row is written after that filing's documents are stored, also when it had no EX-99.

**SEC fair access.** Every request to `FORESIGHT_EDGAR_BASE` (both ingest commands, `form.idx` included)
sends the User-Agent from env `FORESIGHT_SEC_UA` (default `arp-lab research contact@example.com`), with at most 4 requests at once and at most
8 per second overall. 429 and 5xx answers and network errors are retried, up to 4 tries with backoff
`0.15 + 2 * attempt` seconds; 404 counts as empty; any other error, or a 4th failure, ends the command with
exit 1 and the URL on stderr.

**Corpus** (`corpus.py`): SQLite file `corpus.db` in the data folder (env `FORESIGHT_DATA`, default
`lab/early-warning/.data/`). Table `documents(doc_id TEXT PRIMARY KEY, source TEXT, published_at TEXT,
cik TEXT, company TEXT, url TEXT, licence TEXT, text BLOB)`, text zlib-compressed.
- `doc_id` = `10k:<cik>:<year>` or `8k:<accession>:<sequence>`, with `<accession>` as in the
  `form.idx` File Name, dashes kept (e.g. `8k:0001193125-15-012345:2`), and `<sequence>` the document's
  `<SEQUENCE>` value in the submission.
- Table `ingest_skips(source TEXT, year INTEGER, skipped_no_filing_date INTEGER, skipped_empty INTEGER,
  PRIMARY KEY (source, year))`; each ingest replaces the row of each year it processed.
- `source` = `10k_item1` or `8k_ex99`; `licence` = `SEC public data; EDGAR-CORPUS Apache-2.0` or
  `SEC public data`; `url` = the filing's archive URL.
- `read(as_of: date, since: date | None = None)` yields documents with `since <= published_at <= as_of`
  ordered by `published_at, doc_id`. It is the only way the replay reads documents.
- Ingest is resumable: an existing `doc_id` is skipped. Each ingest command ends with the line
  `<source>: <n> new`.
- `stats` prints one line `<source> <year> <count>` per source and `published_at` year with documents, sorted, then the
  lines `skipped_no_filing_date <n>` and `skipped_empty <n>`, each the sum over all `ingest_skips` rows.

**Phrases** (`phrases.py`):
- Text is lowercased and cut into segments at `.`, `!`, `?`, `;`, `:` and line breaks; n-grams never cross
  a segment.
- Tokens are matches of `[a-z0-9]+(?:-[a-z0-9]+)*` with at least 2 characters and at least one letter
  (`5g` and `covid-19` are tokens, `19` is not).
- Words are the matches of `[a-z0-9]+(?:-[a-z0-9]+)*` in a segment; text between matches is ignored. A word
  that is not a token (`s` in `company's`, `19`, `a`) ends the run of tokens like a segment boundary:
  "phase 3 trial" yields no phrase.
- Phrases are token 2-grams and 3-grams whose first and last token are not stopwords. The stopword list is
  scikit-learn's `ENGLISH_STOP_WORDS` (318 words, BSD-3), copied into `phrases.py` with its notice.
- A document contributes its set of distinct phrases.
- Phrase `a` is contained in phrase `b` when `a`'s tokens appear as a contiguous run in `b`'s tokens: "big
  data" is contained in "big data analytics", not in "big database"; "big analytics" is not contained in
  "big data analytics".
- The evidence sentence is cut from the original text (original case): split only at `.`, `!`, `?` and line
  breaks, the first sentence whose phrases (same rules as above) include the phrase, whitespace collapsed,
  first 300 characters.

**Weekly replay** (`replay.py`). Weeks end on Sunday. For the week with end date `as_of`:
- `now(p)` = distinct CIKs with a document containing `p` and `as_of - 363 days <= published_at <= as_of`.
- `prior(p)` = the same with `as_of - 727 days <= published_at <= as_of - 364 days`.
- `burst(p) = (now + 1) / (prior + 1)`, rounded to 4 decimals in the output.
- Boilerplate: `p` is skipped that week when `prior(p)` divided by the distinct CIKs with any document in the
  prior window (all sources) is greater than 0.20.
- Reading: each week the replay calls `read(as_of, since=previous as_of + 1 day)` (first week:
  `since = as_of - 727 days`), so it never holds a document dated after the week's `as_of`. `read()` is called
  exactly once per week. It keeps each document's `doc_id`, `published_at`, `url`, CIK, phrase set and
  zlib-compressed text in memory, drops documents older than `as_of - 727 days`, and cuts evidence sentences
  from that in-memory text. No phrase
  table is stored in `corpus.db`.
- When the prior window holds no documents, no phrase meets the rule that week.
- `p` meets the rule when `now >= 5`, `burst >= 3.0` and it is not boilerplate. The value 3.0 is a constant
  copied from the live radar's `RISING_AT` with a comment naming `arp.emerging_themes.radar.RISING_AT`;
  `replay.py` does not import `radar.py`.
- Folding is checked before the budget, so a phrase is folded and counted even when the quarter's budget is
  used up.
- Within a week, phrases meeting the rule are taken in order: highest unrounded `(now + 1) / (prior + 1)`, then
  highest `now`, then alphabetical (rounding applies only to the `burst` field written out). A phrase already flagged in the run is skipped. A phrase that contains or is contained in an
  earlier flag of the run (including one flagged earlier the same week) is folded: no line in `flags.jsonl`,
  no budget used. `folded` in `run.json` counts distinct phrases folded at least once in the run.
- Budget: at most 20 flags per calendar quarter; a week belongs to the quarter of its `as_of`. Once the
  quarter's 20 are used, further phrases that week and later weeks of the quarter are not flagged then; they
  can flag in a later quarter if they still meet the rule there.
- One `flags.jsonl` line per flag: `run_id`, `week` (ISO week `YYYY-Www`), `as_of`, `phrase`, `now`,
  `prior`, `burst`, `evidence`: the first 3 documents of the `now` window containing `p`, ordered by `published_at`, then
  `doc_id`
  (`doc_id`, `published_at`, `url`, `sentence`).
- Output folder `<data>/runs/<run_id>/` with `flags.jsonl` and `run.json` (parameters, documents read,
  `folded`, start and end time, git commit of the lab).
- The replay imports no package from `backend/` at all, so it opens no Postgres connection and cannot touch
  the live radar.

**Commands**
- `python3 corpus.py ingest-10k --from 2002 --to 2019`
- `python3 corpus.py ingest-8k --quarter 2015Q1`
- `python3 corpus.py stats`
- `python3 replay.py run --from 2006-01-01 --to 2014-12-28 --run-id <id>`. `--from` and `--to` must be
  Sundays, else exit 2 with `<date> is not a Sunday`. An existing run folder: exit 2 with `run <id> exists`.
  `--to` on or after 2015-01-01: exit 2 with `test window starts 2015-01-01: replay it in M3`. In every
  exit-2 case no run folder is written.
- `python3 replay.py check --run-id <id>` prints exactly two lines, `leak: <n>` (flags with an evidence
  `published_at` after their `as_of`) and `budget: <n>` (quarters with more than 20 flags), and exits 0 when
  both are 0, else 1.

**Report** (`lab/early-warning/m1_corpus_replay/README.md`): the `stats` output as a table, ingest speed in
documents per hour per source, disk use of `corpus.db` in MB, wall time of the full replay 2006-01-01 to
2014-12-28 and its peak resident memory in MB, flags per quarter of that run, the run ids, the verbatim output of `replay.py check` for the run
(AC-2) and for an edited copy (AC-13), the result of the AC-3 comparison, and the extrapolated time, disk and memory for M1b (all 8-Ks 2005-2024
and 10-Ks to 2024). Gate G1 = AC-2, AC-3, AC-13 and AC-22 pass on the pilot corpus, and AC-1, AC-4 and AC-14 pass on their
test corpora.

## Acceptance

Rows AC-5 to AC-9, AC-17 and AC-25 use a small test corpus and replay one week: `--from` = `--to` = Sunday
2010-03-07. In each, the prior window (2008-03-10 to 2009-03-08) holds documents from 30 companies,
unless the row says otherwise.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | A corpus with documents published 2010-03-01, 2010-03-07 and 2010-03-08 | `read(date(2010, 3, 7))` | Returns exactly the first two documents, in date order | unit |
| AC-2 | The pilot corpus and the run `--from 2006-01-01 --to 2014-12-28` | `replay.py check --run-id <id>` | Prints `leak: 0` and `budget: 0`, exits 0 | unit |
| AC-3 | The same corpus and the same parameters | `replay.py run` twice with different run ids | The two `flags.jsonl` files are byte-identical after dropping the `run_id` field from every line | unit |
| AC-4 | The test corpus of AC-5 | `replay.py run` in a subprocess that then prints `sorted(sys.modules)` | None of `arp`, `fastembed`, `anthropic`, `google.genai`, `openai`, `psycopg`, `sqlalchemy` (or a submodule of them) is in the list | unit |
| AC-5 | 6 companies use "big data" from 2009-03-09 to 2010-03-07, 1 company used it in the prior window | Replay | `flags.jsonl` has one line with `phrase` "big data", `now` 6, `prior` 1, `burst` 3.5 | unit |
| AC-6 | As AC-5, but 5 companies used "big data" in the prior window | Replay | No line with `phrase` "big data" (burst 7/6 < 3.0) | unit |
| AC-7 | 25 phrases with no shared tokens each meet the rule in the week ending 2010-03-07, with distinct bursts 3.0 to 27.0 | Replay | `flags.jsonl` has exactly 20 lines, the 20 phrases with the highest bursts | unit |
| AC-8 | "big data" (burst 5.0) and "big data analytics" (burst 4.0) both meet the rule that week; "data analytics" is used by 10 companies in the prior window, so it does not meet the rule | Replay | One line, for "big data"; `run.json` has `folded` 1 | unit |
| AC-9 | Prior window holds 100 companies, 21 use phrase "smart grid", and "smart grid" otherwise meets the rule (`now` 70) | Replay | No line for "smart grid" | unit |
| AC-10 | `replay.py run --from 2014-12-07 --to 2015-01-04 --run-id t` | Command runs | Exit 2, prints `test window starts 2015-01-01: replay it in M3`, no folder `runs/t` | unit |
| AC-11 | EDGAR-CORPUS stub records for CIK 123 and 456, year 2010, and a 2011 `form.idx` stub with CIK 123 `10-K405` 2011-03-10 and `10-K` 2011-06-01; a first `ingest-10k --from 2010 --to 2010` stored 1 document | The same command again | Its last line is exactly `10k_item1: 0 new` | unit |
| AC-12 | As AC-11 | The same command again | The `documents` row count is the same before and after | unit |
| AC-13 | The run of AC-2, with one evidence `published_at` in `flags.jsonl` edited to the day after its `as_of` | `replay.py check` | Prints `leak: 1`, exits 1 | unit |
| AC-14 | The test corpus of AC-5 plus 3 more companies using "big data" with `published_at` 2010-03-08 | Replay of the week ending 2010-03-07 | The "big data" line has `now` 6 | unit |
| AC-15 | A `flags.jsonl` edited to hold 21 flags with `as_of` in 2010 Q1 | `replay.py check` | Prints `budget: 1`, exits 1 | unit |
| AC-16 | `form.idx` stubs: for 2004, CIK 123 `10-K` filed 2004-03-15 and CIK 456 `10-K` filed 2004-03-20; for 2005, CIK 123 `10-K405` filed 2005-03-10 and `10-K` filed 2005-06-01, no row for CIK 456; EDGAR-CORPUS stub records for CIK 123 and 456, year 2004; `FORESIGHT_HF_BASE` and `FORESIGHT_EDGAR_BASE` point at the stub folders | `ingest-10k --from 2004 --to 2004` | `doc_id` `10k:123:2004` has `published_at` 2005-06-01; no document for CIK 456; `stats` prints `skipped_no_filing_date 1` | unit |
| AC-17 | As AC-9, but 20 of the 100 prior companies use "smart grid" | Replay | One line for "smart grid" | unit |
| AC-18 | Stub folders as in AC-16; an 8-K submission with documents `8-K` (sequence 1), `EX-99.1` (sequence 2, text `<html><body><p>R&amp;D</p><p>growth</p></body></html>`), `EX-99.2` (sequence 3, text) and `EX-10.1` (sequence 4), listed in `form.idx` as filed 2015-02-02 | `ingest-8k --quarter 2015Q1` | Exactly 2 documents `8k:<accession>:2` and `8k:<accession>:3` with `published_at` 2015-02-02; the EX-99.1 document's text is exactly `R&D growth` | unit |
| AC-19 | A corpus with 3 10-Ks with `published_at` in 2010, 2 in 2011, 1 8-K in 2015 and no skips | `corpus.py stats` | Prints exactly `10k_item1 2010 3`, `10k_item1 2011 2`, `8k_ex99 2015 1`, `skipped_no_filing_date 0`, `skipped_empty 0` | unit |
| AC-20 | `replay.py run --from 2010-03-06 --to 2010-03-07 --run-id t` | Command runs | Exit 2, prints `2010-03-06 is not a Sunday`, no folder `runs/t` | unit |
| AC-21 | A run folder `runs/t` exists | `replay.py run ... --run-id t` | Exit 2, prints `run t exists`, the folder is unchanged | unit |
| AC-22 | The pilot is built and replayed | Read `m1_corpus_replay/README.md` | It holds the `stats` table matching `corpus.py stats` line for line, documents per hour per source, `corpus.db` size in MB, the replay's wall time and peak memory, flags per quarter, the run ids, the `check` outputs for AC-2 and AC-13, the AC-3 comparison result, and the M1b extrapolation | unit |
| AC-23 | The M1 PR | `git diff --name-only origin/main...HEAD` | Every path starts with `lab/early-warning/` | unit |
| AC-24 | The text `Big data; database. 5G and covid-19 in 19 sites` | Its phrases are taken | The set is exactly {`big data`, `5g and covid-19`} | unit |
| AC-25 | "big data" (burst 5.0) and "big database" (burst 4.0) both meet the rule in the week ending 2010-03-07 | Replay | Two lines, one for each phrase; `run.json` has `folded` 0 | unit |
| AC-26 | The text `The company's cloud services & research and development` | Its phrases are taken | The set is exactly {`cloud services`, `services research`, `cloud services research`, `research and development`} | unit |
| AC-27 | Stub folders as in AC-16; the 2012 QTR1 `form.idx` has no rows, and the 2012 QTR2 daily index `form.20120402.idx` (listed in `index.json`) has CIK 123 `10-K` filed `20120402`; EDGAR-CORPUS stub record for CIK 123, year 2011 | `ingest-10k --from 2011 --to 2011` | `doc_id` `10k:123:2011` has `published_at` 2012-04-02 | unit |

Must not change: everything outside `lab/early-warning/` (AC-23); the live radar and its tables (AC-4: the
replay loads no `arp` module and no Postgres driver; `sqlite3` for `corpus.db` is expected).
