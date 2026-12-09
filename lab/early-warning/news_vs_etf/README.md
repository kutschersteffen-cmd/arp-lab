# News flow vs thematic ETF launches

Question (Steffen, 2026-12-09): map news to ETF themes and check whether news flow and ETF
launches are related.

## Data

- News: GDELT DOC 2.0 `timelinevol`, daily share of all monitored articles worldwide, 2017-01 to
  2026-11, one query per theme = OR of the theme's terms in `m3_test/test_terms.csv` ("5g" is too
  short for GDELT and became "5g network(s)", "5g wireless"). `fetch.py` writes `../.data/news/`.
  GDELT throttled hard from this machine: 30 queries took about 2.5 hours.
- Launches: `m0_ground_truth/candidates.csv`, funds with a ticker, `review.csv` drops removed (as
  `stats.py`), month of the first prospectus. 232 launches 2017-01 to 2026-11 in the 30 test themes.
- `analyze.py` prints the numbers below and writes `../.data/news_result.json`.

## Results

A. Where launch months sit in their theme's own news-growth distribution (50 = no relation;
null = the same number of random months per theme, 2,000 draws):

| Window | Growth before launch | Growth after launch |
|---|---|---|
| 6 months | 54.8 (p 0.007, n 228) | 54.8 (p 0.008) |
| 12 months | 57.6 (p < 0.001, n 211) | 55.3 (p 0.003) |

Launches come when a theme's news is rising, and news keeps rising afterwards: launches sit inside
the news wave, not clearly after it.

B. Theme-years 2018-2025 (n 240), Spearman:

| Pair | rho |
|---|---|
| news growth in year y vs launches in y | 0.25 |
| news growth in y vs launches in y+1 | 0.16 |
| launches in y vs launches in y+1 | 0.31 |
| news growth in y vs launches in y+1, launches in y held fixed | 0.09 |
| launches in y-1 vs news growth in y | 0.06 |

Top quarter of news growth: 27 of 60 theme-years got a launch the next year (45 %), other theme-years
49 of 180 (27 %). News adds a little beyond "launches already happening", which predicts better.

C. First ETF of the 14 themes whose first prospectus came after 2018-02 (needs 14 months of news):
the 12-month news growth before it was above the theme's median in 11 of 14, at the 85th percentile
or more in 5 (5G, pandemic, future of work, reshoring, hydrogen). Quantum (24),
psychedelics (33) and subscription economy (44) launched without a news rise. Two of the strong
cases (future of work, pandemic) are the COVID shock, where news and launch came within weeks.

## Reading

There is a relation, but it is mostly simultaneous: news and launches ride the same wave. As an
early warning before the first ETF it is weak: 11 of 14 first launches followed rising news, but
rising news is common, and this sample has only themes that did get an ETF, so false alarms
(themes with a news surge and no ETF) cannot be counted yet.

## Limits

- GDELT DOC starts 2017: the 16 themes first launched 2015-2017 have no news before their first ETF.
- Term queries are noisy (hydrogen, pandemic, cannabis also catch policy and health news).
- Launch counts are small except AI (95 funds) and blockchain (193); one theme with many funds
  weighs more in A.
- The 30 themes were the M3 test themes; M3 is stopped, so using them here costs nothing.
