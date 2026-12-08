# Legacy packages are mapped to domains, and their cross-domain imports only shrink

Most backend code still lives in top-level packages (`arp.extraction`, `arp.research`, `arp.stewardship`, ...), not under `arp/domains/`. The layer rule "cross-domain only via `arp.domains.<B>.public`" therefore covered almost nothing. `arch_guard.py` now maps every top-level legacy package to one of the five bounded contexts or to the shared kernel (`LEGACY_DOMAINS`), and treats an import from a package of domain A into a package of domain B as a cross-domain edge. Calls into another domain go through `arp.domains.<B>.public`; shared-kernel packages (db, storage, schemas, config, llm, ingestion, discovery, retrieval, job_runtime, orchestration, reporting, ...) may be imported from any domain.

The 39 edges that existed when the map landed (36 on 2026-11-29, plus the 27 shared-kernel edges below) are listed module by module in `.github/arch_domain_baseline.json`. The baseline is a ratchet: a new edge fails CI (also under `--strict`), a removed edge that is still listed fails too until `python3 .github/scripts/arch_guard.py --prune-domain-baseline` drops it, and a new top-level package fails until it is added to the map. Pruning never adds edges; adding one means editing the JSON by hand, which shows up in the diff; review any PR that adds a line. Importing another domain's internals (`arp.domains.<B>.<not public>`) from a legacy or shared-kernel package is a cross-domain edge too.

Edges at baseline, by direction:

| From → to | Edges | Main source |
|---|---|---|
| transition → argus | 10 | `transition_barrier`, `transition_data`, `transition_alignment` use `checks`, `extraction`, `presets` |
| argus → transition | 9 | `checks.action_check` and `review` read `transition_data` / `transition_barrier` |
| data_hub → stewardiq | 9 | `portfolio` (8) and `showcase` (1) import `stewardship` |
| rd_lab → argus | 5 | `research` calls `extraction` |
| argus → data_hub | 3 | `extraction` uses `publish`, `review` reads `holdings` |
| rd_lab → data_hub | 2 | `research` reads `portfolio` |

The map is a judgement call. Putting `discovery` and `ingestion` in argus instead of the shared kernel would raise rd_lab → argus to 39 edges and the total to 81; we keep them shared because research, extraction and XBRL all fetch documents through them. Moving a package to another domain is a one-line change in `LEGACY_DOMAINS` plus a regenerated baseline. Shared-kernel packages importing domain packages (for example `orchestration` → `extraction`) count as cross-domain edges too since 2026-11-29: 27 edges are baselined, so the baseline holds 63.

| Shared kernel → domain | Edges | Main source |
|---|---|---|
| `orchestration` → argus, rd_lab, data_hub | 12 | `plan_steps`, `resume` call `extraction`, `research`, `xbrl_pipeline`; `publishing_scheduler`, `reground` call `publish` |
| `golden_set` → argus, stewardiq, rd_lab | 9 | `precision`, `retrieval`, `runner` call `extraction`; `refine`, `role_runner` |
| `ask` → data_hub, argus | 3 | `portfolio.qa_agent`, `smart_search`, `review.items` |
| `discovery` → data_hub | 2 | `holdings.validate` |
| `scale` → argus | 1 | `extraction.pipeline` |

## Plan to reach zero (after the demo, one PR per group)

Run `--prune-domain-baseline` after each; the list shrinks visibly.

1. **transition ↔ argus (19).** Most of it is transition code living in argus packages: move `presets/transition_*` and `checks.action_check` into the transition domain, move `checks.numeric` and `extraction.field_graph` into the shared kernel, and let `review.decide` and `review.items` read ratings through `arp.domains.transition.public`.
2. **data_hub → stewardiq (9).** `portfolio.monthly_run` and the monitoring scheduler are StewardIQ orchestration: move them into the stewardiq domain, or have stewardiq register them through `arp.platform.hooks`. `showcase.load` then uses `stewardiq.public`.
3. **Shared kernel → domains (27).** `orchestration` and `golden_set` are composition code: register the extraction, research and publish runners through `arp.platform.hooks` in `wire()` (as `register_extraction_runner` already does) instead of importing the packages. `ask`, `discovery` and `scale` go through the `public` facades: that removes the edge from the baseline but keeps the shared kernel depending on a domain, a deliberate trade-off for these three small cases; if it hurts, give them hooks too.
4. **rd_lab → argus (5).** `research` uses the existing extraction-runner hook or `argus.public`.
5. **argus → data_hub (3) and rd_lab → data_hub (2).** Go through `data_hub.public`; `portfolio.climate.schemas` and `datapoint_mapping` move into `schemas` in the shared kernel.

`risk_view` (v1 port P2) is mapped to `rd_lab`.
