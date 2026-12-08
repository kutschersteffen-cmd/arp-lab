# Run sheet: ARPv2 for the tech team, 1 Dec 2026 (60 minutes)

ARPv2 on the bank's Jupyter / AI workspace, Gemini only. 30 minutes architecture (deck, WP6), 30 minutes
features on prepared data. Every scene below runs on the demo data package; only A3 (Nucor) starts a model
call live. Each scene has a fallback.

Live extraction on prepared documents (RWE, Heidelberg Materials, Nucor): `RUN_SHEET_LIVE_EXTRACTION.md`.

Storyline companies: RWE, E.ON, Engie, BASF, thyssenkrupp, Heidelberg Materials, NextEra, Duke Energy, Dow
(prepared) and Nucor (live). Reports: `documents.csv`, the 2025 annual reports or 10-Ks.

Say it on screen: the prepared results were computed in a cloud session with Claude (Anthropic), not Gemini,
because no Gemini key was available there. Prompts, schemas, grounding checks and the review flow are the
product's own; only the model differs. The live Nucor run in the bank uses Gemini.
Docling read the prepared reports with its fast table mode; the bank uses the default.

## Day before

1. Start ARP: `scripts/launch_jupyter.sh up`, then `scripts/launch_jupyter.sh check`: every line `ok`.
   `users` once before, if `config/users.json` does not exist (two approvers; the second one is for the
   four-eyes step).
2. Load the data package into a new, empty database (create it, then point `ARP_POSTGRES_DSN` at it in
   `backend/.env`), from `backend/`:

       python scripts/demo_pack.py import <path>/arpv2-demo-pack.tar.gz

   Every line must read `ok`. It restores the database, puts the runs, reports and parsed text under the
   folders your settings name, and migrates to the current revision. Then fill the company ledger (about 90 s,
   ends with `1200 companies (...)`):

       python -m arp db companies import-strata --dataset <path>/arp-demo-data/company-data/strata-msci-world.json

   Then `scripts/launch_jupyter.sh down`
   and `up` again so the API reads the restored data.
3. Sign in with the first token. Open each scene's page once (below), so nothing is cold in the show.

## 0 to 30 · Architecture

Deck (WP6). Optional live proof: `python3 .github/scripts/arch_guard.py --strict` (about 1 s, empty
allowlist), `arp db current`, the PR history of the factory night on GitHub.

## 30 to 40 · Argus: transition plan extraction

A1 (prepared). Argus (`#/argus`) → the extraction "Transition plan indicators", 9 companies, reporting year
2025, status Finished. Step 5 Results: one row per company, 72 indicators (64 questions plus derived
walk/talk and coverage values), approved values marked as approved.
Fallback A1: Needs you (`#/review`) shows the same values with their passages.

