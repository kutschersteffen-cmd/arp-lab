# M3: test corpus built, counted run not used

Spec: [`../specs/m3-test.md`](../specs/m3-test.md). Status 2026-12-09: the owner stopped the early-warning
work before any counted test run (see [`../FINDINGS.md`](../FINDINGS.md)). `test_runs.jsonl` does not
exist, so all three counted runs are still available and the 30 test themes have never been replayed.

## Corpus (part A, done 2026-12-08)

```
$ python3 edgar10k.py ingest --fiscal 2021 --to 2022
fiscal 2021: 7667 filings, 6184 new, 0 no primary, 0 missing, 1483 empty
fiscal 2022: 7255 filings, 5589 new, 0 no primary, 0 missing, 1666 empty
10k_item1: 11773 new
$ python3 edgar10k.py parity --fiscal 2020 --sample 300
parity: median 0.851, below 0.5: 73, not extracted: 15
$ python3 edgar10k.py sic
sic: 4929 added, 583 without code
$ python3 edgar10k.py drop-8k
8k_ex99: 13311 deleted
```

`corpus.py stats`: `10k_item1` 2022 6,184 and 2023 5,589 documents (AC-13). The pre-2015 hash and table list
are unchanged (AC-14b). About a fifth of EDGAR 10-Ks have no Item 1 heading the regex finds ("empty").

## Part B

`run.py` is built and tested on stubs (`test_m3.py`, 26 tests), not run on the real corpus.
