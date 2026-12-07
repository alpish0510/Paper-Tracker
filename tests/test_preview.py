import random

from fakes import FakeResponse, FakeSession
from preview import check_known, sample_docs, year_counts
from src.scix import ScixClient

DOCS = [{"bibcode": f"2020X..{i:04d}", "title": [f"Paper {i}"], "year": "2020"} for i in range(100)]


def handler(url, p):
    q = p["q"]
    if "bibcode:(" in q:
        wanted = {b.strip('"') for b in q.split("bibcode:(")[1].rstrip(")").split(" OR ")}
        real = {d["bibcode"] for d in DOCS} | {"2001Other.....1Z"}
        in_query = q.startswith("(")
        hits = [b for b in wanted if b in real and (not in_query or b.startswith("2020X"))]
        return FakeResponse(body={"response": {"numFound": len(hits), "docs": [{"bibcode": b} for b in hits]}})
    s, r = p["start"], p["rows"]
    return FakeResponse(body={"response": {"numFound": len(DOCS), "docs": DOCS[s:s + r]},
                              "facet_counts": {"facet_fields": {"year": ["2020", 60, "2019", 40]}}})


def client():
    return ScixClient("tok", session=FakeSession(handler))


def test_year_counts():
    body = client().query("q", rows=0, facet="true")
    assert year_counts(body) == {2020: 60, 2019: 40}
    assert year_counts({}) == {}


def test_sample_is_random_and_bounded():
    c = client()
    docs = sample_docs(c, "q", 100, 20, random.Random(1))
    assert len(docs) == 20 and len({d["bibcode"] for d in docs}) == 20
    starts = [call[1]["start"] for call in c.session.calls]
    assert len(starts) == 5 and all(0 <= s <= 96 for s in starts)
    assert sample_docs(c, "q", 0, 20, random.Random(1)) == []
    assert len(sample_docs(c, "q", 3, 20, random.Random(1))) <= 4


def test_known_papers_found_missed_or_typo():
    found, exists = check_known(client(), "q", ["2020X..0001", "2001Other.....1Z", "typo"])
    assert found == {"2020X..0001"}
    assert exists == {"2020X..0001", "2001Other.....1Z"}
    assert check_known(client(), "q", []) == (set(), set())