A2 (prepared, walkthrough). Walkthrough (`#/argusWalkthrough`) → RWE → indicator A_headline_1 ("Does the
company report an absolute GHG emission reduction target?"): the answer, the cited passage on the report
page, the verifier's verdict, the grounding check and the reviewer's approval.
Comparison with ARPv1: `demo-data/argus/RWE_v1_comparison.md` lists the 64 indicators side by side with the v1
reference answers (`RWE-transition-plan-answers-2025.csv`); agreement figure at its top.
Fallback A2: open the RWE row in A1 and click a value: the same passage and verdicts.

A3 (live, about 10 minutes in the background). Argus → New extraction → step 1: upload
`demo/showcase/companies.csv` and keep only Nucor (or the single-company form: Nucor Corp, LEI
549300GGJCRSI2TIEJ46) → step 2: attach `NUE_annual_report_2025.pdf` → step 3: show the settings (template
"Transition plan indicators", models from `ARP_LLM_MODEL` / `ARP_LLM_VERIFIER_MODEL`, mode) → Start. The
package holds Nucor's parsed text, so the run skips parsing and goes straight to the model. It comes back
in the reserve slot.
Fallback A3: show the run's progress (step 4) and the prepared Dow results as "what it will look like".

A4 (prepared, Green CapEx). Argus → the extraction "Transition capex, R&D and redline facts"
(`sch_transition_capex`), all 10 companies, 2025: total and low-carbon capex with the share, planned capex, R&D
and the redline facts (new unabated coal, new blast furnace, new oil and gas). Step 5 Results → CSV export: the
reviewed values. The same export as a workbook, with a company-by-field sheet, is
`demo-data/argus/green_capex_2025.xlsx` (CSV beside it).
Fallback A4: open the xlsx.

## 40 to 48 · R&D Lab

R0 (prepared, only if the radar scan was run, see `demo-data/prep/README.md` step `radar`). R&D Lab Overview
(`#/rdLab`): the chart of what is gaining momentum and the companies acting on the rising themes; click a dot for
the Theme Radar page. The package has no scan unless prep ran it: the Overview then says "No scans yet", so skip R0.
Fallback R0: skip it; do not start a scan live (it fetches news and SEC feeds and takes minutes).

R1 (prepared). Thematic Universe (`#/theme`) → the run "Electrolyser makers" on 29 companies of the
golden set's holdout split: verdict, evidence and confidence per company; the Run quality box shows the
holdout precision and recall against the hand-checked labels (`backend/tests/golden/exposure/electrolyser_makers/`).
Click one passage of Nel or ITM Power.
Fallback R1: Taxonomy Library → "Electrolyser makers" and the scorecard numbers from `demo-data/rd-lab/README.md`.

R2 (prepared, depends on WP9). Company page of Kinder Morgan or Marathon Petroleum (`#/companies/<ref>`) →
Risk factors: each Item 1A risk with its quote and the mitigation quotes. Data: `demo-data/us-risk-factors/`
(PR #129). Avoid ExxonMobil: its 10-K gives 2 risks (short headings count as categories).
Fallback R2: `demo-data/us-risk-factors/summary.csv` and one `views/KMI/2025.json` in the Data Library.

R3 (prepared and live). Taxonomy Library (`#/taxonomy`) → "Electrification value chain": 36 activities
along the chain (critical raw materials, components, grid technologies, storage, heat pumps, EV charging,
industrial electrification), each with its role, keywords and the quote from its source (EU Net-Zero
Industry Act, Critical Raw Materials Act, EU grid action plan, US DOE grid modernization, EC electrification
page). Then the authority taxonomy run left in review: the raw draft with duplicates, how the analyst merges
them and accepts. This is how a theme's activities get defined.
Fallback R3: the ratified taxonomy alone.

## 48 to 53 · Transition Intel

T1 (prepared). Transition Intel (`#/transitionIntel`) → Indicators: the 64 bundled ACT indicators, one
custom indicator (coal exit date, Ratified/Custom) and one proposed by the analyst ("executive pay tied to a
GHG target", ✎ Proposed). Ratify it live as approver: that is the schema-definition process.
If #124 is merged: Plan Analysis lists the 9 Argus companies from their approved values (plus Nucor from its
seeded inputs), then Policies & Pathways.
Fallback T1: Indicators only.

## 53 to 58 · Agents and StewardIQ

Agent panel: two prepared questions on the demo data (WP6 holds them with checked answers). StewardIQ: per
the plan, WP2 decides what is shown. Data in the package: the Issuer War-Room for RWE and BASF (real N-PX
votes of iShares MSCI World, invented engagement, commitments with target dates) and the Triage Inbox with 4
items to ratify (sign in as approver1; analyst1 proposed them) and 1 ratified.

## 58 to 60 · Reserve

A3's results, questions.

## Build the package again

In a cloud session, from `backend/`: `bash ../demo-data/prep/prep_stack.sh up` (see `demo-data/prep/README.md`),
then the steps in that README, then `python scripts/demo_pack.py export --out arpv2-demo-pack.tar.gz`.
