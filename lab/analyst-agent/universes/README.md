# Universe files for slice G

`other.csv` lists the companies that are in neither `data/holdings/MSCI_World.xlsx` nor `MSCI_EM.xlsx`: every name in `core` or
`edge` of `lab/analyst-agent/eval/cases.jsonl` whose `index.index` is `other` (84 companies, the 8 dev themes).
Order: `core` names first, then by first appearance, so `--limit` takes the Netzspeicher pure plays first.

- `cik` and `ticker` were matched by name against the SEC ticker list (38 companies; foreign filers such as Canadian Solar,
  Camtek and Cadeler file 20-F or 40-F and are fetched the same way). Rows without a `cik` have no SEC filing: their
  report has to come as a local file in `ARP_DOCUMENTS_DIR/<company_id>/10-K/` (`company_id` is the first column) or through ESEF.
- `country` is an AI draft, not checked against a registry.

Use (with a ledger and the document sources configured):

    arp documents annual-index --universe other --universe-file lab/analyst-agent/universes/other.csv --fetch
    arp documents coverage --universe other --universe-file lab/analyst-agent/universes/other.csv --missing other_missing.csv
    arp documents annual-index --universe em --universe-file data/holdings/MSCI_EM.xlsx --fetch
    arp documents coverage --universe msci_world

## Annual reports outside the SEC (EM and others)

Why `em` showed 1/1186: `MSCI_EM.xlsx` has ISINs only. EDGAR needs a CIK or ticker, ESEF needs an LEI, and company IR pages and
`filings.xbrl.org` are not reachable from the cloud. What is reachable and works without FTSE, ECLASS, EPO or ISO:

- **HKEXnews** (English PDF, one request per company): `arp documents fetch-hkex` maps the ISIN to the stock code with the
  exchange's securities list and downloads the newest annual report from the last 18 months. 152 of the 1,186 EM rows have a
  Hong Kong line (Tencent, Alibaba, CATL, BYD, Meituan and the other H shares). `hkex_aliases.csv` gives an A-share line the code of
  its H share (CATL A, BYD A, Midea A ...), so both lines get the same report.
- Not done, reachable but needs more work: cninfo (China A shares, Chinese text; full-text search has no word splitting for
  Chinese), DART (Korea, Korean text; the public search answers but the report is behind a viewer), TWSE MOPS (Taiwan), BSE (India).
  Samsung SDI publishes an English audit report PDF on its IR page; LG Energy Solution's IR page was not found from the cloud.
  Those come as local files: `arp documents ingest-local`.

Order: `annual-index --universe em --universe-file data/holdings/MSCI_EM.xlsx` (registers the companies in the ledger), then
`fetch-hkex --universe-file data/holdings/MSCI_EM.xlsx --aliases lab/analyst-agent/universes/hkex_aliases.csv --out hk`, then
`ingest-local --manifest hk/manifest.csv --files hk`, then `annual-index` again, add `--embed` to store vectors.

Pages: an SEC HTML filing has no pages, so its chunks carry numbered text pages of about 3,000 characters (cut at a line break),
not the printed page. A gold `page` for an SEC filing cannot match them; PDF reports (HKEXnews, local files) keep their real pages.

## Proposed universe and curated report URLs (`data/`)

The companies were not taken from the gold lists of `eval/cases.jsonl`. `data/proposals.json` holds what the analyst's own
off-ledger proposal step (`arp.analyst.steps.propose_off_ledger`, same system prompt and question) answers for the eight dev themes.
No model key exists in the cloud, so a Claude subagent stood in (one call per theme, no tools, "already in the universe" empty because
no theme run was available; the reason sentences were not kept). `data/build_proposed_universe.py` turns it into
`data/proposed_universe.csv`: 77 companies outside MSCI World (ISINs are as the model gave them, unchecked; CIK from the SEC ticker list
for US tickers). Use it like the other universe files. Clean rebuild of the scratch ledger from the proposed universe (no gold-derived report, no vectors; run from the repo root, a Postgres with
the `vector` extension, `ARP_POSTGRES_DSN`, `ARP_DOCUMENT_STORE_DIR`, `ARP_DOCUMENTS_DIR`, `ARP_EDGAR_USER_AGENT` set; about 10 minutes):

    arp db upgrade
    U=lab/analyst-agent/universes; D=lab/analyst-agent/data
    arp documents annual-index --universe proposed --universe-file $D/proposed_universe.csv --fetch      # EDGAR: 19 filers
    arp documents fetch-hkex --universe-file $D/proposed_universe.csv --aliases $U/hkex_aliases.csv --out /tmp/hk     # 4 reports
    arp documents fetch-urls --urls $D/report_urls.csv --out /tmp/urls                                  # 44 reports
    arp documents ingest-local --manifest /tmp/hk/manifest.csv --files /tmp/hk
    arp documents ingest-local --manifest /tmp/urls/manifest.csv --files /tmp/urls                      # about 6 min (pypdf)
    arp documents annual-index --universe proposed --universe-file $D/proposed_universe.csv             # no --embed
    arp documents coverage --universe proposed --universe-file $D/proposed_universe.csv --missing proposed_missing.csv

