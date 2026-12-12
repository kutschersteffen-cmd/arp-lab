# Analyst eval (slice A)

`arp analyst eval --cases <cases.jsonl> --packages <dir> [--gate] [--thresholds <file>] [--universe data/holdings/MSCI_World.xlsx [--show-names]]`
scores one package per case (`<dir>/<case id>.json`, format `AnalystPackage` in SPEC.md). `--gate` uses the AC-19 thresholds
unless `--thresholds` names a JSON file `{metric: limit}` (a metric the eval does not report is an error; the keys are `recall`, `role_acc`, `evidence_cov`, `spearman`, `seconds`, `cost_usd`, `excluded_hits` and, when the input carries them, `recall_world`, `recall_world_em` (an `index` map in every case), `recall_in_universe` (`--universe`), `theme_run_seconds`, `theme_run_cost_usd`, `kalt_seconds`, `kalt_cost_usd` (theme run numbers in the package trace); `seconds`, `cost_usd`, `excluded_hits` and the theme run and kalt keys are ceilings, the rest floors). Quality metrics are
means over cases, `seconds` and `cost_usd` are p90 per run.

How each metric is read:

- `recall`: share of the whole core list found in `universe`. Names match as written in `data/holdings/MSCI_World.xlsx`, not by
  ledger UUID, after `norm`: case, punctuation, parentheses and trailing legal forms or share classes (`N AG`, `CLASS B`, `INC`)
  are dropped, and a last word the workbook cut short matches ("APPLIED MATERIAL INC"). Extra words keep companies apart
  (Heineken / Heineken Holding, Otsuka Holdings / Otsuka Corp, SoftBank / SoftBank Group): an exact name wins, and only when
  none matches exactly a second pass also ignores trailing `HOLDING(S)` and `REIT` ("ASML" finds "ASML HOLDING NV"). A case may carry an `index` map
  `{company: {"index": "world"|"em"|"other", "index_name": workbook name or null}}`; then a company matches by its `index_name` first,
  and the row adds `recall_world` and `recall_world_em`.
- `--universe`: adds `recall_in_universe` (over the core companies that are in the workbook), `reachable n/m` and, with `--show-names`,
  the names that are not. Off by default; the gate's `recall` is always over the whole core list.
- `theme_run_seconds`, `theme_run_cost_usd`: what the theme run before the analyst run took and cost, read from `trace` (or the package top level) when recorded. A line `kalt = Themenlauf + Analystenlauf` then shows the cold sum (p90 on the ALL line). The gate stays on the warm analyst run (D1); thresholds may name the new keys.
- `excluded_hits`: universe members on the case's `exclude` list.
- `role_acc`: of the case companies the package proposes, the share with the right role; a company proposed more than once is graded once and counts as right only if all its roles are right. `core` must be `pure_play` or `significant`, `edge` must be `minor`; others are not graded.
- `evidence_cov`: share of claim numbers whose claim has verdict `supported`; `n/a` when the package has no numeric claim (left out of the mean, counted as `evidence_cov_na` on the ALL line; a gate on `evidence_cov` fails with `n/a in k case(s)` when any case is n/a). `numeric_claims`: how many claims carry at least one number, per case and summed on the ALL line, so a deck without numbers shows.
- `spearman`: the case's `top10` order against `rating.bands` for the top-10 companies that were rated; `n/a` below 3 rated (left out of the mean, counted as `evidence_cov_na` on the ALL line; a gate on `evidence_cov` fails with `n/a in k case(s)` when any case is n/a).
  A band is a number (higher is better) or a letter, best first: AAA AA A+ A A- BBB BB B+ B B- CCC C+ C C- D+ D D- E F.

`cases.jsonl` (the 8 dev cases, AC-1) is written by slice A2, not here.
