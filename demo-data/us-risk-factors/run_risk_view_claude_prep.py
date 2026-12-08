"""Prep-only: `arp risk-view batch` with the model call answered by the `claude` CLI (no Gemini key in the cloud).

Same build_risk_view and output layout as the CLI; only the LLM client differs.
"""
from __future__ import annotations

import asyncio, csv, json, sys
from pathlib import Path

from arp.cli.risk_view import _write
import arp.risk_view.view as rv
from arp.risk_view.view import THEMES, build_risk_view
from pydantic import BaseModel

SEM = asyncio.Semaphore(int(sys.argv[3]) if len(sys.argv) > 3 else 8)
LOG = []


class ClaudeCliClient:
    async def complete_structured(self, *, system, prompt, output_model, **_):
        schema = json.dumps(output_model.model_json_schema())
        full_sys = f"{system}\nAnswer with JSON only, matching this JSON schema: {schema}"
        for attempt in range(3):
            async with SEM:
                p = await asyncio.create_subprocess_exec(
                    "claude", "-p", "--output-format", "json", "--system-prompt", full_sys, "--tools", "",
                    "--model", "sonnet", "--setting-sources", "", "--strict-mcp-config",
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                    cwd="/tmp")
                out, _ = await p.communicate(prompt.encode())
            try:
                d = json.loads(out)
                LOG.append(d.get("total_cost_usd", 0))
                txt = d["result"].strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                return output_model.model_validate_json(txt), None
            except Exception as e:  # noqa: BLE001
                err = e
        print("model call failed:", err, file=sys.stderr)
        return output_model(), None


class Theme(BaseModel):
    theme: str


THEME_SYS = ("Classify one risk heading from a 10-K into exactly one theme key, or 'other' if none fits well. Keys: "
             + "; ".join(f"{k} = {v}" for k, v in THEMES.items()))
PENDING = []


def _theme_stub(heading):  # NLI model unreachable here (huggingface.co blocked): label later with the model
    PENDING.append(heading)
    return "other"


rv._theme = _theme_stub


async def label_themes(view, llm):
    for r in view["risks"]:
        t, _ = await llm.complete_structured(system=THEME_SYS, prompt=r["heading"], output_model=Theme)
        r["theme"] = t.theme if t.theme in THEMES else "other"


async def one(row, out, llm):
    view = await build_risk_view(Path(row["path"]), row["company_id"], int(row["year"]), llm)
    await label_themes(view, llm)
    print(f"{_write(view, out)}: {view['status']}, {len(view['risks'])} risks, cost so far ${sum(LOG):.2f}", flush=True)


async def main():
    rows = list(csv.DictReader(open(sys.argv[1], newline="")))
    out, llm = Path(sys.argv[2]), ClaudeCliClient()
    await asyncio.gather(*(one(r, out, llm) for r in rows))
    print(f"calls {len(LOG)}, cost ${sum(LOG):.2f}")


asyncio.run(main())