`ingest-local` files each report under the company's ledger UUID (`documents_dir/<UUID>/10-K/`), the folder a theme run reads, and records that UUID as a universe id of the company. Files an older `ingest-local` put under the universe key (e.g. `NEL-ASA`) are not read by a run: run `ingest-local` again, or link the folder (no symlink list needed after that). A company can now hold two active UNIVERSE ids (its file id and its UUID); `universe_key()` takes the smallest, so the UUID can win over the file id, which is harmless. If a phantom company already holds the UUID as its universe id, that row is reported as a problem ("merge the phantom first") and the rest of the manifest goes on.

The World ledger (`import-strata`) is not needed for this universe. Add `--embed` to the second `annual-index` only for a shortlist
(about 6 chunks/s on 4 cores).

Measured on a freshly built scratch ledger: EDGAR alone 19 of 77; with HKEXnews and the URL list **66 of 77**, 66 documents, 83,353 chunks,
all published 2025-12-17 or later (inside the 548-day window), no vectors. Still without a source (11): ESS Tech, Auras Technology,
Asia Vital Components, Camtek, Suzlon, TPI Composites, CS Wind, Wallbox, Pod Point (PDF not readable by pypdf), ADS-TEC Energy, SK Signet.
The `reason` column of `proposed_missing.csv` says so.

`data/report_urls.csv` (44 rows, one per company, keyed by ISIN for EM-index companies and by `company_id` for the others) holds links found
on the investor page, the exchange or a filing site, all checked to download as PDF. The `language` column marks what is not English:
LG ES (Korean; English financial statements exist), EVE, Gree, Hexing, Envicool, Windey, Sany Renewable, Phnix, TGOOD (Chinese), Corona
(Japanese), Meier Tobler (German), Industrie De Nora (Italian). `note` marks partial documents (financial statements only: Delta, Enapter,
Tantalus; Sungrow English summary). The full-text index uses the `simple` configuration, so English theme keywords find nothing in
Korean, Chinese or Japanese text; count such a company as indexed, not as findable by an English query.

## Round 4 (2026-12-12, paused before the PR): LEIs, ESEF and US proposals

State: code and tests on branch `claude/annual-index-round4`, no PR, no coverage measured for the World ledger yet.

- `arp documents resolve-leis [--universe msci_world | --universe-file F]`: ISIN to LEI from GLEIF (free; 60 requests a minute, so one a second and a longer wait after HTTP 429). First run on the World ledger: 909 of 1,200 got a LEI, 241 have no GLEIF record, 11 share an issuer with another ledger company (A and B shares), 7 hit the rate limit (run it again). The ESEF source needs the LEI; run it before `annual-index --fetch`.
- ESEF (`filings.xbrl.org`) answers from the cloud, but the egress proxy drops some connections ("tunnel closed mid exchange") and answers slowly (7-24 s for a 6 KB list). The ESEF source now tries a request three times. Run few fetches at once. Recent filings exist for most EU/UK companies (2025-12-31 for most); packages are 5-50 MB; one UK package was refused by the XML parser (text node too long).
- In a run, `universe_step(run_store, settings)` looks up each US-listed proposal the ledger lacks in the SEC ticker list (the name must agree, so Siemens Energy "ENR" is not Energizer), registers it under its CIK and has EDGAR fetch and index its 10-K, 20-F or 40-F (`arp/retrieval/sec_proposals.py`). SEC not answering leaves it off the ledger with an open point.
- Not reachable or not useful from the cloud: EDINET (Japan) answers but needs a free API key (HTTP 401 without one) and delivers Japanese text, which English full-text queries do not find; the FCA National Storage Mechanism API answers "Invalid index"; `www.sec.gov` needs the EDGAR user agent (403 without). Reachable: GLEIF, filings.xbrl.org (flaky), data.sec.gov, TDnet and JPX (disclosure lists only), investor pages of Daikin, Tokyo Electron and Schneider Electric (the report link must still be found per company).
