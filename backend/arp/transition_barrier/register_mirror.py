"""The rule book's measured facts as one read-only schema in the register (spec schema-workbench, decisions 5 and 6).

`rule_book.json` stays the source: this builds the mirror the register shows and releases, nothing reads it back."""

from __future__ import annotations

import re

from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from arp.transition_barrier.extraction import field_for
from arp.transition_data.data_files import check_rule_book, data_dir
from arp.transition_data.rule_book import FactDef, RuleBook, load_rule_book

RULEBOOK_SCHEMA_ID = "sch_transition_rulebook"
_LIFECYCLE = {"status", "version", "effective_from"}
_YEAR_SENTENCE = re.compile(r"\s?The current year is \d+\.\s?")


def _content(field: FieldDefinition) -> dict:
    return field.model_dump(mode="json", exclude=_LIFECYCLE)


def _mirror_field(code: str, fact: FactDef, conversions: list[dict]) -> FieldDefinition:
    built = field_for(fact, code, conversions)
    return built.model_copy(update={
        "field_id": f"tb_{code.lower().replace('-', '_')}_{fact.id}",
        "name": fact.label,
        "unit": fact.unit,
        "extraction_instructions": _YEAR_SENTENCE.sub(" ", built.extraction_instructions).strip(),
    })


def build_rulebook_schema(rule_book: RuleBook, released: DataPointSchema | None) -> DataPointSchema:
    """One field per measured fact occurrence, in criterion then fact order. A field keeps the version of the
    released mirror while its content is unchanged; changed content gets max(rule book version, last version + 1)."""
    last = {f.field_id: f for f in released.fields} if released else {}
    fields = []
    for code, criterion in rule_book.criteria.items():
        for fact in criterion.facts:
            if fact.type is None:  # computed facts have no value to extract
                continue
            field = _mirror_field(code, fact, rule_book.conversions)
            prev = last.get(field.field_id)
            if prev is None:
                field = field.model_copy(update={"version": rule_book.version})
            elif _content(prev) == _content(field):
                field = prev
            else:
                field = field.model_copy(update={"version": max(rule_book.version, prev.version + 1)})
            fields.append(field)
    return DataPointSchema(
        schema_id=RULEBOOK_SCHEMA_ID, name="Transition rule book",
        description=f"Read-only mirror of rule_book.json v{rule_book.version}", fields=fields,
    )


def mirror_from_data_dir(released: DataPointSchema | None) -> DataPointSchema:
    """The mirror of the rule book in the configured data directory; a missing or invalid book raises `RuleBookError`."""
    directory = data_dir()
    check_rule_book(directory)
    return build_rulebook_schema(load_rule_book(directory)[0], released)
