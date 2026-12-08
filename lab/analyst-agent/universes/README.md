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
