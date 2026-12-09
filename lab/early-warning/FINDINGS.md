# Early warning before the market: findings and stop (2026-12-09)

Plan: "Themen-Frühwarnung vor dem Markt" (https://claude.ai/artifact/KXxYT9CagXMYzcJ9TbW1kf).
The owner stopped the work on 2026-12-09 (card "Frühwarnung hier anhalten") after three tuning rounds.
The counted test run (M3) was **not** run: the 30 test themes and the test window 2015-2023 are untouched
and can still serve a future protocol.

## Question

Can a radar without a language model flag an investment theme at least 3 months before the first thematic
US ETF prospectus? The go bar (realistic, chosen by the owner): Recall@3M 50 %, median lead 6 months,
Precision@10 30 %, lift 10 points over the plain burst rule.

## What was built (PR #16, `lab/early-warning/`)

| step | folder | result |
|---|---|---|
| M0 ground truth | `m0_ground_truth/` | 448 thematic ETFs, 48 dated themes: 13 tuning (2007-14), 30 test (2015-23), 5 already on the market |
| M1 corpus + replay | `m1_corpus_replay/` | 10-K Item 1 fiscal 2002-2019 (EDGAR-CORPUS), weekly point-in-time replay, leak test 0 (gate G1) |
| M2 round 1 | `m2_tuning/` | 36 settings of the burst rule: **3 of 13** themes, precision 0.004 (gate G2) |
| M2b round 2 | `m2b_growth/` | co-filed texts as one filer, steady growth over 1-3 years, legal stoplist, 48 settings: **2 of 13**, precision 0.192 by adoption (gate G2b) |
| M3 part A | `m3_test/` | test corpus: 10-K Item 1 filed 2021-2023 from EDGAR (11,773 new), parity with EDGAR-CORPUS median 0.851, SIC codes, 8-Ks removed; `run.py` built and tested, not run |

## Round 3 probes (tuning data only, not committed)

Three ranking ideas, each scored on round 2's candidate table with the same budget (20 flags per quarter):

| idea | best result |
|---|---|
| growth measured against last year's industry mix (SIC groups) | 0-1 of 13; only macro events (TARP, FDIC programmes) stay above 1.5x |
| steady growth over 2-3 years, ranked by the weakest year | 3 of 13, precision 0.09 |
| only phrases with a word used by under 1-8 % of filers in 2003-05 ("new vocabulary") | 1-4 of 13 (4 in one of 16 variants), precision at most 0.06 |

## Why it stops at 2-4 of 13

1. **Six themes never rise in 10-K Item 1 before their ETF** (luxury, agriculture, uranium, rare earths,
   lithium, robotics), so about 7 of 13 is the ceiling of this source.
2. **The reachable themes grow slowly**, 1.1-1.5x a year (wind 26 -> 66 filers 2003-07, cybersecurity 21 -> 144
   2003-12). Wind terms are candidates from 2006 (ETF 2008-05) but never reach a quarter's top 20.
3. **What grows faster is not a theme**: shifts in who files (reverse mergers and shell companies 2009,
   blank-check companies 2007), new rules (Sarbanes-Oxley, accounting codification, Dodd-Frank) and macro
   events (TARP). No count-based rule tried separates these from themes without reading the text.

## What would be needed to go on

- A second source with earlier, more specific technical language. Patents (PatentsView) were the next
  candidate; they now need a USPTO Open Data Portal API key.
- Or semantic filtering (a language model or embeddings deciding "is this a theme"), which the plan ruled out
  for detection because of hindsight; it would need a model with a training cut-off before each test year.

## Reusable pieces

- `m1_corpus_replay/corpus.db` builder and point-in-time replay (no document after `as_of` is read).
- `m0_ground_truth/themes.csv`: first thematic ETF prospectus per theme, a dated ground truth for any
  future theme-detection test.
- `m3_test/edgar10k.py`: 10-K Item 1 from EDGAR for years EDGAR-CORPUS does not cover.
- `m2b_growth/term_years.py`: filers per year using a theme's terms, a quick check whether a source can see a
  theme at all.
