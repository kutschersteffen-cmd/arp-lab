# M3: test corpus 2015-2023, registered test terms, counted test run

Status: Approved (owner, card 2026-12-08 22:14 UTC)
Plan: "Themen-Frühwarnung vor dem Markt" (https://claude.ai/artifact/KXxYT9CagXMYzcJ9TbW1kf), milestones M1b and M3, gate G3.
Builds on: `specs/m1-corpus-replay.md`, `specs/m2-tuning.md`, `specs/m2b-growth.md`, `m0_ground_truth/themes.csv`.
Folder: `lab/early-warning/m3_test/`. Lab process: short spec, build, own eval; no holdouts.

## Goal

Run the registered radar once on themes it has never seen: the 30 test themes whose first ETF prospectus
falls in 2015-2023, and report whether it meets the go threshold. To get there quickly, the test corpus is
built from the source the radar was tuned on (10-K Item 1) instead of all 8-Ks 2015-2024 (about 1.5 million
filings, 42-56 hours of download in the M1 estimate): 10-Ks filed 2021 from EDGAR-CORPUS and 10-Ks filed
2022 and 2023 from EDGAR, about 13,000 requests (corpus window for the counted run: weeks 2014-01-05 to 2023-12-31). The corpus part and the test terms do not depend on M2b's
result, so they are built in parallel with M2b; the counted run starts only once a protocol is chosen.

**Gate G3** is the counted run's report: `m3_test/README.md` with the four `go:` lines on the test
themes. Porting to v2 (M4) waits for the owner's verdict on it.

## Non-goals

- 8-Ks, news, patents, Wikipedia page views (baselines B2 and B3 come after a go, as their own spec).
- LLM judges: the counted metric matches flags to themes by the registered terms below, as in M2. Hits are
  listed in the README for a human check.
- Changing M0, M1, M2 or M2b code, their outputs or protocols. M3 imports them as M2b does.
- Any change outside `lab/early-warning/`.

## Inputs

- `corpus.db` with 10-K Item 1 for fiscal years 2002-2020. Fiscal 2020 (filed 2021) was ingested on
  2026-12-08 with M1's own command `corpus.py ingest-10k --from 2020 --to 2020` (6,851 records, 6,338 new,
  107 without a filing date, 406 empty).
- `<FORESIGHT_DATA>/sec-bulk/submissions.zip` (SEC bulk file `https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip`,
  one `CIK##########.json` per company, already downloaded for M2).
- `themes.csv`: rows with `first_prospectus` from 2015-01-01 to 2023-12-31 are the **test themes** (30 on
  2026-12-08), in file order. Earlier rows (18) are already on the market and never count.
- A protocol: `m2b_growth/protocol.json` or `m2_tuning/protocol.json`, named on the command line.

### Test terms

`m3_test/test_terms.csv`, columns `theme,term`, with exactly these terms, written on 2026-12-08 before any
document after 2014 was replayed (same rules as M2: 1 to 3 M1 tokens, lowercase; a one-letter word is not
a token, so "gen z" and "generation z" cannot be terms; 121 terms):

| theme | terms |
|---|---|
| Big data and data centers | big data; data center; data centers; data analytics |
| Fintech and digital payments | fintech; mobile payments; mobile payment; digital payments; digital wallet |
| 3D printing | 3d printing; 3d printers; additive manufacturing |
| E-commerce | e-commerce; ecommerce; online retail; online shopping |
| Video games and esports | video games; video game; esports; e-sports |
| Aging population | aging population; senior living; long-term care; aging baby boomers |
| Obesity and GLP-1 | obesity; glp-1; weight loss; weight management |
| Millennials and Gen Z | millennials; millennial |
| Digital health and telemedicine | telemedicine; telehealth; digital health; remote patient monitoring |
| Artificial intelligence | artificial intelligence; machine learning; deep learning; neural networks |
| Education technology | education technology; edtech; online learning; e-learning; online education |
| Internet of things | internet of things; iot; connected devices |
| Cannabis | cannabis; marijuana; hemp; cbd |
| Electric and autonomous vehicles | electric vehicles; electric vehicle; autonomous vehicles; autonomous driving; self-driving |
| Blockchain and crypto | blockchain; cryptocurrency; cryptocurrencies; bitcoin; digital assets |
| Space economy | space exploration; spacecraft; launch vehicles; small satellites; space economy |
| Quantum computing | quantum computing; quantum computers; quantum computer |
| Pet economy | pet care; pet food; pet owners; pet products |
| 5G and next-gen networks | 5g |
| Pandemic and vaccines | pandemic; vaccine; vaccines; biodefense |
| Sports betting and iGaming | sports betting; sports wagering; igaming; online casino |
| Future of work | remote work; work from home; work-from-home; hybrid work |
| Reshoring and supply chains | reshoring; onshoring; nearshoring; supply chain resilience |
| Hydrogen and fuel cells | hydrogen; fuel cell; fuel cells; electrolyzer; electrolyzers |
| Psychedelics and mental health | psychedelic; psychedelics; psilocybin; mdma; ketamine |
| Metaverse and VR | metaverse; virtual reality; augmented reality; mixed reality |
| Subscription economy | subscription economy; subscription-based; recurring revenue; subscription revenue |
| Ocean health | ocean plastic; marine plastic; ocean health; plastic pollution |
| Drones | drone; drones; unmanned aerial; uav; uavs |
| Defense technology | defense technology; military technology; hypersonic; c4isr; defense electronics |

