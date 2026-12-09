# M2: radar tuned on 2007-2014, protocol registered

Spec: [`../specs/m2-tuning.md`](../specs/m2-tuning.md). Plan milestone M2, gate G2.

## Result (2026-12-08)

**Gate G2 passes**: `protocol.json` is committed; AC-1 (B1 reproduces M1's `pilot-1` line for line), AC-2
(`leak: 0`, `budget: 0`), AC-3a and AC-19a-c hold.

**The radar is far below the go threshold on tuning data.** The chosen setting `r3.0-s1-n1.00-sic2` (M1 rule,
ranked by number of industries) flags 3 of 13 tuning themes at least 3 months early; the plain M1 rule (B1)
flags none. Precision@10 is 1 hit in 240.

```
go: no recall_3m 0.231 >= 0.5
go: yes median_lead_months 15.6 >= 6.0
go: no precision_10 0.004 >= 0.3
go: yes lift_points 23.1 >= 10.0
```

90 % bootstrap intervals: Recall@3M 0.077-0.462, lift 7.7-46.2 points. Whether to go on to M3 with this
protocol is the owner's call.

## How to run

```bash
cd lab/early-warning/m2_tuning
python3 sic.py fetch                                        # see "Costs" for the bulk-file shortcut
python3 candidates.py run --from 2006-01-01 --to 2014-12-28 # 34 min
python3 tune.py sweep                                       # 22 min; writes sweep.csv, runs m2-b1/m2-chosen, protocol.json
python3 ../m1_corpus_replay/replay.py check --run-id m2-chosen
python3 -m pytest test_m2.py -q                             # 33 tests on stubs (+ AC-1 when the pilot sweep exists)
```

## Per tuning theme

| theme | first prospectus | B1 | chosen `r3.0-s1-n1.00-sic2` |
|---|---|---|---|
| Luxury | 2007-05-04 | missed | missed |
| Agriculture and food innovation | 2007-05-17 | missed | missed |
| Uranium and nuclear | 2007-05-17 | missed | missed |
| Solar energy | 2008-02-14 | missed | missed |
| Wind energy | 2008-05-23 | missed | missed |
| Smart grid and electrification | 2009-08-25 | missed | missed |
| Rare earths and critical metals | 2010-02-01 | missed | missed |
| Lithium and batteries | 2010-04-30 | missed | missed |
| Cloud computing | 2011-04-20 | missed | 2010-W39 "cloud computing", 6.5 months |
| Social media | 2011-07-22 | missed | 2010-W13 "social media", 15.6 months |
| Robotics and automation | 2013-08-06 | missed | missed |
| Cybersecurity | 2014-09-19 | missed | missed |
| Carbon and climate | 2014-09-24 | missed | 2010-W52 "proposed climate change", 44.7 months |

B1's only theme match is "daiichi nuclear" (2012-07, after the uranium ETF).

## Sweep (all 36 settings)

| setting | flags | recall_3m | themes_hit | median_lead_months | precision_10 | precision_hits | precision_taken | lift_points |
|---|---|---|---|---|---|---|---|---|
| r3.0-s1-n1.00-burst | 720 | 0.000 | 0 |  | 0.000 | 0 | 240 | 0.0 |
| r3.0-s1-n1.00-sic2 | 720 | 0.231 | 3 | 15.6 | 0.004 | 1 | 240 | 23.1 |
| r3.0-s1-n0.02-burst | 720 | 0.000 | 0 |  | 0.000 | 0 | 240 | 0.0 |
| r3.0-s1-n0.02-sic2 | 720 | 0.231 | 3 | 15.6 | 0.004 | 1 | 240 | 23.1 |
| r3.0-s1-n0.01-burst | 720 | 0.000 | 0 |  | 0.000 | 0 | 240 | 0.0 |
| r3.0-s1-n0.01-sic2 | 720 | 0.077 | 1 | 6.5 | 0.004 | 1 | 240 | 7.7 |
| r3.0-s3-n1.00-burst | 720 | 0.077 | 1 | 74.6 | 0.000 | 0 | 240 | 7.7 |
| r3.0-s3-n1.00-sic2 | 720 | 0.231 | 3 | 15.6 | 0.004 | 1 | 240 | 23.1 |
| r3.0-s3-n0.02-burst | 720 | 0.077 | 1 | 74.6 | 0.000 | 0 | 240 | 7.7 |
| r3.0-s3-n0.02-sic2 | 720 | 0.231 | 3 | 15.6 | 0.004 | 1 | 240 | 23.1 |
| r3.0-s3-n0.01-burst | 720 | 0.077 | 1 | 74.6 | 0.000 | 0 | 240 | 7.7 |
| r3.0-s3-n0.01-sic2 | 720 | 0.077 | 1 | 6.5 | 0.004 | 1 | 240 | 7.7 |
| r3.0-s5-n1.00-burst | 720 | 0.154 | 2 | 42.1 | 0.000 | 0 | 240 | 15.4 |
| r3.0-s5-n1.00-sic2 | 720 | 0.231 | 3 | 15.6 | 0.004 | 1 | 240 | 23.1 |
| r3.0-s5-n0.02-burst | 720 | 0.154 | 2 | 42.1 | 0.000 | 0 | 240 | 15.4 |
| r3.0-s5-n0.02-sic2 | 720 | 0.231 | 3 | 15.6 | 0.004 | 1 | 240 | 23.1 |
| r3.0-s5-n0.01-burst | 720 | 0.154 | 2 | 42.1 | 0.000 | 0 | 240 | 15.4 |
| r3.0-s5-n0.01-sic2 | 720 | 0.077 | 1 | 6.5 | 0.004 | 1 | 240 | 7.7 |
| r2.0-s1-n1.00-burst | 720 | 0.000 | 0 |  | 0.000 | 0 | 240 | 0.0 |
| r2.0-s1-n1.00-sic2 | 720 | 0.154 | 2 | 34.6 | 0.000 | 0 | 240 | 15.4 |
| r2.0-s1-n0.02-burst | 720 | 0.000 | 0 |  | 0.000 | 0 | 240 | 0.0 |
| r2.0-s1-n0.02-sic2 | 720 | 0.154 | 2 | 34.6 | 0.000 | 0 | 240 | 15.4 |
| r2.0-s1-n0.01-burst | 720 | 0.000 | 0 |  | 0.000 | 0 | 240 | 0.0 |
| r2.0-s1-n0.01-sic2 | 720 | 0.000 | 0 |  | 0.000 | 0 | 240 | 0.0 |
| r2.0-s3-n1.00-burst | 720 | 0.077 | 1 | 74.6 | 0.000 | 0 | 240 | 7.7 |
| r2.0-s3-n1.00-sic2 | 720 | 0.154 | 2 | 34.6 | 0.000 | 0 | 240 | 15.4 |
| r2.0-s3-n0.02-burst | 720 | 0.077 | 1 | 74.6 | 0.000 | 0 | 240 | 7.7 |
| r2.0-s3-n0.02-sic2 | 720 | 0.154 | 2 | 34.6 | 0.000 | 0 | 240 | 15.4 |
| r2.0-s3-n0.01-burst | 720 | 0.077 | 1 | 74.6 | 0.000 | 0 | 240 | 7.7 |
| r2.0-s3-n0.01-sic2 | 720 | 0.000 | 0 |  | 0.000 | 0 | 240 | 0.0 |
| r2.0-s5-n1.00-burst | 720 | 0.154 | 2 | 42.1 | 0.000 | 0 | 240 | 15.4 |
| r2.0-s5-n1.00-sic2 | 720 | 0.154 | 2 | 34.6 | 0.000 | 0 | 240 | 15.4 |
| r2.0-s5-n0.02-burst | 720 | 0.154 | 2 | 42.1 | 0.000 | 0 | 240 | 15.4 |
| r2.0-s5-n0.02-sic2 | 720 | 0.154 | 2 | 34.6 | 0.000 | 0 | 240 | 15.4 |
| r2.0-s5-n0.01-burst | 720 | 0.154 | 2 | 42.1 | 0.000 | 0 | 240 | 15.4 |
| r2.0-s5-n0.01-sic2 | 720 | 0.000 | 0 |  | 0.000 | 0 | 240 | 0.0 |

All settings fill the budget (720 flags). Ranking by industries (`sic2`) helps most (3 themes); with the burst
ranking an industry floor lifts recall to 1 (`s3`) or 2 themes (`s5`); the share cap (`n0.02`, `n0.01`) never
helps and `n0.01` hurts the `sic2` ranking; `rising_at` 2.0 is never better than 3.0.

## Strongest flags in three sample quarters

B1 (`r3.0-s1-n1.00-burst`):
- 2007Q1: directors accepted; effective migration; impracticable to determine; plan transactions; various affiliate;
  additional amount related; agreements which effectively; analyses related; annual target; assess the operational
  (46-49 companies each, prior 0: batch filings).
- 2009Q3: emergency special assessment; noninterest-bearing transaction; temporary liquidity; bearing transaction
  deposit; collected on september; treasury announced; eesa was enacted; fixed rate cumulative; rate cumulative
  perpetual; coverage for non-interest (bank rescue language).
- 2011Q4: signed the dodd-frank; access by shareholders; act restructures; action against various; corporate
  governance revisions; changes the assessment; compensation and proxy; supervise and enforce; authority was
  taken; billing and related.

Chosen (`r3.0-s1-n1.00-sic2`):
- 2007Q1: school of management; drive new; annual installments; columbia south; caused by hurricane; plans to
  complete; pricing mechanisms; separate line; sought and obtained; second anniversary.
- 2009Q3: state of nevada; going concern; substantial doubt; economic climate; economic slowdown; reverse split;
  global economy; sole director; franchises concessions; trademarks licenses franchises.
- 2011Q4: proxy materials; laws that apply; domestic residents; facebook twitter; exceeding certain; issued prior;
  impact on operations; feasibility studies independent; seeking our participation; care reform legislation.

## Why it falls short (tuning data, allowed to look)

- **Most themes never burst.** Solar, wind, uranium, lithium, robots and luxury were already in hundreds of
  10-Ks before their ETF (solar 104 companies in 2006, 146 in 2007); their company count grows 1.3-1.5x a year,
  never 2-3x. A burst rule only sees words that are new (cloud computing 0 -> 72, smart grid 0 -> 30, social media
  9 -> 158).
- **New words are mostly legal, macro and filer-batch language.** About 38,000 phrases a week meet even the loose
  candidate rule; the budget of 20 a quarter goes to the loudest, which are laws (Dodd-Frank, EESA), crisis
  wording (going concern) and batches of near-identical filings.
- **Industry spread helps but is not a theme detector**: generic phrases spread across industries too.

## Costs

| step | time | memory | size |
|---|---|---|---|
| SIC codes, API | 2,500 CIKs in about 5 min (8 requests/s) | - | - |
| SIC codes, rest | SEC bulk `submissions.zip` (1.58 GB) in 21 s, then `sic.py fetch` with `FORESIGHT_SEC_DATA_BASE` on the 19,162 extracted files in 12.4 s | 88 MB | 21,662 rows, 466 without code |
| candidate pass 2006-2014 | 2,052 s | 4,856 MB peak | `candidates.db` 1,540 MB, 17,775,807 rows, 470 weeks |
| sweep | 22.4 min (36 settings about 20 s each, evidence for the two runs about 9 min each) | about 3.4 GB | - |

`replay.py check`: `m2-b1` and `m2-chosen` both print `leak: 0`, `budget: 0`, exit 0.
`corpus.db` before and after M2: `documents` 144,594, `ingest_skips` 19, `fetched_filings` 18,746 rows,
sha256 of `doc_id, published_at` `9955e493...68315` both times; the only new table is `company_sic` (AC-24, AC-25).

## Limits

- 13 themes, so intervals are wide.
- 36 settings were tried on the same 13 themes, so the tuning recall is optimistic; only M3 counts.
- No upper bound on lead: "proposed climate change" counts 44.7 months before a climate ETF.
- SIC codes are today's, not the filing year's.
- Matching is by the registered terms, not by blind judges (M3).
- Precision@10 is the strict version (ETF themes only); the plan's broader "taken up" needs data M2 does not load.
