# Building the demo data package (prep only)

How the database behind `demo/showcase/RUN_SHEET_V2.md` is built, in a cloud session, and how it becomes one file
for the bank workspace. None of this runs in the product.

## What is in the package

| Scene | Data | Built by |
|---|---|---|
| Argus A1, A2 | Extraction "Transition plan indicators" on the 2025 reports of RWE, E.ON, Engie, BASF, thyssenkrupp, Heidelberg Materials, NextEra, Duke Energy, Dow. Values with no review reason approved (four-eyes where asked), the rest left in Needs you | `argus`, `approve` |
| Argus A3 | Nucor's 10-K parsed into `document_store`, so the live run skips parsing; Nucor itself is not extracted | `nucor` |
| Argus A4 | Green CapEx: extraction "Transition capex, R&D and redline facts" (`sch_transition_capex`) on all 10 reports, approved like A1, exported to `demo-data/argus/green_capex_2025.csv` and `.xlsx` | `capex` |
| R&D Lab R1 | Golden-set taxonomy `tax_electrolyser_makers` ratified, theme run on the 29 holdout companies that have a report, holdout scorecard (Run quality box) | `electrolyser` |
| R&D Lab R3 | Taxonomy "Electrification value chain" (authority run, reviewed: duplicates removed, accepted, ratified, schema released) and a second identical run left in review | `electrification` |
| Transition Intel T1 | One custom indicator ratified (coal exit date), one proposed (executive pay tied to a GHG target); Nucor's inputs so Plan Analysis lists it | `indicators`, `inputs` |
| StewardIQ | Issuer War-Room for RWE and BASF (`seed_war_room_demo.py` from PR #160), the real N-PX votes of iShares MSCI World (`data/voting/npx_urth/`, `arp stewardship load-npx`) with one vote linked per engagement objective, commitment target dates; Triage Inbox (PR #167): 4 items to ratify (one per category, proposed by analyst1), 1 ratified. Engagement content is invented | `war_room`, `triage` |
| Risks on the company page | US risk factors of 20 SEC 10-Ks (`demo-data/us-risk-factors/`, PR #129/#164) as company facts: 563 risks, 272 mitigations, 1398 facts, each cited to its 10-K | `risk_facts` |
| R&D Lab Overview, Theme Radar | Three real radar scans over the 10 showcase companies, one per ISO week (KW46 to KW48 of 2026, as of the Sunday of each week), so the radar chart, the table and the flags (new, rising, cooling) have three periods. Each scan reads what GDELT, SEC EDGAR full-text search and the regulator feeds really published up to the end of its week: `prep_patches.py` sets the scan clock from the file `radar_as_of`, and `build_demo_db.py` fetches the sources into the signal store first (GDELT drops connections from a shared cloud address, so each of its four queries is retried, up to 40 times, until it answers; EDGAR and the feeds get 3 tries). Needs internet and the `emerging_themes` and `embeddings` extras. A live scan in the demo becomes the fourth period. If the step is killed, delete `$ARP_DEMO_STATE/radar_as_of` before anything else: while it exists the API and worker run on the fake clock | `radar` |
| Clean-up | Duplicate report registrations merged, the two Xtrackers fund positions in MSCI EM removed | `dedupe_documents`, `drop_fund_positions` |
| Showcase base | The 10 companies, the "Showcase companies" universe, the reports, public ETF portfolios with simulated ESG history (`arp showcase load`) | `showcase` |

Not in it yet: agent questions (WP6). The other exposure golden sets (AI data centre operators, water scarcity) are not run.

## How it differs from a run in the bank

- **Model.** No Gemini or Anthropic key in the cloud. Every model call went through the `claude` CLI
  (`claude_cli_llm.py`: Sonnet for `llm_model`, Opus for the verifier), with the product's own prompts and
  output schemas; grounding, checks, verifier and review are unchanged. Gemini in the bank will answer differently
  in places.
- **Tables.** Docling read the reports with TableFormer's FAST mode (`prep_patches.py`), about twice as fast on 4
  CPUs; the product uses ACCURATE. The parse cache key does not record the mode, so the bank reuses these parses.
- **Retrieval.** `ARP_HYBRID_RETRIEVAL_ENABLED=false`: BM25 only, no local embedding model.
- **Reports.** 8 of 10 from Steffen's Drive folder `ARP_2025_Company_Reports_10`; Engie and Heidelberg Materials are
  over the Drive connector's 10 MB limit and were downloaded from the companies' sites (same byte size as the Drive
  copies): `engie.com/app/uploads/2026/03/Universal-Registration-Document-2025.pdf`,
  `heidelbergmaterials.com/system/files/2026-03/HM_ASR25_en.pdf`.
- **Electrification sources.** The cloud has no web search, so the five source pages are given by hand
  (`ELECTRIFICATION_SOURCES` in `build_demo_db.py`).

## Rebuild

From `backend/`, with the `parsing`, `emerging_themes` and `embeddings` extras installed (and a torchvision that matches torch) and Postgres running:

```bash
createdb arp_demo2 && psql arp_demo2 -c 'create extension vector'      # an empty database
export ARP_POSTGRES_DSN=postgresql+psycopg://arp:arp@localhost:5432/arp_demo2 ARP_DEMO_STATE=/home/user/demo-state2
source ../demo-data/prep/prep_env.sh && arp db upgrade
bash ../demo-data/prep/prep_stack.sh up                                  # API + worker, model calls via claude CLI
python ../demo-data/prep/build_demo_db.py                                # one ok|FAIL line per step
python ../demo-data/argus/compare_rwe_v1.py --run <argus run id> --dsn ${ARP_POSTGRES_DSN/+psycopg/}
python scripts/demo_pack.py export --out arpv2-demo-pack.tar.gz --pyodide <pyodide-0.29.3-arp.tar.bz2>
```

The export packs each report once (files the blob store also holds come back from it on import) and leaves out the
simulated portfolio observations when `data/simulated/esg_simulated.csv` reproduces them; the import writes them again
(about 30 s).

`build_demo_db.py` expects the 10 reports in `demo/showcase/documents/`, the electrolyser golden-set documents
(`backend/scripts/fetch_exposure_documents.py`) in `/home/user/electrolyser-docs`. Model answers are cached in `/home/user/demo-cache/claude-cli`, parses in
`/home/user/demo-cache/document_store`: a rebuild with both caches takes minutes. The first full build took about
four hours, most of it docling on CPU.

Restarting the API kills the Argus and theme jobs running inside it. `prep_stack.sh down` sends SIGTERM, which a
busy API can ignore; check with `ps` and use `kill -9`, or the new API will not get the port.
