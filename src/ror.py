"""Resolve an affiliation to a ROR organization. Every remote lookup is cached.

Order (never guesses coordinates):
  1. ADS affiliation ID -> ROR ID via the ADS mapping file (ROR_ADS.tsv).
     If the ADS ID has no ROR ID, match its ADS canonical name with the ROR
     affiliation endpoint.
  2. Match the raw affiliation string with the ROR affiliation endpoint.
  3. Otherwise unresolved (None).
A match from the affiliation endpoint is accepted only when chosen == true.

The cache is any object with get(key) -> value or None and put(key, value);
values are JSON-serialisable. db.Cache provides the SQLite implementation.
"""

import time
from dataclasses import dataclass

import requests

ROR_API = "https://api.ror.org/v2/organizations"
ADS_FILES = "https://raw.githubusercontent.com/adsabs/CanonicalAffiliations/master/"
ADS_ROR_MAP = ADS_FILES + "ROR_ADS.tsv"          # columns: ROR URL, ADS id
ADS_NAMES = ADS_FILES + "parent_child.tsv"       # columns: Parent, Child, Abbrev, Canonical Name

_MISS = {"none": True}  # cached marker for "looked up, nothing found"


@dataclass(frozen=True)
class Institution:
    ror_id: str
    name: str
    country: str | None
    lat: float | None
    lon: float | None


def short_ror_id(ror):
    """'https://ror.org/03vek6s52' -> '03vek6s52'."""
    return ror.rstrip("/").rsplit("/", 1)[-1]


def institution_from_org(org):
    name = next((n["value"] for n in org.get("names", []) if "ror_display" in n.get("types", [])),
                None)
    if name is None and org.get("names"):
        name = org["names"][0]["value"]
    geo = (org.get("locations") or [{}])[0].get("geonames_details") or {}
    return Institution(
        ror_id=short_ror_id(org["id"]),
        name=name or short_ror_id(org["id"]),
        country=geo.get("country_name"),
        lat=geo.get("lat"),
        lon=geo.get("lng"),
    )


def parse_ads_ror_map(text):
    """ROR_ADS.tsv -> {ads_id: ror_id}. 'A00007/A11755' rows map the child too."""
    out, children = {}, {}
    for line in text.splitlines():
        parts = line.strip().split("\t")
        if len(parts) != 2 or not parts[0].startswith("https://ror.org/"):
            continue
        ror, ads = short_ror_id(parts[0]), parts[1].strip()
        out[ads] = ror
        if "/" in ads:
            children.setdefault(ads.rsplit("/", 1)[1], ror)
    for child, ror in children.items():
        out.setdefault(child, ror)
    return out


def parse_ads_names(text):
    """parent_child.tsv -> {ads_id: canonical name}."""
    out = {}
    for line in text.splitlines()[1:]:
        parts = line.rstrip("\n").split("\t")
        if len(parts) >= 4 and parts[1].strip() and parts[3].strip():
            out.setdefault(parts[1].strip(), parts[3].strip())
    return out


class Resolver:
    def __init__(self, cache, session=None, client_id=None, sleep=time.sleep, max_retries=5):
        self.cache = cache
        self.session = session or requests.Session()
        self.headers = {"Client-Id": client_id} if client_id else {}
        self.sleep = sleep
        self.max_retries = max_retries
        self._ads_map = None
        self._ads_names = None

    # -- public ------------------------------------------------------------

    def resolve(self, aff_raw, ads_id):
        """Return an Institution, or None if unresolved."""
        if ads_id:
            ror = self.ads_map().get(ads_id)
            if ror:
                inst = self.organization(ror)
                if inst:
                    return inst
            name = self.ads_names().get(ads_id)
            if name:
                inst = self.match_affiliation(name)
                if inst:
                    return inst
        if aff_raw:
            return self.match_affiliation(aff_raw)
        return None

    def organization(self, ror_id):
        key = f"org:{ror_id}"
        org = self.cache.get(key)
        if org is None:
            r = self._get(f"{ROR_API}/{ror_id}", None)
            org = r.json() if r.status_code == 200 else _MISS
            self.cache.put(key, org)
        return None if org == _MISS else institution_from_org(org)

    def match_affiliation(self, text):
        key = f"aff:{text}"
        hit = self.cache.get(key)
        if hit is None:
            r = self._get(ROR_API, {"affiliation": text})
            r.raise_for_status()
            chosen = next((it for it in r.json().get("items", []) if it.get("chosen") is True), None)
            if chosen:
                org = chosen["organization"]
                hit = {"ror_id": short_ror_id(org["id"])}
                self.cache.put(f"org:{hit['ror_id']}", org)
            else:
                hit = _MISS
            self.cache.put(key, hit)
        return None if hit == _MISS else self.organization(hit["ror_id"])

    def ads_map(self):
        if self._ads_map is None:
            self._ads_map = self._cached_file("ads:ror_map", ADS_ROR_MAP, parse_ads_ror_map)
        return self._ads_map

    def ads_names(self):
        if self._ads_names is None:
            self._ads_names = self._cached_file("ads:names", ADS_NAMES, parse_ads_names)
        return self._ads_names

    # -- internals ---------------------------------------------------------

    def _cached_file(self, key, url, parse):
        data = self.cache.get(key)
        if data is None:
            r = self.session.get(url, timeout=60)
            r.raise_for_status()
            data = parse(r.text)
            self.cache.put(key, data)
        return data

    def _get(self, url, params):
        delay = 5
        for _ in range(self.max_retries):
            r = self.session.get(url, params=params, headers=self.headers, timeout=60)
            if r.status_code != 429 and r.status_code < 500:
                return r
            retry_after = r.headers.get("Retry-After")
            self.sleep(int(retry_after) if retry_after and retry_after.isdigit() else delay)
            delay = min(delay * 2, 300)
        raise RuntimeError(f"ROR API kept failing (last HTTP {r.status_code}) for {url}")
