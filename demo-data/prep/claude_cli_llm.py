"""Prep-only: answer ARP's model calls with the `claude` CLI, for a cloud session without a Gemini or Anthropic key.

Import this module before ARP builds a model client (the API and the worker are started through `prep_stack.sh`).
It replaces `arp.llm.factory.LangChainAnthropicClient`, the class `build_llm_client` builds for a Claude model id,
so every pipeline keeps its own prompts, schemas, grounding and verifier; only the transport differs.
Claude model ids map to CLI aliases: *haiku* -> haiku, *opus* -> opus, anything else -> sonnet.
Never used in the product: the bank workspace runs Gemini.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
from pathlib import Path

from arp.platform.llm.base import LLMUsage

_SEM = asyncio.Semaphore(int(os.environ.get("ARP_PREP_CLAUDE_CONCURRENCY", "6")))
# Same model, prompt and schema -> same answer, so a rerun (or the golden-set scoring after a theme run) costs nothing
_CACHE = Path(os.environ.get("ARP_PREP_CLAUDE_CACHE", "/home/user/demo-cache/claude-cli"))


def _alias(model: str) -> str:
    return "haiku" if "haiku" in model else "opus" if "opus" in model else "sonnet"


def _strip(text: str) -> str:
    """The first JSON object in the answer: fences, prose and anything after the object removed."""
    t = text.strip()
    start = t.find("{")
    if start < 0:
        return t
    try:
        _, end = json.JSONDecoder().raw_decode(t[start:])
    except ValueError:
        return t[start:t.rfind("}") + 1]
    return t[start:start + end]


class ClaudeCliClient:
    def __init__(self, api_key: str = "", model: str = "claude-sonnet-5-5", **_):
        self.model = model

    async def complete_structured(self, *, system, prompt, output_model, max_validation_retries=2, images=None, **_):
        if images:
            raise RuntimeError("prep client: image calls are not supported")
        schema = json.dumps(output_model.model_json_schema())
        required = output_model.model_json_schema().get("required", [])
        key_sys = f"{system}\n\nAnswer with one JSON object only, no prose, matching this JSON schema:\n{schema}"
        full_sys = key_sys + (f"\nEvery answer must include these keys: {', '.join(required)}." if required else "")
        key = hashlib.sha256(json.dumps([_alias(self.model), key_sys, prompt]).encode()).hexdigest()
        hit = _CACHE / f"{key}.json"
        if hit.is_file():
            try:
                return output_model.model_validate_json(hit.read_text()), LLMUsage(provider="claude-cli", model=self.model, cached=True)
            except Exception:  # noqa: BLE001 -- a stale entry is asked again
                pass
        err: Exception | None = None
        text = prompt
        for attempt in range(max(max_validation_retries, 2) + 3):
            async with _SEM:
                p = await asyncio.create_subprocess_exec(
                    "claude", "-p", "--output-format", "json", "--system-prompt", full_sys, "--tools", "",
                    "--model", _alias(self.model), "--setting-sources", "", "--strict-mcp-config",
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                    cwd="/tmp")
                out, errb = await p.communicate(text.encode())
            try:
                d = json.loads(out)
                obj = json.loads(_strip(d["result"]))
                for name, f in output_model.model_fields.items():  # Sonnet often drops a required free-text field
                    if isinstance(obj, dict) and name not in obj and f.is_required() and f.annotation is str:
                        obj[name] = ""
                value = output_model.model_validate(obj)
                _CACHE.mkdir(parents=True, exist_ok=True)
                hit.write_text(value.model_dump_json())
                u = d.get("usage") or {}
                return value, LLMUsage(input_tokens=u.get("input_tokens", 0), output_tokens=u.get("output_tokens", 0),
                                       provider="claude-cli", model=self.model, attempts=attempt + 1)
            except Exception as e:  # noqa: BLE001 -- re-prompt with the error, as the real clients do
                err = e
                with open(os.environ.get("ARP_PREP_CLAUDE_FAILLOG", "/home/user/demo-logs/claude-fail.jsonl"), "a") as f:
                    f.write(json.dumps({"model": output_model.__name__, "error": str(e)[:2000],
                                        "answer": out.decode(errors="replace")[:4000]}) + "\n")
                text = f"{prompt}\n\nYour previous answer was invalid ({str(e)[:500]}). Answer again with valid JSON only."
        print(f"prep client: model call failed: {err}", file=sys.stderr)
        raise RuntimeError(f"claude CLI call failed: {err}")


import arp.llm.factory as _factory  # noqa: E402

_factory.LangChainAnthropicClient = ClaudeCliClient
