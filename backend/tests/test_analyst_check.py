import pytest

from arp.analyst.check import check, numbers_in, unbacked
from arp.analyst.models import Claim, Evidence


def _claim(claim_id: str, numbers: list[float], *quotes: str, text: str | None = None) -> Claim:
    """A claim whose text is the first quote unless given: the claim says what its evidence says."""
    return Claim(
        claim_id=claim_id,
        text=text or (quotes[0] if quotes else f"claim {claim_id}"),
        numbers=numbers,
        evidence=[Evidence(doc_id="d1", page=3, quote=q) for q in quotes],
    )


def test_ac14_supported_unsupported_no_evidence_in_order():
    claims = [
        _claim("a", [2.4], "Installed capacity reached 2.4 GWh in 2024."),
        _claim("b", [3.1], "Installed capacity reached 2.4 GWh in 2024.", text="Installed capacity reached 3.1 GWh in 2024."),
        _claim("c", [5.0]),
    ]
    verdicts = check(claims)
    assert [v.claim_id for v in verdicts] == ["a", "b", "c"]
    assert [v.verdict for v in verdicts] == ["supported", "unsupported", "no_evidence"]
    assert "3.1" in verdicts[1].reason


@pytest.mark.parametrize(
    ("number", "quote"),
    [
        (1234.5, "Umsatz 1.234,5 Mio. EUR"),
        (1234.5, "Revenue 1,234.5 million"),
        (12.5, "margin of 12.5%"),
        (12.5, "Marge von 12,5 %"),
        (1234.0, "Umsatz 1.234 Mio. EUR"),  # "1.234" may be a thousands group
        (1.234, "ratio 1.234 GWh"),
        (14210.0, "units 14\u00a0210"),
        (14210.0, "units 14 210"),
        (1234567.0, "units 1 234 567"),
        (-3.5, "change (3.5) %"),
        (-3.5, "change -3.5 %"),
    ],
)
def test_number_formats_match(number, quote):
    assert check([_claim("x", [number], quote)])[0].verdict == "supported"


@pytest.mark.parametrize("number", [2025.0, 2030.0])
def test_hyphen_in_a_range_is_not_a_minus(number):
    quote = "plan 2025-2030"
    assert check([_claim("x", [number], quote)])[0].verdict == "supported"
    assert check([_claim("x", [-number], quote, text=quote)])[0].verdict == "unsupported"
    assert numbers_in("Scope 1-3 emissions") == [1.0, 3.0]


def test_sign_matters():
    assert check([_claim("x", [3.5], "change -3.5 %", text="change 3.5 %")])[0].verdict == "unsupported"


def test_every_number_must_appear_possibly_in_different_quotes():
    one_quote = check([_claim("x", [10.0, 20.0], "profit 10 and loss 5")])[0]
    two_quotes = check([_claim("x", [10.0, 20.0], "profit 10", "loss 20")])[0]
    assert one_quote.verdict == "unsupported"
    assert "20" in one_quote.reason
    assert two_quotes.verdict == "supported"


def test_blank_quote_is_no_evidence():
    assert check([_claim("x", [1.0], "   ")])[0].verdict == "no_evidence"


def test_claim_without_numbers_is_supported_by_a_quote():
    verdict = check([_claim("x", [], "A battery plant opened in Ohio.")])[0]
    assert verdict.verdict == "supported"
    assert "no numbers" in verdict.reason


def test_numbers_in_reads_both_decimal_marks_for_ambiguous_groups():
    assert {1.234, 1234.0} <= set(numbers_in("1.234"))
    assert numbers_in("no digits here") == []
    assert numbers_in("12.5 and 12.5") == [12.5]  # each value once


def test_a_number_in_another_context_does_not_support_the_claim():
    note = check([_claim("x", [3.0], "see Note 3 on page 12", text="Storage capacity of 3 GWh")])[0]
    assert note.verdict == "unsupported"
    assert "same unit: 3" in note.reason
    assert check([_claim("x", [3.0], "Storage capacity of 3 GWh")])[0].verdict == "supported"


def test_the_unit_must_match():
    share = check([_claim("x", [34.0], "a 34 % share", text="capacity of 34 GWh")])[0]
    same = check([_claim("x", [34.0], "a 34 % share", text="a 34 percent share")])[0]
    assert share.verdict == "unsupported"
    assert same.verdict == "supported"


@pytest.mark.parametrize(
    ("claim_text", "quote"),
    [
        ("34 %", "up 34%"),
        ("34 Prozent", "34 %"),
        ("5 GWh", "5 gwh installed"),
        ("EUR 5 million", "5 million EUR"),
        ("5 Mio. EUR", "revenue of \u20ac 5 million"),
        ("12 employees", "12 employees in Ohio"),
    ],
)
def test_units_written_differently_still_match(claim_text, quote):
    number = float(claim_text.split()[1] if claim_text.startswith("EUR") else claim_text.split()[0])
    assert check([_claim("x", [number], quote, text=claim_text)])[0].verdict == "supported"


def test_a_scale_changes_the_unit():
    assert check([_claim("x", [5.0], "5 billion EUR", text="5 million EUR")])[0].verdict == "unsupported"


def test_a_small_number_without_a_unit_is_never_supported():
    verdict = check([_claim("x", [3.0], "Note 3", text="Note 3")])[0]
    assert verdict.verdict == "unsupported"
    assert "no unit" in verdict.reason


def test_a_year_or_number_from_10_up_needs_no_unit_but_must_be_in_the_quote():
    assert check([_claim("x", [2030.0], "Net zero by 2030.", text="Net zero by 2030")])[0].verdict == "supported"
    assert check([_claim("x", [12.0], "12 sites", text="see section 12")])[0].verdict == "supported"
    assert check([_claim("x", [2031.0], "Net zero by 2030.", text="Net zero by 2031")])[0].verdict == "unsupported"


def test_a_year_has_no_unit_on_either_side():
    claim = _claim("x", [2024.0, 3.0], "During 2024, the company deployed 3.0 GWh", text="In 2024 Fluence deployed 3.0 GWh")
    assert check([claim])[0].verdict == "supported"


def test_unbacked_lists_the_numbers_of_a_claim_no_quote_holds():
    assert unbacked(_claim("a", [2.4, 7.0], "Installed capacity reached 2.4 GWh in 2024.", text="2.4 GWh and 7 GWh")) == [7.0]
    assert unbacked(_claim("b", [2.4], "Installed capacity reached 2.4 GWh in 2024.")) == []
    assert unbacked(_claim("c", [5.0])) == [5.0]  # no quote at all: every number is unbacked
    assert unbacked(_claim("d", [])) == []
