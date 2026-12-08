"""`arp theme-catalog gaps` (spec theme-catalog, slice 5, AC-30..AC-32)."""

import pytest
from typer.testing import CliRunner

from arp.cli import app
from arp.core.nace import exiobase_sector_codes, sector_name
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore

SECTORS = sorted(exiobase_sector_codes())
S1, S2 = SECTORS[5], SECTORS[9]


def _theme(*sectors: str) -> ThemeDefinition:
    activity = ActivityDefinition(
        name="Activity", in_scope_description="x", out_of_scope_description="y", core_sectors=list(sectors)
    )
    return ThemeDefinition(name="Theme", description="", activities=[activity])


@pytest.fixture
def store(tmp_path, monkeypatch) -> TaxonomyStore:
    store = TaxonomyStore(tmp_path)
    monkeypatch.setattr("arp.db.session.require_postgres", lambda s: None)
    monkeypatch.setattr("arp.db.session.require_cutover", lambda s: None)
    monkeypatch.setattr("arp.cli.theme_catalog._taxonomy_store", lambda: store)
    return store


def _gaps() -> list[str]:
    result = CliRunner().invoke(app, ["theme-catalog", "gaps"])
    assert result.exit_code == 0
    return result.output.splitlines()


def test_covered_sectors_are_left_out(store):
    store.create("T", _theme(S1, S2, "not a sector"), DerivationMethod.MANUAL)
    lines = _gaps()
    assert not any(line.startswith((S1, S2)) for line in lines)
    assert lines[-1] == f"covered 2 of {len(SECTORS)} sectors"


def test_empty_store_lists_every_sector_with_its_codes(store):
    lines = _gaps()
    assert len(lines) == len(SECTORS) + 1
    assert lines[0] == f"{SECTORS[0]}  NACE {', '.join(exiobase_sector_codes()[SECTORS[0]])}"
    assert lines[-1] == f"covered 0 of {len(SECTORS)} sectors"


def test_only_the_latest_version_counts(store):
    v1 = store.create("T", _theme(S1), DerivationMethod.MANUAL)
    store.new_version(v1.taxonomy_id, _theme(S2), DerivationMethod.MANUAL)
    lines = _gaps()
    assert any(line.startswith(S1) for line in lines)
    assert not any(line.startswith(S2) for line in lines)


def test_suffix_free_name_covers_a_suffixed_sector(store):
    suffixed = next(s for s in SECTORS if sector_name(s) != s)
    store.create("T", _theme(sector_name(suffixed)), DerivationMethod.MANUAL)
    lines = _gaps()
    assert not any(line.startswith(suffixed) for line in lines)
    assert lines[-1] == f"covered 1 of {len(SECTORS)} sectors"
