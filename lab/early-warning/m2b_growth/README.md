# M2b: steady growth, co-filed texts as one filer

Spec: [`../specs/m2b-growth.md`](../specs/m2b-growth.md). Plan milestone M2 round 2, gate G2b.

## G2b

**Gate G2b passes** (2026-12-08): `protocol.json` is committed, AC-1 (`chosen: g2.0-y1-s1-on-sic2`), AC-2
(`leak: 0`, `budget: 0`) and AC-21 (keys, round 1's term and theme hashes, legal-token hash) hold. AC-3: the
second sweep wrote a byte-identical `sweep.csv`.

**Round 2 does not get closer to go.** The chosen setting `g2.0-y1-s1-on-sic2` (one-year growth of at least
2x, legal stoplist on, ranked by number of industries) catches 2 of 13 tuning themes at least 3 months early
(social media, carbon and climate), round 1 caught 3. Precision@10 by the plan's definition (the phrase
reaches 1 % of filers within 36 months) is 46 of 240 (0.192), B1's 0.046; by round 1's strict definition
(a tuning theme launches within 36 months) it is 1 of 240. No setting of the 48 reaches precision 0.300, so
the rule took the highest recall of all rows.

What fills the budget: every setting uses all 20 flags in every quarter, and most of them go to language
whose growth comes from a change in who files, not from a theme: shell-company and reverse-merger wording
in 2009 ("share exchange", "bulletin board", "substantial doubt"), blank-check companies in 2007,
regulatory wording after Dodd-Frank in 2011. Growth over two or three years does not help: the y2 and y3
settings hit the same or fewer themes. The term table below shows the themes that do grow in 10-Ks (wind,
solar, smart grid, cloud, social media, cybersecurity), but their phrases rank below the filer-mix phrases
within each quarter's budget of 20.

## Go

```
go: no recall_3m 0.154 >= 0.5
go: yes median_lead_months 52.7 >= 6.0
go: no precision_10 0.192 >= 0.3
go: yes lift_points 15.4 >= 10.0
```

90 % bootstrap intervals: Recall@3M 0.000-0.308, lift 0.0-30.8 points. B1 (the M1 rule, round 1's
`m2-b1` flags): recall 0.000, precision_10 0.046, precision_strict 0.000. Round 1's chosen setting
(`m2_chosen` in `protocol.json`): recall 0.231, lead 15.6 months, precision_strict 0.004. The 52.7-month
median lead comes from "greenhouse gas" in 2007 for a climate ETF launched in 2014, which is early but not a
useful warning.

## Sweep

