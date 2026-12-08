# arp-lab

Prototype repo for three ARPv2 extensions, decided by Steffen on 2026-12-08:

- `lab/world-graph/` – Weltgraph (all supply chains)
- `lab/early-warning/` – Themen-Frühwarnung (themes before the market)
- `lab/analyst-agent/` – Analyst-Agent (question to universe, rating, evidence, deck)

The code base is a snapshot of `Agentic-Research-Pipeline-v2` main at `fd1c0bf` (first commit).
Prototypes may change v2 code here. After Steffen's verdict on a prototype, it is ported to v2
through the normal factory (spec, holdouts, review); nothing here merges into v2 directly.

Light process: short spec, builder, review; each plan's own eval is its gate (no holdouts).
CI: only `.github/workflows/ci.yml` runs. The other v2 workflows (holdouts, main guard,
schedules, images, release, PR guards, golden set) stay in `.github/workflows/`, because tests read
them, but are disabled in the repo's Actions settings. Dependabot is off (no `dependabot.yml`).
`ci.yml` frees runner disk first: the private repo's runners ran out of space installing the extras.

Keeping up with v2: the snapshot has no v2 history. To bring in newer v2 main, apply
`git diff <last synced v2 sha>..<new v2 sha>` from a v2 clone and note the new sha here.

Last synced v2 sha: fd1c0bfbaefc2a9ffee2c92960b67bfac052be9a
