import pytest

from fetch import Topic, first_author_units, years_to_fetch


def doc(aff, aff_id):
    return {"aff": [aff, "Other U"], "aff_id": [aff_id, "A99999"]}


def test_single_affiliation():
    assert first_author_units(doc("MIT, Cambridge", "A00001"), "first") == [("MIT, Cambridge", "A00001", 1.0)]


def test_only_first_author_is_used():
    units = first_author_units(doc("-", "-"), "split")
    assert units == [(None, None, 1.0)]


def test_semicolon_split_aligned_with_ids():
    d = doc("MIT; Harvard", "A00001; A00002")
    assert first_author_units(d, "first") == [("MIT", "A00001", 1.0)]
    assert first_author_units(d, "split") == [("MIT", "A00001", 0.5), ("Harvard", "A00002", 0.5)]


def test_one_string_several_ids():
    d = doc("MIT and Harvard", "A00001; A00002")
    assert first_author_units(d, "split") == [("MIT and Harvard", "A00001", 0.5),
                                              ("MIT and Harvard", "A00002", 0.5)]


def test_unaligned_ids_are_dropped():
    d = doc("MIT; Harvard; Yale", "A00001; A00002")
    assert first_author_units(d, "split") == [("MIT", None, pytest.approx(1 / 3)),
                                              ("Harvard", None, pytest.approx(1 / 3)),
                                              ("Yale", None, pytest.approx(1 / 3))]


def test_ads_dash_placeholders():
    d = doc("MIT; Harvard", "-; A00002")
    assert first_author_units(d, "split") == [("MIT", None, 0.5), ("Harvard", "A00002", 0.5)]


def test_missing_fields():
    assert first_author_units({}, "first") == [(None, None, 1.0)]


def test_query_for_year():
    t = Topic("x", 'abs:"a"', 2000, 2001, refereed=True)
    assert t.query_for_year(2000) == '(abs:"a") year:2000 property:refereed'
    assert Topic("x", "q", 2000, 2001).query_for_year(2001) == "(q) year:2001"


def test_years_to_fetch_incremental():
    assert years_to_fetch(set(), 2000, 2003, 2026) == [2000, 2001, 2002, 2003]
    # 2000-2001 complete; 2002 is the latest stored year so it is refetched
    assert years_to_fetch({2000, 2001, 2002}, 2000, 2004, 2026) == [2002, 2003, 2004]
    # last year and this year are always refetched
    assert years_to_fetch({2024, 2025, 2026}, 2024, 2026, 2026) == [2025, 2026]
