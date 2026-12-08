# M0: ground truth for the early-warning backtest

When did the market "have" a theme? Here: the date of the first SEC prospectus of the first
thematic US ETF for that theme that actually launched (got a ticker). Closed funds count.
This is milestone M0 of the plan "Themen-Frühwarnung vor dem Markt".

## Result (2026-12-08)

- 448 launched thematic ETFs, 474 fund-theme rows (a fund like "Robotics & AI" counts for both), 115 of them closed since.
- 48 themes with a date: 13 in the tuning window 2007-2014, **30 in the test window 2015-2024**.
- **Gate G0 passes at 30.** The plan asked for 40; the owner chose on 2026-12-08 to go on with 30 and lower
  the gate rather than split themes or add a second marker. Recall on 30 themes is about ±18 points wide (95%).

`themes.csv` is the ground truth: one row per theme with its first fund, ticker and date.
`candidates.csv` lists every matched fund with its themes, dates and status, for review.

## How it is built

1. `build.py` loads the SEC "Investment Company Series and Class" files for 2010-2026 (one per year),
   keeps series whose name looks like an ETF and matches a theme in `themes.py`, and takes each series'
   first `485*` or `N-1A` filing from its EDGAR feed as the first prospectus.
2. A series renamed into a theme (e.g. a fund that became "NextG") is dated from the first yearly file
   that shows the themed name, not from its old prospectus.
3. `themes.py` holds one regex per theme and an exclusion list (leveraged, inverse, income, buffer,
   single-stock and "AI-powered" funds). It was widened after reading all 669 unmatched ETF names by hand.
4. `review.csv` drops hand-checked false matches (AI-managed funds, an MLP fund, a sponsor name).
5. `stats.py` applies the review, picks the earliest launched fund per theme, writes `themes.csv` and
   prints the counts per window and year.

Run: `python3 build.py && python3 stats.py` (about 15 minutes the first time; EDGAR answers are cached
in `.cache/`, which is not committed). SEC fair access: generic user agent, at most 4 requests at once.

## Known limits

- Series files start in 2010: ETFs closed before 2010 are missing.
- Series that existed before EDGAR series IDs show their ID's start date (2006-06-27 and 2006-08), not the
  real launch (PBW launched 2005). This touches only pre-tuning themes.
- US-listed ETFs only; a theme that started in Europe first is dated late.
- Matching is by fund name: a theme fund with a neutral name is missed, and the theme list is ours.