| setting | flags | recall_3m | themes_hit | median_lead_months | precision_10 | precision_hits | precision_taken | precision_strict | lift_points |
|---|---|---|---|---|---|---|---|---|---|
| g2.0-y1-s1-off-growth | 720 | 0.077 | 1 | 77.6 | 0.087 | 21 | 240 | 0.000 | 7.7 |
| g2.0-y1-s1-off-sic2 | 720 | 0.154 | 2 | 52.7 | 0.179 | 43 | 240 | 0.004 | 15.4 |
| g2.0-y1-s1-on-growth | 720 | 0.077 | 1 | 77.6 | 0.096 | 23 | 240 | 0.000 | 7.7 |
| g2.0-y1-s1-on-sic2 | 720 | 0.154 | 2 | 52.7 | 0.192 | 46 | 240 | 0.004 | 15.4 |
| g2.0-y1-s5-off-growth | 720 | 0.154 | 2 | 43.6 | 0.075 | 18 | 240 | 0.004 | 15.4 |
| g2.0-y1-s5-off-sic2 | 720 | 0.154 | 2 | 52.7 | 0.179 | 43 | 240 | 0.004 | 15.4 |
| g2.0-y1-s5-on-growth | 720 | 0.154 | 2 | 45.1 | 0.058 | 14 | 240 | 0.004 | 15.4 |
| g2.0-y1-s5-on-sic2 | 720 | 0.154 | 2 | 52.7 | 0.192 | 46 | 240 | 0.004 | 15.4 |
| g2.0-y2-s1-off-growth | 720 | 0.077 | 1 | 71.6 | 0.108 | 26 | 240 | 0.000 | 7.7 |
| g2.0-y2-s1-off-sic2 | 720 | 0.154 | 2 | 40.6 | 0.179 | 43 | 240 | 0.008 | 15.4 |
| g2.0-y2-s1-on-growth | 720 | 0.077 | 1 | 71.6 | 0.079 | 19 | 240 | 0.000 | 7.7 |
| g2.0-y2-s1-on-sic2 | 720 | 0.154 | 2 | 40.6 | 0.175 | 42 | 240 | 0.008 | 15.4 |
| g2.0-y2-s5-off-growth | 720 | 0.154 | 2 | 42.1 | 0.104 | 25 | 240 | 0.004 | 15.4 |
| g2.0-y2-s5-off-sic2 | 720 | 0.154 | 2 | 40.6 | 0.179 | 43 | 240 | 0.008 | 15.4 |
| g2.0-y2-s5-on-growth | 720 | 0.154 | 2 | 43.6 | 0.062 | 15 | 240 | 0.000 | 15.4 |
| g2.0-y2-s5-on-sic2 | 720 | 0.154 | 2 | 40.6 | 0.175 | 42 | 240 | 0.008 | 15.4 |
| g2.0-y3-s1-off-growth | 720 | 0.077 | 1 | 9.5 | 0.150 | 36 | 240 | 0.004 | 7.7 |
| g2.0-y3-s1-off-sic2 | 720 | 0.154 | 2 | 40.6 | 0.067 | 16 | 240 | 0.000 | 15.4 |
| g2.0-y3-s1-on-growth | 720 | 0.077 | 1 | 9.5 | 0.146 | 35 | 240 | 0.004 | 7.7 |
| g2.0-y3-s1-on-sic2 | 720 | 0.154 | 2 | 40.6 | 0.067 | 16 | 240 | 0.000 | 15.4 |
| g2.0-y3-s5-off-growth | 720 | 0.154 | 2 | 43.6 | 0.108 | 26 | 240 | 0.008 | 15.4 |
| g2.0-y3-s5-off-sic2 | 720 | 0.154 | 2 | 40.6 | 0.067 | 16 | 240 | 0.000 | 15.4 |
| g2.0-y3-s5-on-growth | 720 | 0.154 | 2 | 43.6 | 0.113 | 27 | 240 | 0.008 | 15.4 |
| g2.0-y3-s5-on-sic2 | 720 | 0.154 | 2 | 40.6 | 0.067 | 16 | 240 | 0.000 | 15.4 |
| g1.5-y1-s1-off-growth | 720 | 0.077 | 1 | 77.6 | 0.087 | 21 | 240 | 0.000 | 7.7 |
| g1.5-y1-s1-off-sic2 | 720 | 0.154 | 2 | 45.1 | 0.146 | 35 | 240 | 0.004 | 15.4 |
| g1.5-y1-s1-on-growth | 720 | 0.077 | 1 | 77.6 | 0.096 | 23 | 240 | 0.000 | 7.7 |
| g1.5-y1-s1-on-sic2 | 720 | 0.154 | 2 | 45.1 | 0.142 | 34 | 240 | 0.004 | 15.4 |
| g1.5-y1-s5-off-growth | 720 | 0.154 | 2 | 43.6 | 0.075 | 18 | 240 | 0.004 | 15.4 |
| g1.5-y1-s5-off-sic2 | 720 | 0.154 | 2 | 45.1 | 0.146 | 35 | 240 | 0.004 | 15.4 |
| g1.5-y1-s5-on-growth | 720 | 0.154 | 2 | 45.1 | 0.058 | 14 | 240 | 0.004 | 15.4 |
| g1.5-y1-s5-on-sic2 | 720 | 0.154 | 2 | 45.1 | 0.142 | 34 | 240 | 0.004 | 15.4 |
| g1.5-y2-s1-off-growth | 720 | 0.077 | 1 | 71.6 | 0.108 | 26 | 240 | 0.000 | 7.7 |
| g1.5-y2-s1-off-sic2 | 720 | 0.154 | 2 | 39.1 | 0.042 | 10 | 240 | 0.000 | 15.4 |
| g1.5-y2-s1-on-growth | 720 | 0.077 | 1 | 71.6 | 0.079 | 19 | 240 | 0.000 | 7.7 |
| g1.5-y2-s1-on-sic2 | 720 | 0.154 | 2 | 39.1 | 0.050 | 12 | 240 | 0.000 | 15.4 |
| g1.5-y2-s5-off-growth | 720 | 0.154 | 2 | 42.1 | 0.104 | 25 | 240 | 0.004 | 15.4 |
| g1.5-y2-s5-off-sic2 | 720 | 0.154 | 2 | 39.1 | 0.042 | 10 | 240 | 0.000 | 15.4 |
| g1.5-y2-s5-on-growth | 720 | 0.154 | 2 | 43.6 | 0.062 | 15 | 240 | 0.000 | 15.4 |
| g1.5-y2-s5-on-sic2 | 720 | 0.154 | 2 | 39.1 | 0.050 | 12 | 240 | 0.000 | 15.4 |
| g1.5-y3-s1-off-growth | 720 | 0.077 | 1 | 9.5 | 0.150 | 36 | 240 | 0.004 | 7.7 |
| g1.5-y3-s1-off-sic2 | 720 | 0.077 | 1 | 77.6 | 0.004 | 1 | 240 | 0.000 | 7.7 |
| g1.5-y3-s1-on-growth | 720 | 0.077 | 1 | 9.5 | 0.146 | 35 | 240 | 0.004 | 7.7 |
| g1.5-y3-s1-on-sic2 | 720 | 0.077 | 1 | 77.6 | 0.008 | 2 | 240 | 0.000 | 7.7 |
| g1.5-y3-s5-off-growth | 720 | 0.154 | 2 | 43.6 | 0.108 | 26 | 240 | 0.008 | 15.4 |
| g1.5-y3-s5-off-sic2 | 720 | 0.077 | 1 | 77.6 | 0.004 | 1 | 240 | 0.000 | 7.7 |
| g1.5-y3-s5-on-growth | 720 | 0.154 | 2 | 43.6 | 0.113 | 27 | 240 | 0.008 | 15.4 |
| g1.5-y3-s5-on-sic2 | 720 | 0.077 | 1 | 77.6 | 0.008 | 2 | 240 | 0.000 | 7.7 |

