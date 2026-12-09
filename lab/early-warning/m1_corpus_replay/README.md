# M1 pilot: point-in-time corpus and model-free replay

Spec: [`../specs/m1-corpus-replay.md`](../specs/m1-corpus-replay.md). Plan milestone M1, gate G1.

## Result (2026-12-08)

**Gate G1 passes.**

| row | where | result |
|---|---|---|
| AC-1, AC-4, AC-14 | `test_m1.py` (24 tests) | pass |
| AC-2 (no document after `as_of`) | `replay.py check --run-id pilot-1` | `leak: 0` |
| AC-13 (at most 20 flags per quarter) | same check | `budget: 0`, 20 in each of 36 quarters |
| AC-3 (same input, same flags) | `pilot-1` vs `pilot-2` | 720 of 720 lines identical |
| AC-22 (check catches a leak) | `pilot-1-leak`, one evidence date moved past `as_of` | `leak: 1`, exit 1 |

The replay works and is honest. What it flags is not yet useful: see the replay section.

## How to run

```bash
cd lab/early-warning/m1_corpus_replay
python3 corpus.py ingest-10k --from 2002 --to 2019   # ~10 min, EDGAR-CORPUS + EDGAR full index
python3 corpus.py ingest-8k --quarter 2015Q1          # ~42 min at 8 requests/s; rerun resumes
python3 corpus.py stats
python3 replay.py run --from 2006-01-01 --to 2014-12-28 --run-id pilot-1
python3 replay.py check --run-id pilot-1
python3 -m pytest test_m1.py -q                       # 24 tests, < 1 s
```

Data lands in `lab/early-warning/.data/` (git-ignored). Stdlib only, Python 3.12.

## Corpus

`corpus.py stats` on the pilot corpus:

| source | year (published) | documents |
|---|---|---|
| 10k_item1 | 2003 | 7,674 |
| 10k_item1 | 2004 | 7,479 |
| 10k_item1 | 2005 | 7,819 |
| 10k_item1 | 2006 | 7,710 |
| 10k_item1 | 2007 | 7,680 |
| 10k_item1 | 2008 | 7,444 |
| 10k_item1 | 2009 | 8,390 |
| 10k_item1 | 2010 | 8,257 |
| 10k_item1 | 2011 | 7,852 |
| 10k_item1 | 2012 | 7,673 |
| 10k_item1 | 2013 | 7,342 |
| 10k_item1 | 2014 | 7,209 |
| 10k_item1 | 2015 | 7,020 |
| 10k_item1 | 2016 | 6,731 |
| 10k_item1 | 2017 | 6,366 |
| 10k_item1 | 2018 | 6,352 |
| 10k_item1 | 2019 | 6,207 |
| 10k_item1 | 2020 | 6,078 |
| 8k_ex99 | 2015 | 13,311 |

Skipped records: 6,849 10-K records with no filing in `y + 1` (`skipped_no_filing_date`), 8,395 empty Item 1 sections (`skipped_empty`).

| | 10-K Item 1 | 8-K EX-99 (2015 Q1) |
|---|---|---|
| documents | 131,283 | 13,311 (from 18,746 filings) |
| ingest time | 577 s for fiscal 2002-2019, plus 171 s to refill fiscal 2011 from daily indexes | 2,501 s (two runs; one stop after 4 failed tries, the rerun resumed) |
| speed | about 800,000 documents per hour (bulk download) | about 27,000 filings or 19,000 documents per hour (8 requests per second) |
| compressed text | 1,481 MB (11.5 KB per document) | 198 MB (14.9 KB per document) |

`corpus.db` with both sources: 1,754 MB.

**Found while building:** SEC's quarterly `full-index` files for 2012 Q2, Q3 and Q4 are empty (457 bytes, header
only; every other quarter 2003-2021 is 26-56 MB). Without a fix, 2,817 fiscal-2011 10-Ks had no date and 2012
looked like a year with 30 % fewer filers, which inflates bursts in 2013. The ingest now falls back to the
daily indexes listed in the quarter's `index.json` (AC-27); after the refill 2012 has 7,673 documents.

## Replay 2006-01-01 to 2014-12-28

Run `pilot-1` (commit 2a1c400): 84,826 documents read, 720 flags, 795 more folded into a longer phrase.
Wall time 4,810 s with `pilot-2` running in parallel, peak memory 4.9 GB.

What the flags show (tuning window, so looking is allowed):

- **Boilerplate wins.** Most flags are regulation and accounting language that every filer adopts at once:
  Sarbanes-Oxley and COSO wording, SFAS 123R, the American Jobs Creation Act, "troubled asset" in 2009.
- **Batch filings.** 292 of 720 flags sit in groups of 5 or more flags with the same week and the same counts,
  a sign of near-identical filings (fund families, sister companies, the same law firm's text).
- **A few theme-like phrases do appear:** "effects of hydraulic" (fracking, 2012-07), "american clean" (energy
  bill, 2010), "levels of recycled".

Inputs for M2 tuning, from tuning data only: drop near-duplicate documents and filer batches before counting;
a stoplist of legal and accounting phrases built from 2006-2014; require spread across industries (SIC codes).

## Known limits

- Dating rule: a 10-K of fiscal year `y` gets the latest 10-K-family filing of its CIK in `y + 1`. Companies
  that file within `y` (fiscal year ending mid-year) are dated up to a year late; a report filed after the end
  of `y + 1` would be dated early. CIKs with more than one 10-K-family row in `y + 1`, between 17 and 158
  per fiscal year, 2002-2019 (ingest log).
- EDGAR-CORPUS ends with fiscal 2020; 10-Ks from fiscal 2020 on need our own fetcher (M1b).
- Phrases are counted per company and window, not per document, so one prolific filer counts once.

## Extrapolation to M1b (all 8-Ks 2005-2024, 10-Ks to 2024)

| | M1 pilot | M1b estimate |
|---|---|---|
| 8-K filings | 18,746 (one quarter) | about 1.5 million (2005-2024) |
| 8-K fetch time at 8 requests per second | 42 min | 42-56 h |
| EX-99 documents | 13,311 | about 1 million |
| disk | 198 MB | about 16 GB |
| 10-K fiscal 2020-2023 | not in EDGAR-CORPUS | own fetcher, about 24,000 filings, about 1 h |

Replay memory would grow about tenfold with all 8-Ks and not fit in 15 GB. M1b needs a leaner replay first:
phrase sets per company and window bucket (unions) or integer phrase ids instead of strings.
