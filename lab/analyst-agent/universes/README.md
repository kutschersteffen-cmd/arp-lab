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
for US tickers). Use it like the other universe files:

    arp documents annual-index --universe proposed --universe-file lab/analyst-agent/data/proposed_universe.csv --fetch
    arp documents coverage --universe proposed --universe-file lab/analyst-agent/data/proposed_universe.csv --missing proposed_missing.csv

Measured on the scratch ledger: 23 of 77 (EDGAR for 19 US filers and earlier registered reports); the other 54 have no source yet.

`data/report_urls.csv` lists the three proposed companies whose report no source reached and whose link was found on the investor page or
the exchange (LG Energy Solution, Sungrow, EVE Energy), with a `language` column; the rest of the 54 still need a link or a local file
(`arp documents fetch-urls --urls data/report_urls.csv --out DIR`, then `ingest-local`). Not English: LG ES (Korean business report; English
financial statements exist), EVE (Chinese). The full-text index uses the `simple` configuration, so English theme keywords find nothing in
Korean or Chinese text; count such a company as indexed, not as findable by an English query.
