import pytest

from export import aggregate, coverage
from src import db
from src.ror import Institution


def row(bib, ror, topic="t", year=2020, weight=1.0, lat=1.0):
    return {"bibcode": bib, "topic": topic, "year": year, "weight": weight, "ror_id": ror,
            "name": ror and f"Inst {ror}", "country": ror and "C",
            "lat": lat if ror else None, "lon": 2.0 if ror else None}


ROWS = [
    row("b1", "r1"), row("b2", "r1"), row("b3", "r2"),
    row("b4", "r1", weight=0.5), row("b4", "r2", weight=0.5),   # split paper
    row("b5", None),                                            # unresolved
    row("b6", "r1", year=2021),
    row("b7", "r1", topic="u"),
    row("b8", "r3", lat=None),                                  # no coordinates in ROR
]


def test_aggregate_per_institution_topic_year():
    out = aggregate(ROWS)
    keys = [(g["ror_id"], g["topic"], g["year"]) for g in out]
    assert keys == [("r1", "t", 2020), ("r1", "t", 2021), ("r1", "u", 2020), ("r2", "t", 2020)]
    r1 = out[0]
    assert r1["n"] == 2.5 and r1["bibcodes"] == ["b1", "b2", "b4"]
    assert set(r1) == {"ror_id", "name", "country", "lat", "lon", "topic", "year", "n", "bibcodes"}
    assert out[3]["n"] == 1.5


def test_coverage_per_topic_and_year():
    cov = coverage(ROWS)
    assert cov["t"]["all"] == (6.0, 7)       # b1,b2,b3,b4,b6,b8 resolved; b5 not
    assert cov["t"][2020] == (5.0, 6)
    assert cov["t"][2021] == (1.0, 1)
    assert cov["u"]["all"] == (1.0, 1)
    half = coverage([row("x", "r1", weight=0.5), row("x", None, weight=0.5)])
    assert half["t"]["all"] == (0.5, 1)


def test_db_roundtrip_and_replace_year(tmp_path):
    conn = db.connect(str(tmp_path / "c.db"))
    db.upsert_institution(conn, Institution("r1", "Inst r1", "C", 1.0, 2.0))
    base = {"topic": "t", "part": 0, "year": 2020, "title": "T", "first_author": "A",
            "aff_raw": "x", "weight": 1.0}
    db.replace_year(conn, "t", 2020, [dict(base, bibcode="b1", ror_id="r1"),
                                      dict(base, bibcode="b2", ror_id=None)])
    db.replace_year(conn, "t", 2020, [dict(base, bibcode="b1", ror_id="r1")])  # rerun replaces
    rows = db.paper_rows(conn)
    assert [(r["bibcode"], r["name"]) for r in rows] == [("b1", "Inst r1")]
    assert db.stored_years(conn, "t") == {2020}
    cache = db.Cache(conn)
    cache.put("k", {"a": 1})
    assert cache.get("k") == {"a": 1} and cache.get("missing") is None
    assert aggregate(rows)[0]["n"] == pytest.approx(1.0)
