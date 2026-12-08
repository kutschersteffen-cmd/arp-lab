"""Writes the part of a STRATA `output/dataset.json` that `arp db companies import-strata` reads (spec
company-data-model, slice 3): the MSCI World constituents without their valuations, and the deep companies'
period end and breakdowns. The result is committed to arp-demo-data as company-data/strata-msci-world.json."""

import argparse
import json
from pathlib import Path

from arp.db.strata_dataset import trim_dataset


def edge_drop_list() -> frozenset[tuple[str, str, str]]:
    """The supply edges whose snippet is no supply relation (competitor lists, biographies), reviewed by hand."""
    rows = json.loads((Path(__file__).parent / "strata_edge_drop.json").read_text(encoding="utf-8"))
    return frozenset((r["source_ticker"], r["target_ticker"], r["relation"]) for r in rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    extract = trim_dataset(json.loads(args.dataset.read_text(encoding="utf-8")), edge_drop_list())
    args.out.write_text(json.dumps(extract, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(extract['msci_world']['constituents'])} constituents, {len(extract['companies'])} companies -> {args.out}")


if __name__ == "__main__":
    main()