## Themes

| theme | launch | M2b chosen | first matching M2b flag | round 1 |
|---|---|---|---|---|
| Luxury | 2007-05-04 | missed | - | missed |
| Agriculture and food innovation | 2007-05-17 | missed | - | missed |
| Uranium and nuclear | 2007-05-17 | missed | - | missed |
| Solar energy | 2008-02-14 | missed | - | missed |
| Wind energy | 2008-05-23 | missed | - | missed |
| Smart grid and electrification | 2009-08-25 | missed | - | missed |
| Rare earths and critical metals | 2010-02-01 | missed | rare earth 2012-07-01 | missed |
| Lithium and batteries | 2010-04-30 | missed | - | missed |
| Cloud computing | 2011-04-20 | missed | cloud computing 2011-10-02 | 6.5 mo |
| Social media | 2011-07-22 | 15.6 mo | social media 2010-04-04 | 15.6 mo |
| Robotics and automation | 2013-08-06 | missed | - | missed |
| Cybersecurity | 2014-09-19 | missed | - | missed |
| Carbon and climate | 2014-09-24 | 89.8 mo | greenhouse gas 2007-04-01 | 44.7 mo |

"First matching M2b flag" is the earliest flag of the chosen setting that matches a theme term, also when it
came after the launch (cloud computing) or after the 91-day cut-off (rare earth).

## Term years

```
theme	2003	2004	2005	2006	2007	2008	2009	2010	2011	2012	2013	2014
Luxury	174	164	168	192	194	200	287	275	291	279	253	249
Agriculture and food innovation	764	706	713	699	698	705	849	866	870	857	818	796
Uranium and nuclear	308	315	334	324	323	339	441	440	408	405	359	354
Solar energy	86	81	84	93	123	169	292	348	417	414	399	389
Wind energy	26	32	37	50	66	102	156	173	182	172	162	146
Smart grid and electrification	0	0	0	2	1	4	22	59	80	84	87	76
Rare earths and critical metals	377	350	345	332	333	350	456	443	449	469	438	398
Lithium and batteries	344	334	354	326	316	349	406	424	444	422	398	409
Cloud computing	36	26	27	32	43	64	137	227	337	448	527	611
Social media	1	3	9	7	26	66	155	259	419	627	746	829
Robotics and automation	269	251	249	221	214	206	222	194	201	195	195	184
Cybersecurity	21	24	24	26	30	45	65	81	106	141	188	190
Carbon and climate	147	138	156	188	248	327	487	660	706	705	684	656
TOTAL	6886	6346	6217	6140	6052	6208	7900	7845	7498	7362	7004	6820
```

Distinct filers per calendar year with one of the theme's terms (`term_years.py`, co-filed texts counted
once). Six themes (luxury, agriculture, uranium, rare earths, lithium, robotics) do not rise before their
ETF; the corpus total jumps by 27 % in 2009 because EDGAR-CORPUS covers more filers from then on.

## Flags

2007Q1:

| as_of | phrase | c0..c3 | growth | sic2 |
|---|---|---|---|---|
| 2007-01-07 | leadership team | 27, 13, 16, 10 | 2.0254 | 18 |
| 2007-01-07 | disaster relief | 18, 7, 7, 6 | 2.4052 | 16 |
| 2007-01-07 | federal emergency management | 35, 17, 13, 18 | 2.0254 | 16 |
| 2007-01-07 | contract relating | 30, 9, 7, 3 | 3.1394 | 13 |
| 2007-01-07 | blank check company | 19, 4, 2, 5 | 4.0508 | 12 |
| 2007-01-07 | prospective target | 19, 4, 1, 0 | 4.0508 | 12 |
| 2007-01-07 | right to file | 29, 8, 6, 11 | 3.3757 | 12 |
| 2007-01-07 | various unaffiliated | 17, 5, 2, 4 | 3.0381 | 12 |
| 2007-01-07 | satisfy those obligations | 14, 5, 3, 5 | 2.5318 | 12 |
| 2007-01-07 | completed an expansion | 18, 7, 8, 5 | 2.4052 | 12 |