## Design

Stdlib-only Python 3.12; settings as M2 (`FORESIGHT_DATA`, `FORESIGHT_THEMES`, `FORESIGHT_EDGAR_BASE`,
`FORESIGHT_SEC_UA`, SEC fair access: at most 4 requests at once, 8 per second, M1's retries); env
`FORESIGHT_M3_DIR` (default `Path(__file__).resolve().parent`) holds `test_terms.csv`, `test_runs.jsonl` and
the README. M3 loads M2's `candidates.py` by file path (`importlib.util.spec_from_file_location`) as
`m2_candidates`, and imports M2b's `growth_candidates` and `growth`; no M0-M2b file changes.
**Build order:** part A (§1-§3, `edgar10k.py`) is built and run now, in parallel with M2b; part B (§4,
`run.py`) is built once M2b's code is on the branch. All M3 commits start with `M3:`.

**1. 10-Ks filed 2022 and 2023 (`edgar10k.py ingest --fiscal 2021 --to 2022`).** For fiscal year `y`, each CIK
with a 10-K-family row in year `y + 1`'s `form.idx` gets its latest such row (M1's `_filing_dates`, same
forms, same dating). CIKs whose `doc_id` `10k:<cik>:<y>` exists are skipped without a request. The primary
document's file name: the entry with the row's accession (the file stem of the `form.idx` path) in
`filings.recent` of `CIK<10 digits>.json` in `submissions.zip`, else in each overflow file that its
`filings.files[].name` names (`CIK<10 digits>-submissions-NNN.json`, same zip), whose `accessionNumber` and
`primaryDocument` arrays are at the top level. The document is read from
`<FORESIGHT_EDGAR_BASE>/edgar/data/<cik>/<accession without dashes>/<file>` and cleaned with M1's
`corpus.clean`. **Item 1:** take every match of `item\s*1\s*[.:\-–—]?\s*business` (case-insensitive) as a
start; a span runs from a start to the first later match of `item\s*1a\s*[.:\-–—]?\s*risk\s+factors` or
`item\s*2\s*[.:\-–—]?\s*properties`. Of the spans with an end, the longest is kept; only when no start has an
end, the longest span from a start to the end of the text. The stored text is the span (heading included,
end match excluded), `.strip()`ped; its length is `len()` of that string. Stored like M1 (`doc_id`
`10k:<cik>:<y>`, `source` `10k_item1`, `url` the primary-document URL, M1's SEC licence text,
`INSERT OR IGNORE`); `ingest_skips` is not written. Skipped and counted: accession in no submissions file
(`no_primary`), HTTP 404 (`missing`), no start match or stored text shorter than 500 characters (`empty`). Per fiscal year one
line `fiscal <y>: <ciks> filings, <new> new, <no_primary> no primary, <missing> missing, <empty> empty`
(`<ciks>` = CIKs with a 10-K-family row), last line `10k_item1: <new> new`.

**2. Parity with EDGAR-CORPUS (`edgar10k.py parity --fiscal 2020 --sample 300`).** For the 300 smallest CIKs
(as integers) with a fiscal-2020 EDGAR-CORPUS document, extract Item 1 by §1 from their latest 10-K filed in
2021 into memory (nothing stored; about 304 requests) and compare the two documents' M1 phrase sets by
Jaccard. Prints `parity: median <3 decimals>, below 0.5: <n>, not extracted: <m>`: the median and `<n>` over
pairs where both texts exist, `<m>` = no primary + missing + empty. A median below 0.50 means the switch of
extractor between 2021 and 2022 filings could create false growth; the README then reports the test result
also without the theme launched in 2023 (Defense technology) and with `precision_10` ignoring crossings from
2022-01-01 on.

