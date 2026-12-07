import pytest

from src.scix import ROWS, RateLimitError, ScixClient, ScixError
from fakes import FakeResponse, FakeSession


def page(start, total, remaining="4000", reset="1000"):
    n = max(0, min(ROWS, total - start))
    docs = [{"bibcode": f"b{start + i}"} for i in range(n)]
    return FakeResponse(body={"response": {"numFound": total, "docs": docs}},
                        headers={"X-RateLimit-Remaining": remaining, "X-RateLimit-Reset": reset})


def test_paginates_with_rows_and_start():
    s = FakeSession(lambda url, p: page(p["start"], 4500))
    docs = list(ScixClient("tok", session=s).search("q"))
    assert len(docs) == 4500 and docs[-1]["bibcode"] == "b4499"
    assert [c[1]["start"] for c in s.calls] == [0, 2000, 4000]
    assert all(c[1]["rows"] == 2000 and c[1]["fl"] == "bibcode,title,year,author,aff,aff_id,inst,doi"
               for c in s.calls)


def test_backs_off_when_remaining_is_low():
    sleeps = []
    s = FakeSession(lambda url, p: page(p["start"], 10, remaining="5", reset="1060"))
    c = ScixClient("tok", session=s, sleep=sleeps.append, clock=lambda: 1000)
    assert len(list(c.search("q"))) == 10
    assert sleeps == [60]


def test_stops_when_reset_is_far_away():
    s = FakeSession(lambda url, p: page(p["start"], 10, remaining="0", reset="999999"))
    c = ScixClient("tok", session=s, sleep=lambda t: None, clock=lambda: 1000)
    with pytest.raises(RateLimitError):
        list(c.search("q"))


def test_retries_after_429():
    answers = [FakeResponse(status=429, body={}, headers={"X-RateLimit-Reset": "1030"}),
               page(0, 3)]
    sleeps = []
    s = FakeSession(lambda url, p: answers.pop(0))
    c = ScixClient("tok", session=s, sleep=sleeps.append, clock=lambda: 1000)
    assert len(list(c.search("q"))) == 3 and sleeps == [30]


def test_missing_token():
    with pytest.raises(ScixError):
        ScixClient("")
