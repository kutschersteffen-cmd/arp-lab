# Analyst eval (slice A)

`arp analyst eval --cases lab/analyst-agent/eval/cases.jsonl --packages <dir> [--gate]` scores one package per case
(`<dir>/<case id>.json`, format `AnalystPackage` in SPEC.md). `--gate` reads `thresholds.json` next to the cases
(AC-19 values) or `--thresholds <file>`. Quality metrics are means over cases, `seconds` and `cost_usd` are p90 per run.

How each metric is read:

- `recall`: reachable core companies found in `universe`. Names match as written in `data/holdings/MSCI_World.xlsx` (case and legal suffixes ignored), not by ledger UUID: run output carries the name. A core company that is not in that workbook (`--universe`) is `unreachable`: reported in its own column and left out of recall. `excluded_hits`: universe members on the case's `exclude` list.
- `role_acc`: of the universe members the case grades, the share with the right role. `core` must be `pure_play` or `significant`, `edge` must be `minor`; others are not graded.
- `evidence_cov`: share of claim numbers whose claim has verdict `supported`; 0.00 when no claim has numbers.
- `spearman`: the case's `top10` order against `rating.bands` for the top-10 companies that were rated (band = number, higher is better, or a letter grade A+ ... F); 0.00 below 3 rated.

`cases.jsonl` (the 8 dev cases, AC-1) is written by slice A2, not here.
