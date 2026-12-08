# US risk factors (demo data)

Item 1A risk factors from the latest 10-K of 20 US companies (10 Tech, 10 Energy), extracted with
ARPv2's company risk view (`arp risk-view`). Prepared 2026-11-29 for the tech-team demo.

## Files

| File | What it is |
|---|---|
| `companies.csv` | The 20 companies: ticker, name, sector, sub-industry, optional `cik` override |
| `filings.json` | Per company: CIK, accession number, form, filing date, fiscal year, SEC `source_url`, size |
| `views/<TICKER>/<FY>.json` | The native risk view JSON, exactly as `arp risk-view batch --out views` writes it |
| `summary.csv` | Per company: risk count, risks with mitigations, mitigation quotes, risks per theme |
| `fetch_10k.py` | Downloads the 10-Ks through `arp.ingestion.edgar.EdgarDocumentSource` and writes `manifest.csv` |
| `rebuild_views.py` | Re-applies the current heading rules to the downloaded 10-Ks and carries the earlier quotes and themes over, without model calls |
| `run_risk_view_claude_prep.py` | Prep-only runner: `build_risk_view` with the model calls answered by the `claude` CLI |

Raw filings are not committed (about 85 MB); `filings.json` has the URL of every one.

Each risk has `heading` (verbatim from the filing), `category` (the 10-K's sub-heading, 40 characters or fewer),
`theme` (a key from `backend/arp/risk_view/data/themes.json`, or `other`), `section` (`Item 1A`) and `mitigations`:
quotes the model picked from the risk's own body, kept only if `arp.grounding.is_grounded` finds them verbatim
in that body (`dropped_quotes` counts the rejected ones).

## How this run differs from the product

- **Model.** The cloud prep session had no Gemini key, so the mitigation quotes were chosen by Claude
  (Sonnet, through the `claude` CLI). The grounding check is the product's own, so every quote is still verbatim
  from the filing. In the corporate workspace, rerun with Gemini to reproduce it with the configured model.
- **Themes.** The product labels themes with a local NLI model from huggingface.co, which the cloud could not
  reach. Here each heading was labelled by Claude with the same theme keys. The product run will label
  differently in places.
- **ExxonMobil.** The ticker XOM now maps to ExxonMobil Holdings Corp (CIK 2115436), which has not filed a 10-K
  yet, so `companies.csv` pins the operating company, CIK 34088 (10-K filed 2026-02-18).
- **ExxonMobil has only 2 risks.** Its 10-K uses short run-in headings ("Economic conditions.") of 40 characters
  or fewer, which the spec treats as category headings. This is the spec's rule (company-risk-view, row 3), not a
  data error.
- One mitigation call (of 684 in the second run) returned malformed JSON three times; that risk has no mitigations.
- The section finder fix in PR #128 (non-breaking spaces, contents entries, cross-references) was applied
  before this run. Without it Broadcom, SLB and Marathon Petroleum give 0 risks and Chevron gives MD&A text.
  The run used the PR's first commit, which still labelled six `Item\xa01A.` filings (AMZN, AVGO, COP, CSCO, MPC,
  OXY) `Item 3.D`; the section label was corrected to `Item 1A` afterwards, as the PR's final code writes it
  (the section spans are identical for all 20 filings).

- **Heading cleanup (rebuilt 2026-11-29).** The first run took every bold or italic line as a risk: group headings
  ("Risks Related to …", ALL CAPS), intro lines, forward-looking-statement boilerplate, quoted cross-references
  ("See “—…”"), page headers and split headings (Broadcom, Occidental's CO₂). The heading rules in
  `backend/arp/risk_view/view.py` now drop or merge these, and `rebuild_views.py` rebuilt `views/` from the same
  filings: 643 risks became 563, and all 272 mitigation quotes were kept, each on the risk whose body holds it.
  Themes carry over by heading; 7 headings the first run had split or merged were labelled by hand (listed in
  the script).

## Reproduce in the corporate workspace

From `backend/` with the backend installed and `ARP_GEMINI_API_KEY` set:

```bash
python ../demo-data/us-risk-factors/fetch_10k.py --companies ../demo-data/us-risk-factors/companies.csv --out /tmp/us10k
arp risk-view batch --manifest /tmp/us10k/manifest.csv --out ../demo-data/us-risk-factors/views
```

`fetch_10k.py` sends the generic `edgar_user_agent` from settings and pauses between requests (SEC allows 10 per second).