2009Q3:

| as_of | phrase | c0..c3 | growth | sic2 |
|---|---|---|---|---|
| 2009-07-05 | share exchange | 302, 107, 64, 46 | 2.3096 | 51 |
| 2009-07-05 | bulletin board | 390, 156, 118, 119 | 2.0502 | 51 |
| 2009-07-05 | articles of incorporation | 286, 108, 113, 142 | 2.1675 | 49 |
| 2009-07-05 | reverse acquisition | 172, 65, 44, 33 | 2.1578 | 44 |
| 2009-07-05 | substantial doubt | 169, 48, 32, 42 | 2.8561 | 41 |
| 2009-07-05 | royalty agreements | 157, 30, 22, 20 | 4.1957 | 40 |
| 2009-07-05 | plan of operation | 193, 50, 33, 24 | 3.1314 | 40 |
| 2009-07-05 | patents trademarks licenses | 145, 48, 61, 62 | 2.4528 | 38 |
| 2009-07-05 | limited resources | 174, 69, 54, 68 | 2.058 | 38 |
| 2009-07-05 | licenses franchises | 141, 57, 62, 65 | 2.0155 | 38 |

2011Q4:

| as_of | phrase | c0..c3 | growth | sic2 |
|---|---|---|---|---|
| 2011-10-02 | series of contractual | 42, 19, 16, 4 | 2.1946 | 25 |
| 2011-10-02 | imposition of additional | 85, 42, 47, 28 | 2.0415 | 25 |
| 2011-10-02 | includes provisions | 158, 79, 84, 77 | 2.0287 | 25 |
| 2011-10-02 | increased capital | 117, 59, 51, 41 | 2.0075 | 20 |
| 2011-10-02 | removed and reserved | 37, 7, 0, 0 | 4.8486 | 19 |
| 2011-10-02 | increasingly strict | 62, 21, 15, 21 | 2.9231 | 19 |
| 2011-10-02 | legal challenges | 68, 34, 40, 36 | 2.0123 | 19 |
| 2011-10-02 | greatly increased | 54, 27, 33, 29 | 2.0051 | 19 |
| 2011-10-02 | jointly issued | 48, 24, 26, 18 | 2.0007 | 19 |
| 2011-10-02 | facebook and twitter | 44, 16, 0, 0 | 2.702 | 18 |

## Costs

| step | wall time | peak memory | output |
|---|---|---|---|
| `growth_candidates.py run` 2006-01-01..2014-12-28 | 5,464 s (91 min) | 7,938 MB | `candidates.db` 4.5 GB: 47,669,879 rows, 470 weeks, 111,005 crossings |
| `growth.py sweep` | 765 s | 264 MB | `sweep.csv`, `runs/m2b-chosen`, `protocol.json` |
| `term_years.py` | about 5 min | under 100 MB | `term_years.tsv` |

About 100,000 candidate rows per week (every phrase of at least 5 filers that grew by 1.5x), so the sweep
reads `candidates.db` one week at a time and flags all 48 settings in one pass (a heap per setting, stopped
once a quarter's 20 flags are used); loading it whole would need about 10 GB.

## Check

```
$ python3 ../m1_corpus_replay/replay.py check --run-id m2b-chosen
leak: 0
budget: 0
$ python3 -m pytest test_m2b.py -q
31 passed
```

AC-24 (pre-2015 corpus hash and table list) passes after all M2b commands and after M3's ingest and
`drop-8k`. AC-23 is checked on the branch's own commits since 60bdfb4 (`git log --first-parent
--no-merges`), because arp-lab main (lab CI fixes) was merged into the branch.

## Limits

- 13 tuning themes; 48 settings tried on them, so the tuning recall is optimistic.
- Adoption by 1 % of 10-K filers is a proxy for "taken up by the market".
- Six of the 13 themes do not rise in 10-K Item 1 before their ETF, so about 7 of 13 is the ceiling for this
  source.
- `w3` and `w2` are only full from about 2007 and 2006 (the corpus starts with 2003 filings), so `y3` and
  `y2` settings can flag less in 2006.
- Growth in share is driven by changes in the filer population (reverse mergers 2009, blank-check companies
  2007), which a per-phrase rule cannot tell from a theme. Normalising against the filer mix (for example
  growth within each SIC group) is the next candidate fix, not tried here.
