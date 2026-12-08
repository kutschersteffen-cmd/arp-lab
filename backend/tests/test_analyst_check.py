import pytest

from arp.analyst.check import check, numbers_in
from arp.analyst.models import Claim, Evidence


def _claim(claim_id: str, numbers: list[float], *quotes: str) -> Claim:
    return Claim(
        claim_id=claim_id,
        text=f"claim {claim_id}",
        numbers=numbers,
        evidence=[Evidence(doc_id="d1", page=3, quote=q) for q in quotes],
    )


def test_ac14_supported_unsupported_no_evidence_in_order():
    claims = [
        _claim("a", [2.4], "Installed capacity reached 2.4 GWh in 2024."),
        _claim("b", [3.1], "Installed capacity reached 2.4 GWh in 2024."),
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
        (1.234, "ratio 1.234"),
        (14210.0, "units 14\u00a0210"),
        (14210.0, "units 14 210"),
        (1234567.0, "units 1 234 567"),
        (-3.5, "change (3.5)"),
        (-3.5, "change -3.5"),
    ],
)
def test_number_formats_match(number, quote):
    assert check([_claim("x", [number], quote)])[0].verdict == "supported"


@pytest.mark.parametrize(
    ("number", "quote"), [(2025.0, "plan 2025-2030"), (2030.0, "plan 2025-2030"), (3.0, "Scope 1-3 emissions")]
)
def test_hyphen_in_a_range_is_not_a_minus(number, quote):
    assert check([_claim("x", [number], quote)])[0].verdict == "supported"
    assert check([_claim("x", [-number], quote)])[0].verdict == "unsupported"


def test_sign_matters():
    assert check([_claim("x", [3.5], "change -3.5")])[0].verdict == "unsupported"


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
