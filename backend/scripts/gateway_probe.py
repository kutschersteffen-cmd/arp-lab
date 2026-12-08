"""Measure the model gateway: how long calls take and how many a minute it carries at each concurrency.

Plan milestone M0: the analyst agent's 10-minute promise rests on about 480 calls at around 12 in parallel.

    cd backend && python scripts/gateway_probe.py --calls 24 --concurrency 1,4,12

Each concurrency sends --calls tiny structured calls through the platform LLM client (the real model, or the stand-in
when ARP_STANDINS_DIR is set) and prints `concurrency=N p50_s=.. p90_s=.. errors=.. calls_per_min=..` (successful calls only). Paid: a few cents.
"""

from __future__ import annotations

import argparse
import asyncio
import math
import time
from statistics import median

from pydantic import BaseModel

from arp.config import get_settings
from arp.llm.factory import build_llm_client


class GatewayProbe(BaseModel):
    answer: str


async def probe(llm, calls: int, concurrency: int) -> dict[str, float]:
    gate = asyncio.Semaphore(concurrency)
    seconds: list[float] = []
    errors = 0

    async def one() -> None:
        nonlocal errors
        async with gate:
            start = time.perf_counter()
            try:
                await llm.complete_structured(
                    system="Answer with one word.", prompt="Say ok.", output_model=GatewayProbe, max_tokens=16,
                )
            except Exception:  # any failure of a call counts as an error; the probe only measures
                errors += 1
                return
            seconds.append(time.perf_counter() - start)

    wall = time.perf_counter()
    await asyncio.gather(*(one() for _ in range(calls)))
    wall = time.perf_counter() - wall
    ordered = sorted(seconds)
    return {
        "p50_s": median(ordered) if ordered else 0.0,
        "p90_s": ordered[max(0, math.ceil(0.9 * len(ordered)) - 1)] if ordered else 0.0,
        "errors": errors,
        "calls_per_min": len(seconds) / wall * 60 if wall else 0.0,  # successful calls only
    }


def format_line(concurrency: int, result: dict[str, float]) -> str:
    return (f"concurrency={concurrency} p50_s={result['p50_s']:.2f} p90_s={result['p90_s']:.2f} "
            f"errors={int(result['errors'])} calls_per_min={result['calls_per_min']:.1f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--calls", type=int, default=24, help="calls per concurrency level")
    parser.add_argument("--concurrency", default="1,4,12", help="comma-separated levels")
    args = parser.parse_args()
    llm = build_llm_client(get_settings())
    for level in (int(x) for x in args.concurrency.split(",")):
        print(format_line(level, asyncio.run(probe(llm, args.calls, level))))


if __name__ == "__main__":
    main()