**3. SIC codes for new companies (`edgar10k.py sic`).** Adds a `company_sic` row (M2's format) for every CIK
of a `10k_item1` document without one, from the `sic` field of its `submissions.zip` file (`''` when the file
or field is missing). Last line `sic: <n> added, <m> without code`, `<m>` = all rows with `''` after the run
(as M2's `sic.py`).

**4. Counted test run (`run.py --protocol <path>`).** A protocol is **M2b's** when its `parameters` has
`legal_tokens_sha256`, otherwise M2's. Refuses (exit 2, nothing written), in this order: `protocol not
committed` or `test terms not committed` (checked with `git -C <file's folder> ls-files --error-unmatch
<file>` and `git -C <file's folder> diff --quiet HEAD -- <file>`), `3 counted test runs used`
(`test_runs.jsonl` has 3 lines), `company_sic incomplete: run edgar10k.py sic`. Then it appends one line to
`test_runs.jsonl` (`{"run": <1-3>, "protocol": <path>, "protocol_sha256", "test_terms_sha256", "commit",
"started": <UTC ISO>}`) before any replay, so an aborted run still counts. It replays the weeks
2014-01-05 to 2023-12-31 (one year before the first test launch, like M2's 2006 start before 2007 launches),
writing under `.data/m3/run-<n>/`:
- **chosen**: M2b protocol: `growth_candidates.run` into `growth.db`, then `growth.flag` with its setting.
  M2 protocol: `m2_candidates.OUT` set to `m2.db`, `m2_candidates.run`, then `tune.flag` with its setting.
- **B1**: the M2 pass (`m2.db`, run once even when the protocol is M2's) and `tune.flag` with
  `r3.0-s1-n1.00-burst`.
- **crossings**: from the M2b pass (an M2 protocol runs it for the crossings only).

Phrases flagged in the tuning runs are not excluded: the test replay is a fresh run. Only `10k_item1`
documents are replayed: before the first counted run, `edgar10k.py drop-8k` deletes the 13,311 `8k_ex99`
rows of M1's 2015 Q1 pilot (all dated 2015, so the pre-2015 hash is untouched; last line `8k_ex99: <n>
deleted`), and `run.py` refuses with `8-K documents in corpus: run edgar10k.py drop-8k` while any remain
(checked after `company_sic`). **One counted result:** G3 reports run 1. Runs 2 and 3 exist only to redo an
aborted or crashed run: `run.py` refuses with `protocol differs from run 1` when `protocol_sha256` differs
from run 1's line, and with `test terms changed` when `test_terms.csv`'s sha256 is not the one in AC-7
(both checked right after `test terms not committed`). `test_runs.jsonl` is committed in an `M3:` commit
right after each run.
**Metrics: `run.metrics(flags, themes, terms, rank_key, crossings) -> dict`**, `themes` = the 30 test themes
(M3's own loader, rows 2015-01-01 to 2023-12-31), `terms` = `test_terms.csv`, `rank_key` = a
function flag dict -> sort tuple: for M2 and B1 flags
`lambda f: tune.rank_key(rank, f["phrase"], f["now"], f["prior"], f["sic2"])` (`rank` "burst" for B1), for M2b
flags `lambda f: growth.rank_key(rank, f)`. Recall@3M,
lead and median lead use every flag of the replay (a flag at least 91 days before `first_prospectus`).
Only the two precisions (`precision_10` with crossings, `precision_strict` with test-theme launches, both as
M2b §6) are limited to the quarters 2015Q1 to 2020Q4, so the 36-month horizon ends by 2023-12-31.
Lift = (chosen recall minus B1 recall) x 100; intervals as `tune.intervals` over the 30 themes.
Writes `result.json` with keys `recall_3m`, `recall_3m_interval`, `themes_hit`, `leads`,
`median_lead_months`, `precision_10`, `precision_hits`, `precision_taken`, `precision_strict`, `lift_points`,
`lift_interval`, `b1` (`recall_3m`, `themes_hit`, `median_lead_months`, `precision_10`, `precision_strict`),
rounded as M2; and `.data/runs/m3-<n>-chosen/` and `.data/runs/m3-<n>-b1/` in M1's run format
(`growth.write_run` for M2b flags, `tune._write_run` for M2 flags; `run.json`'s `setting` is the protocol's
`chosen`). It also writes `result_seam.json` with the same keys, computed from the same flags with
Defense technology left out (29 themes) and `crossings` rows dated 2022-01-01 or later dropped; the README
uses it only when the parity median is below 0.50. Last lines: the four `go:` lines (`tune.go_lines` on
`{"tuning": result}`), then `run <n> done`.

**5. README** (`m3_test/README.md`, by hand), headings in this order: `## G3` (protocol used, run number),
`## Go` (the four `go:` lines), `## Themes` (per test theme for chosen and B1: hit or `missed`, earliest
matching flag, lead), `## Evidence` (every hit's evidence sentence, for a human check), `## Flags` (top 10 of
2016Q2, 2018Q4 and 2020Q2 by rank key), `## Corpus` (`corpus.py stats`, parity line), `## Costs`, `## Check`
(both runs), `## Limits` (US 10-Ks only; term matching; the 7-of-13 ceiling seen in tuning; adoption proxy;
extractor seam in 2022).

## Commands

```bash
cd lab/early-warning/m3_test
python3 edgar10k.py ingest --fiscal 2021 --to 2022     # about 13,000 requests, ~30-60 min
python3 edgar10k.py parity --fiscal 2020 --sample 300  # about 304 requests
python3 edgar10k.py sic
python3 edgar10k.py drop-8k
python3 -m pytest test_m3.py -q
# only after the owner picked the protocol:
python3 run.py --protocol ../m2b_growth/protocol.json  # about 3-4 h
python3 ../m1_corpus_replay/replay.py check --run-id m3-1-chosen
```

## Acceptance

Unless a row says otherwise, rows use stub folders (`FORESIGHT_DATA`, `FORESIGHT_EDGAR_BASE`,
`FORESIGHT_M3_DIR`, `FORESIGHT_THEMES` pointing at a temp folder), a stub
`<FORESIGHT_DATA>/sec-bulk/submissions.zip`, and for `run.py` a temp git repo in which the stub
`protocol.json` and `test_terms.csv` are committed.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Stub `form.idx` 2022 Q1-Q4: CIK 100 files 10-Ks on 2022-03-01 and 2022-11-15 (accessions A1, A2); zip entry for 100 lists A2 in `filings.recent` with `primaryDocument` `x10k.htm`; the document is "Item 1. Business Acme makes drones." padded to a 600-character Item 1, then "Item 1A. Risk Factors …" | `edgar10k.py ingest --fiscal 2021 --to 2021` | `documents` has one row `10k:100:2021`, `published_at` 2022-11-15, text of 600 characters starting `Item 1. Business Acme makes drones.`; the fiscal line is `fiscal 2021: 1 filings, 1 new, 0 no primary, 0 missing, 0 empty` | unit |
| AC-2 | A document with a table of contents "Item 1. Business 3 Item 1A. Risk Factors 9" and later a real Item 1 of 800 characters (heading included) before "Item 1A. Risk Factors" | `ingest` | The stored text is that 800-character section | unit |
| AC-3 | As AC-1 but Item 1 has 300 characters | `ingest` | No row; fiscal line `fiscal 2021: 1 filings, 0 new, 0 no primary, 0 missing, 1 empty` | unit |
| AC-4 | As AC-1 but A2 is in no submissions file | `ingest` | No row; fiscal line `fiscal 2021: 1 filings, 0 new, 1 no primary, 0 missing, 0 empty` | unit |
| AC-4b | As AC-1 but A2 is listed only in the overflow file `CIK0000000100-submissions-001.json` (top-level `accessionNumber`/`primaryDocument` arrays) named in `filings.files` | `ingest` | One row `10k:100:2021` | unit |
| AC-4c | As AC-1 but the document returns 404 | `ingest` | Fiscal line `fiscal 2021: 1 filings, 0 new, 0 no primary, 1 missing, 0 empty` | unit |
| AC-4d | A document with an Item 1 of 600 characters (heading included) before "Item 1A. Risk Factors", and near the end "see Item 1. Business" followed by 5,000 characters without an end heading | `ingest` | The stored text is the 600-character section | unit |
| AC-5 | After AC-1 | `ingest` again | No request for a primary document (only the `form.idx` reads); fiscal line `fiscal 2021: 1 filings, 0 new, 0 no primary, 0 missing, 0 empty`; last line `10k_item1: 0 new` | unit |
| AC-6 | Zip entries for CIKs 100 (`"sic": "3711"`) and 200 (no `sic`); both have 10-Ks and no `company_sic` row; CIK 300 has a row with `sic` `2834` | `edgar10k.py sic` | Last line `sic: 2 added, 1 without code` | unit |
| AC-7 | `test_terms.csv` | `sha256sum` | `09e7633c97b057bbf7a30951c3486a9b47bb43606ddbfc410873ea5d08fee3cf` (121 terms, 30 themes) | unit |
| AC-8 | `protocol.json` with an uncommitted edit | `run.py --protocol …` | Exit 2, prints `protocol not committed`, `test_runs.jsonl` unchanged | unit |
| AC-9 | `test_runs.jsonl` with 3 lines | `run.py` | Exit 2, prints `3 counted test runs used` | unit |
| AC-10 | A stub corpus where the replay raises after the first week | `run.py` | `test_runs.jsonl` has one more line than before | unit |
| AC-11 | Test theme "Drones" launched 2021-12-22; a chosen flag "drone delivery" at 2021-09-19 (94 days before) | `run.metrics` | `themes_hit` 1, `leads` {"Drones": 3.1} | unit |
| AC-11b | Test theme "Big data and data centers" launched 2015-05-01; a flag "big data" at 2014-06-01 | `run.metrics` | `themes_hit` 1, `leads` {"Big data and data centers": 11.0} | unit |
| AC-12 | Flag "cloud computing" at 2016-05-01 (rank 1 of its quarter, matching no test term) | `run.metrics` | `themes_hit` 0, `precision_taken` 1, `precision_strict` 0.0 | unit |
| AC-12b | Two separate stub repos and data folders: one with an M2b-style protocol (has `parameters.legal_tokens_sha256`), one with an M2-style one | `run.py` in each | each `run-1/` holds `m2.db`, `growth.db` and `result.json`; each `runs/m3-1-chosen/run.json` names its protocol's `chosen` | unit |
| AC-12c | Stub corpus | `run.py` exits 0 | The last five lines are four `go:` lines then `run 1 done`; `result.json` has exactly the keys of §4 | unit |
| AC-12d | `test_runs.jsonl` with run 1 for protocol sha X; the committed protocol now has sha Y | `run.py` | Exit 2, prints `protocol differs from run 1`, no line appended | unit |
| AC-12e | A committed `test_terms.csv` with one term added | `run.py` | Exit 2, prints `test terms changed` | unit |
| AC-12f | A stub corpus holding one `8k_ex99` document | `run.py` | Exit 2, prints `8-K documents in corpus: run edgar10k.py drop-8k`; after `edgar10k.py drop-8k` (last line `8k_ex99: 1 deleted`) the refusal is gone | unit |
| AC-12g | A run on a stub corpus | Read `result_seam.json` | Same keys as `result.json`; recall's denominator is 29 (a stub with one hit gives `recall_3m` 0.034) | unit |
| AC-4e | A document with "Items 1 and 2. Business and Properties" and no "Item 1" start | `ingest` | Fiscal line `fiscal 2021: 1 filings, 0 new, 0 no primary, 0 missing, 1 empty` | unit |
| AC-13 | (pilot) After `ingest`, `parity` and `sic` | `corpus.py stats` | Lines `10k_item1 2022 <n>` and `10k_item1 2023 <n>` with `<n>` above 5,000 each | unit |
| AC-14 | (pilot) After AC-13 | `parity --fiscal 2020 --sample 300` | One line matching `parity: median \d\.\d{3}, below 0.5: \d+, not extracted: \d+` | unit |
| AC-14b | (pilot) After AC-13 | M2b's AC-24 check | The pre-2015 hash is unchanged and the table list is still `company_sic`, `documents`, `fetched_filings`, `ingest_skips` | unit |
| AC-15 | (pilot) Counted run 1 | `replay.py check --run-id m3-1-chosen` | `leak: 0`, `budget: 0` | unit |
| AC-15b | (pilot) After AC-15 | Read `m3_test/README.md` | It has the nine headings of Design §5 in order and the four `go:` lines of run 1 | unit |
| AC-16 | The M3 build | `git log --format= --name-only --grep '^M3:'` | Every path starts with `lab/early-warning/m3_test/` or is `lab/early-warning/specs/m3-test.md` | unit |
| AC-17 | The stub corpus | `run.py` in a subprocess printing `sorted(sys.modules)` | None of `arp`, `fastembed`, `anthropic`, `google.genai`, `openai`, `psycopg`, `sqlalchemy` | unit |

Must not change: the pre-2015 corpus rows and table list (AC-14b), M0-M2b code (AC-16), the registered terms (AC-7).
