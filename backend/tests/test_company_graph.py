from datetime import date

import pytest

from arp.company_graph import edges_at, import_edges, parse_edge_csv
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.session import transaction
from arp.research.exposure_layers import Edge

HEADER = "supplier_key,supplier_name,customer_key,customer_name,revenue_share,source_doc,source_passage,effective_date,published_at"
S1_A = "s1,S1,a,A,0.40,10-K 2023,A is our largest customer.,2023-12-31,2024-03-01"
S2_S1 = "s2,S2,s1,S1,0.50,10-K 2023,S1 buys most of our output.,2023-12-31,2024-03-01"


def _csv(tmp_path, *rows, header=HEADER, prefix=""):
    path = tmp_path / "edges.csv"
    path.write_text(prefix + "\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


def _err(tmp_path, *rows, **kw):
    with pytest.raises(ValueError) as exc:
        parse_edge_csv(_csv(tmp_path, *rows, **kw))
    return str(exc.value)


def test_parse_fixture_f(tmp_path):
    rows = parse_edge_csv(_csv(tmp_path, S1_A, S2_S1))
    assert [(r.supplier_key, r.customer_key, r.revenue_share) for r in rows] == [("s1", "a", 0.4), ("s2", "s1", 0.5)]
    assert rows[0].effective_date == date(2023, 12, 31) and rows[0].published_at == date(2024, 3, 1)
    assert rows[0].supplier_name == "S1" and rows[0].source_passage == "A is our largest customer."
    assert rows[0].source_doc == "10-K 2023" and rows[1].customer_name == "S1"


def test_share_of_exactly_one_is_allowed(tmp_path):
    assert parse_edge_csv(_csv(tmp_path, S1_A.replace("0.40", "1")))[0].revenue_share == 1.0


def test_quoted_passage_keeps_its_line_break(tmp_path):
    path = tmp_path / "edges.csv"
    path.write_bytes((HEADER + '\r\ns1,S1,a,A,0.4,doc,"Line one.\r\nLine two.",2023-12-31,2024-03-01\r\n').encode())
    assert parse_edge_csv(path)[0].source_passage == "Line one.\r\nLine two."


def test_parse_utf8_bom(tmp_path):
    assert len(parse_edge_csv(_csv(tmp_path, S1_A, prefix="﻿"))) == 1


def test_missing_column(tmp_path):
    assert _err(tmp_path, header=HEADER.replace(",published_at", "")) == "missing column: published_at"


def test_empty_source_passage(tmp_path):
    assert "row 1: source_passage is required" in _err(tmp_path, S1_A.replace("A is our largest customer.", ""))


def test_error_names_the_bad_row(tmp_path):
    assert "row 2: source_passage is required" in _err(tmp_path, S1_A, S2_S1.replace("S1 buys most of our output.", " "))


@pytest.mark.parametrize("share", ["1.5", "0", "-0.1"])
def test_revenue_share_range(tmp_path, share):
    msg = _err(tmp_path, S1_A.replace("0.40", share))
    assert "row 1: revenue_share must be greater than 0 and at most 1" in msg


def test_revenue_share_not_a_number(tmp_path):
    assert "row 1: revenue_share must be a number" in _err(tmp_path, S1_A.replace("0.40", "forty"))


def test_supplier_is_customer(tmp_path):
    assert "row 1: a company cannot supply itself" in _err(tmp_path, S1_A.replace("s1,S1,a,A", "a,A,a,A"))


def test_bad_date(tmp_path):
    assert "row 1: published_at must be a date in YYYY-MM-DD form" in _err(tmp_path, S1_A.replace("2024-03-01", "2024/03/01"))


def test_empty_key(tmp_path):
    assert "row 1: customer_key is required" in _err(tmp_path, S1_A.replace("s1,S1,a,A", "s1,S1,,A"))


def test_conflict_inside_one_file(tmp_path):
    msg = _err(tmp_path, S1_A, S1_A.replace("0.40", "0.45"))
    assert "row 2: an edge with this supplier, customer, effective_date and published_at is already stored with different values" in msg


def test_identical_rows_in_one_file_are_fine(tmp_path):
    assert len(parse_edge_csv(_csv(tmp_path, S1_A, S1_A))) == 2


@pytest.fixture
def ids(pg):
    """Registry companies S1, S2 and A, found by their universe keys s1, s2 and a (the CSV's keys)."""
    out = {}
    with transaction(pg) as session:
        for key, name in (("s1", "S1"), ("s2", "S2"), ("a", "A")):
            out[key] = str(resolve(session, [(m.IdScheme.UNIVERSE, key)], name=name, allow_create=True).company_id)
    return out


def _import(pg, tmp_path, *rows):
    with transaction(pg) as session:
        return import_edges(session, parse_edge_csv(_csv(tmp_path, *rows)))


def _relations(pg):
    with transaction(pg) as session:
        return [(r.subject_id, r.object_id, r.kind, r.share_pct, r.source, r.quote, r.grounded)
                for r in session.query(m.CompanyRelation).order_by(m.CompanyRelation.id)]


def test_import_counts_new(pg, ids, tmp_path):
    assert _import(pg, tmp_path, S1_A, S2_S1) == 2
    assert _import(pg, tmp_path, S1_A, S2_S1) == 0
    assert {(str(s), str(o), float(share)) for s, o, _k, share, *_ in _relations(pg)} == {
        (ids["s1"], ids["a"], 40.0), (ids["s2"], ids["s1"], 50.0)}
    assert {(k, src, quote, grounded) for _s, _o, k, _sh, src, quote, grounded in _relations(pg)} == {
        ("supplier_of", "csv", "A is our largest customer.", False), ("supplier_of", "csv", "S1 buys most of our output.", False)}


def test_identical_rows_in_one_file_are_one_new_edge(pg, ids, tmp_path):
    assert _import(pg, tmp_path, S1_A, S1_A) == 1


def test_keys_resolve_by_ref_lei_or_universe(pg, ids, tmp_path):
    with transaction(pg) as session:
        resolve(session, [(m.IdScheme.LEI, "5493001KJTIIGC8Y1R12")], name="L", allow_create=True)
    assert _import(pg, tmp_path, "5493001KJTIIGC8Y1R12,L,UNIVERSE:A,A,0.1,d,passage,2024-01-01,2024-02-01",
                   f"{ids['s1']},S1,a,A,0.2,d,passage,2024-01-01,2024-02-01") == 2


def test_unknown_company_refused_and_nothing_written(pg, ids, tmp_path):
    with pytest.raises(ValueError, match="^row 2: unknown company nobody$"):
        _import(pg, tmp_path, S1_A, S2_S1.replace("s2,S2", "nobody,N"))
    assert _relations(pg) == []


def test_two_keys_of_one_company_cannot_supply_itself(pg, ids, tmp_path):
    with pytest.raises(ValueError, match="^row 1: a company cannot supply itself$"):
        _import(pg, tmp_path, "s1,S1,UNIVERSE:S1,S1,0.4,d,passage,2024-01-01,2024-02-01")


def test_stored_conflict_refused_and_nothing_written(pg, ids, tmp_path):
    _import(pg, tmp_path, S1_A)
    with pytest.raises(ValueError, match="row 2: an edge with this supplier, customer, effective_date and published_at is already stored with different values"):
        _import(pg, tmp_path, S2_S1, S1_A.replace("0.40", "0.45"))
    assert len(_relations(pg)) == 1


def test_conflict_between_two_keys_of_the_same_company(pg, ids, tmp_path):
    with pytest.raises(ValueError, match="^row 2: an edge with this supplier"):
        _import(pg, tmp_path, S1_A, S1_A.replace("s1,S1,a,A,0.40", f"{ids['s1']},S1,a,A,0.45"))


def _edges(pg, as_of):
    with transaction(pg) as session:
        edges, _ = edges_at(session, as_of)
    return sorted(edges, key=lambda e: (e.supplier_key, e.customer_key))


def _edge(ids, supplier, customer, share):
    return Edge(ids[supplier], ids[customer], share)


def test_edges_at_versions(pg, ids, tmp_path):
    older = "s1,S1,a,A,0.90,10-K 2022,A is our largest customer.,2022-12-31,2023-03-01"
    _import(pg, tmp_path, S1_A, S2_S1, older)
    assert _edges(pg, date(2024, 6, 30)) == sorted([_edge(ids, "s1", "a", 0.4), _edge(ids, "s2", "s1", 0.5)], key=lambda e: (e.supplier_key, e.customer_key))
    assert _edges(pg, date(2023, 6, 30)) == [_edge(ids, "s1", "a", 0.9)]
    assert _edges(pg, date(2024, 3, 1)) == sorted([_edge(ids, "s1", "a", 0.4), _edge(ids, "s2", "s1", 0.5)], key=lambda e: (e.supplier_key, e.customer_key))
    assert _edges(pg, date(2024, 2, 1)) == [_edge(ids, "s1", "a", 0.9)]


def test_correction_and_later_effective_date(pg, ids, tmp_path):
    correction = S1_A.replace("0.40", "0.30").replace("2024-03-01", "2024-05-01")
    late_publication = "s1,S1,a,A,0.90,10-Q,A is our largest customer.,2023-06-30,2024-05-01"
    _import(pg, tmp_path, S1_A, late_publication)
    assert _edges(pg, date(2024, 6, 30)) == [_edge(ids, "s1", "a", 0.4)]
    assert _import(pg, tmp_path, correction) == 1
    assert _edges(pg, date(2024, 6, 30)) == [_edge(ids, "s1", "a", 0.3)]


def test_future_effective_date_ignored(pg, ids, tmp_path):
    _import(pg, tmp_path, S1_A.replace("2023-12-31", "2024-08-31"))
    assert _edges(pg, date(2024, 6, 30)) == []


def test_edges_at_names_the_companies(pg, ids, tmp_path):
    _import(pg, tmp_path, S1_A)
    with transaction(pg) as session:
        _, names = edges_at(session, date(2024, 6, 30))
    assert names == {ids["s1"]: "S1", ids["a"]: "A"}


def test_share_survives_the_percent_round_trip(pg, ids, tmp_path):
    _import(pg, tmp_path, S1_A.replace("0.40", "0.07"))
    assert _edges(pg, date(2024, 6, 30))[0].revenue_share == 0.07
