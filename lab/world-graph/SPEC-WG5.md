# WG-5 Weltgraph: disclosed company relations through the ARPv2 pipeline (lab prototype)

Status: Draft 2026-12-08, for a builder in arp-lab. Plan: https://claude.ai/artifact/7kn4tGbdq7D94x2Pm23mXM (Paket B, "Firmenkanten aus Offenlegungen", target 18 Dec).
Steffen 2026-12-08: the mass extraction runs "direkt über die ARPv2-Pipeline", not a separate script.

## Goal

For the MSCI World companies with an SEC annual report (719: 10-K, 20-F, 40-F), extract the company-to-company
relations they disclose, each with a verbatim quote, and store them as proposed rows in `company_relations`.
Target: at least 2,000 relations, precision >= 0.85 on a 50-row sample, and the known edges found (AC-9).

## What already exists (use it, don't rebuild it)

- Reports: `arp xbrl fetch --market sec` already stored each company's latest annual report (inline XBRL
  xhtml) under `data/xbrl/<cik>/` (`XbrlStore.file_path(key, "report")`, `report_meta`). Segments come from
  the same run (`lab/world-graph/export_segments.py`); WG-5 is only about relations.
- Document index and retrieval: `arp/retrieval/index.py::index_documents`, `arp/retrieval/evidence.py::find_evidence`.
- Grounding: `arp/grounding.py::is_grounded(quote, source_text)`.
- Relations table: `company_relations`, kinds `parent_of`, `supplier_of`, `ppa_supplier_of` (`arp/db/models.py::RELATION_KINDS`);
  `arp/db/company_enrich.py` shows how STRATA edges are written (customer links are `supplier_of` reversed).
- Registry lookup: `company_for_ref` / `company_for` in `arp/db/companies.py`.
- Model in the cloud: `demo-data/prep/claude_cli_llm.py` (the `claude -p` client used to build the demo pack).
  In the corporate environment the same code runs on the Gemini gateway client; nothing model-specific in WG-5 code.

## What is missing (the build)

1. A list-valued extraction. Today every field is one scalar per period (`arp/extraction/extractor_agent.py::_typed_draft`).
   WG-5 adds one structured call per company and question that returns a list of
   `{counterparty, relation, share_pct | null, quote}`, with `relation` in `customer`, `supplier`, `sole_source_supplier`,
   `contract_manufacturer`, `ppa_seller`. Prototype it in `lab/world-graph/relations.py`; do not change the field
   register. The port to v2 later turns it into a field kind.
2. Four questions, each with its own `find_evidence` query terms: major customers (>= 10 % of revenue, named or
   "Customer A"), single or sole source suppliers named, contract manufacturers and foundries, power purchase agreements.
3. Grounding and resolution: drop a relation whose quote is not grounded in the retrieved chunk text; resolve the
   counterparty name against the registry; keep unresolved names as text (no new companies are created).
4. Store: `company_relations` rows with status proposed and provenance (document, chunk id, quote, question, model).
   Anonymous customers ("Customer A") are kept as a share on the company, not as an edge.
5. CLI in the lab script: `relations run --universe <csv> [--limit N]`, `relations show <isin>`, `relations export --out <csv>`.

## Acceptance

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | a fixture report chunk with "TSMC manufactures substantially all of our wafers" | `relations run` on that company | one proposed row: counterparty TSMC resolved to the registry company, relation `contract_manufacturer`, kind `supplier_of` from TSMC to the company, the quote stored | unit |
| AC-2 | a model answer whose quote is not in the chunk text | `relations run` | no row stored; the run log counts it under `ungrounded` | unit |
| AC-3 | "Customer A accounted for 12 % of revenue" | `relations run` | no edge; the company gets an anonymous-customer share 12.0 with the quote | unit |
| AC-4 | a counterparty name not in the registry | `relations run` | row kept with the name as text and no counterparty id; no company created | unit |
| AC-5 | a company run twice | `relations run` | the second run adds no duplicate rows | unit |
| AC-6 | the model returns an empty list | `relations run` | no rows, company counted under `none_disclosed` | unit |
| AC-7 | 719 SEC companies | `relations run --universe` in the cloud with the claude CLI client | prints counts per relation and `ungrounded`, `none_disclosed`, `failed`; >= 2,000 stored relations | eval |
| AC-8 | 50 random stored relations | hand check against the quote | >= 43 correct (precision >= 0.85) | eval |
| AC-9 | known edges: NVIDIA, AMD, Apple, Qualcomm <- TSMC; ASML <- Carl Zeiss | after AC-7 | each is stored | eval |

Must not change: v2 extraction fields, the field register, existing `company_relations` rows.
