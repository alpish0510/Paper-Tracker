import pytest

from src.ror import ADS_NAMES, ADS_ROR_MAP, ROR_API, Resolver, parse_ads_names, parse_ads_ror_map
from fakes import FakeResponse, FakeSession

ROR_MAP_TSV = "https://ror.org/03vek6s52\tA00001\nhttps://ror.org/026efkc57\tA00007/A11755\n"
NAMES_TSV = "Parent\tChild\tAbbrev\tCanonical Name\n0\tA00001\tHarvard\tHarvard University\n" \
            "0\tA00050\tCfA\tCenter for Astrophysics\n"


def org(ror, name, lat=1.0, lon=2.0):
    loc = [{"geonames_details": {"country_name": "United States", "lat": lat, "lng": lon}}]
    return {"id": f"https://ror.org/{ror}", "locations": loc if lat is not None else [],
            "names": [{"types": ["acronym"], "value": "X"},
                      {"types": ["ror_display", "label"], "value": name}]}


ORGS = {"03vek6s52": org("03vek6s52", "Harvard University"),
        "026efkc57": org("026efkc57", "Child Lab"),
        "03c3r2d17": org("03c3r2d17", "Center for Astrophysics"),
        "000000000": org("000000000", "Nowhere", lat=None)}

AFFIL = {  # affiliation query -> (chosen, ror)
    "Center for Astrophysics": (True, "03c3r2d17"),
    "Dept of Physics, Some Univ": (False, "03vek6s52"),
    "Center for Astrophysics, Cambridge MA": (True, "03c3r2d17"),
}


def handler(url, params):
    if url == ADS_ROR_MAP:
        return FakeResponse(text=ROR_MAP_TSV)
    if url == ADS_NAMES:
        return FakeResponse(text=NAMES_TSV)
    if url == ROR_API:
        hit = AFFIL.get(params["affiliation"])
        items = [] if hit is None else [{"chosen": hit[0], "score": 0.9,
                                         "organization": ORGS[hit[1]]}]
        return FakeResponse(body={"number_of_results": len(items), "items": items})
    ror = url.rsplit("/", 1)[1]
    return FakeResponse(body=ORGS[ror]) if ror in ORGS else FakeResponse(status=404, body={})


@pytest.fixture
def session():
    return FakeSession(handler)


def ror_calls(session):
    return [c for c in session.calls if c[0].startswith(ROR_API)]


def test_parse_ads_files():
    m = parse_ads_ror_map(ROR_MAP_TSV)
    assert m == {"A00001": "03vek6s52", "A00007/A11755": "026efkc57", "A11755": "026efkc57"}
    assert parse_ads_names(NAMES_TSV) == {"A00001": "Harvard University",
                                          "A00050": "Center for Astrophysics"}


def test_step1_ads_id_maps_to_ror(cache, session):
    inst = Resolver(cache, session).resolve("garbage string", "A00001")
    assert (inst.ror_id, inst.name, inst.country, inst.lat, inst.lon) == \
           ("03vek6s52", "Harvard University", "United States", 1.0, 2.0)
    assert ror_calls(session) == [(f"{ROR_API}/03vek6s52", {})]


def test_step1_child_of_combined_ads_id(cache, session):
    assert Resolver(cache, session).resolve(None, "A11755").ror_id == "026efkc57"


def test_step1_ads_id_without_ror_matches_canonical_name(cache, session):
    inst = Resolver(cache, session).resolve("unmatched", "A00050")
    assert inst.ror_id == "03c3r2d17"
    assert (ROR_API, {"affiliation": "Center for Astrophysics"}) in session.calls


def test_step2_raw_string_accepted_only_when_chosen(cache, session):
    r = Resolver(cache, session)
    assert r.resolve("Center for Astrophysics, Cambridge MA", None).ror_id == "03c3r2d17"
    assert r.resolve("Dept of Physics, Some Univ", None) is None  # chosen=false


def test_step2_used_when_ads_id_unknown(cache, session):
    inst = Resolver(cache, session).resolve("Center for Astrophysics, Cambridge MA", "A55555")
    assert inst.ror_id == "03c3r2d17"


def test_step3_unresolved(cache, session):
    assert Resolver(cache, session).resolve("Unknown Institute", None) is None
    assert Resolver(cache, session).resolve(None, None) is None


def test_no_coordinates_are_not_invented(cache, session):
    inst = Resolver(cache, session).organization("000000000")
    assert inst.lat is None and inst.lon is None


def test_cache_prevents_repeat_lookups(cache, session):
    Resolver(cache, session).resolve("Center for Astrophysics, Cambridge MA", "A00001")
    Resolver(cache, session).resolve("Dept of Physics, Some Univ", None)
    first = len(session.calls)
    r = Resolver(cache, session)  # fresh resolver, same cache: like a rerun
    r.resolve("Center for Astrophysics, Cambridge MA", "A00001")
    r.resolve("Dept of Physics, Some Univ", None)   # cached miss
    r.resolve("Center for Astrophysics, Cambridge MA", None)  # org cached from affiliation item
    assert len(session.calls) == first + 1  # only the new affiliation string


def test_retries_on_429(cache):
    answers = [FakeResponse(status=429, body={}, headers={"Retry-After": "2"}),
               FakeResponse(body=ORGS["03vek6s52"])]
    sleeps = []
    s = FakeSession(lambda url, params: answers.pop(0))
    assert Resolver(cache, s, sleep=sleeps.append).organization("03vek6s52").name == "Harvard University"
    assert sleeps == [2]
