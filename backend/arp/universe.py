from __future__ import annotations

import csv
import json
from pathlib import Path

from pydantic import ValidationError

from arp.core.errors import ClientInputError
from arp.core.nace import nace_known, normalise_nace
from arp.core.safe_path import file_inside
from arp.schemas.common import CompanyRef


class UniverseRejected(ClientInputError):
    """A universe file holds a sector code that is not valid; `str(e)` is the user-facing message."""


def check_sector_codes(company: CompanyRef) -> CompanyRef:
    """Normalises `nace_code` and validates it and `gics_code`; blank codes count as absent."""
    update: dict[str, str | None] = {}
    if company.nace_code is not None:
        raw = company.nace_code.strip()
        code = normalise_nace(raw) if raw else None
        # "7.29" would normalise to "72.9"; the message shows what the user wrote.
        if code is not None and not nace_known(code, company.nace_rev):
            raise UniverseRejected(
                f"unknown NACE Rev. {company.nace_rev} code '{raw}' for company '{company.company_id}'"
            )
        update["nace_code"] = code
    if company.gics_code is not None:
        raw = company.gics_code.strip()
        if raw and not (raw.isascii() and raw.isdigit() and len(raw) in (2, 4, 6, 8)):
            raise UniverseRejected(f"bad GICS code '{raw}' for company '{company.company_id}'")
        update["gics_code"] = raw or None
    return company.model_copy(update=update)


def load_company_universe(path: str | Path) -> list[CompanyRef]:
    """Loads the user-supplied starting company universe from CSV or JSON.

    CSV columns: company_id, entity_id, name, ticker, website, cik, lei, isin, country, sector,
    isic_code, nace_code, nace_rev, gics_code, regimes, fiscal_year_end (MM-DD, e.g. 03-31;
    resolves "FY2024"-style period labels) -- company_id, name required; the rest optional. JSON: a list of objects
    with the same fields. This is intentionally the single entry point the
    API, CLI, and scheduler all use, so a universe file behaves identically
    everywhere.
    """
    path = Path(path)
    if path.suffix.lower() == ".json":
        try:
            rows = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            raise UniverseRejected("The file is not valid JSON.") from exc
    elif path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    else:
        raise UniverseRejected(f'Unsupported file type "{path.suffix}". Upload a .csv or .json file.')

    companies: list[CompanyRef] = []
    seen: set[str] = set()
    for n, row in enumerate(rows, start=1):  # rows counted from 1 at the first data row
        clean = {k: (v if v not in ("", None) else None) for k, v in row.items()}
        if clean.get("nace_rev") is None:
            clean.pop("nace_rev", None)  # blank -> default "2"
        for k in ("nace_code", "nace_rev", "gics_code"):  # JSON numbers (7.29) are validated as text
            if clean.get(k) is not None:
                clean[k] = str(clean[k])
        if isinstance(clean.get("regimes"), str):  # a CSV cell: "CSRD; SFDR"
            clean["regimes"] = [r.strip() for r in clean["regimes"].replace(",", ";").split(";") if r.strip()]
        elif clean.get("regimes") is None:
            clean.pop("regimes", None)
        try:
            ref = CompanyRef(**clean)
        except ValidationError as exc:  # the first bad field of the first bad row, in words, not pydantic's text
            field = str(exc.errors()[0]["loc"][0])
            problem = "is required" if clean.get(field) is None else "is not valid"
            raise UniverseRejected(f"Row {n}: {field} {problem}.") from None
        company = check_sector_codes(ref)
        if company.company_id in seen:
            raise UniverseRejected(f"duplicate company_id '{company.company_id}'")
        seen.add(company.company_id)
        companies.append(company)
    return companies


from arp.db.companies import resolve_universe  # noqa: E402, F401


def saved_universes(runs_dir: str | Path) -> list[str]:
    """File names of the saved universes: `.json`/`.csv` files directly in `<runs_dir>/_universes`, sorted."""
    folder = Path(runs_dir) / "_universes"
    return sorted(p.name for p in folder.glob("*")
                  if p.suffix.lower() in (".json", ".csv") and not p.name.startswith(".") and p.is_file())


def not_saved_message(source: str, names: list[str]) -> str:
    return (f'"{source}" is not a saved universe. Save one on the Thematic Universe page ("Save … as a universe") or '
            "upload one there, then name it in the brief. Saved universes: " + (", ".join(names) or "none") + ".")


def universe_source_path(runs_dir: str | Path, source: str) -> Path | None:
    """The file a plan's universe `source` names: a file name in the universes folder, or a path to a file inside
    it. Anything outside the universes folder is None and is never read."""
    folder = Path(runs_dir) / "_universes"
    return file_inside(folder / source, folder) or file_inside(source, folder)


def universe_source_errors(runs_dir: str | Path, steps: list[dict]) -> list[str]:
    """One line per `universe_build` call whose `source` is neither a saved universe's name nor a saved universe file."""
    names = saved_universes(runs_dir)
    folder = Path(runs_dir) / "_universes"
    errors = []
    for step in steps:
        source = step["params"].get("source") if step["kind"] == "universe_build" else None
        if source is None:
            continue
        if str(source) not in names and file_inside(str(source), folder) is None:
            errors.append(not_saved_message(str(source), names))
    return errors


NOT_SAVED_UNIVERSE = "Universe file must be a saved universe."
UNREADABLE_UNIVERSE = "Could not read the universe file."


def saved_universe_file(universe_path: str, runs_dir: str | Path) -> Path | None:
    """Resolve `universe_path` if and only if it lies inside `<runs_dir>/_universes`."""
    return file_inside(universe_path, Path(runs_dir) / "_universes")


def load_saved_universe_file(universe_path: str, runs_dir: str | Path) -> list[CompanyRef]:
    """Load a saved universe file, raising ClientInputError if outside `_universes` or unreadable."""
    path = saved_universe_file(universe_path, runs_dir)
    if path is None:
        raise ClientInputError(NOT_SAVED_UNIVERSE)
    try:
        return load_company_universe(path)
    except UniverseRejected:
        raise
    except Exception as exc:  # noqa: BLE001 - any unreadable file is a caller input error
        raise ClientInputError(UNREADABLE_UNIVERSE) from exc
