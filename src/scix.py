"""SciX/ADS search API client. Only talks to the API; knows nothing about storage."""

import time

import requests

API_URL = "https://api.adsabs.harvard.edu/v1/search/query"
FIELDS = "bibcode,title,year,author,aff,aff_id,inst,doi"
ROWS = 2000


class ScixError(RuntimeError):
    pass


class RateLimitError(ScixError):
    pass


class ScixClient:
    """Paginated search against the SciX/ADS API.

    Rate limits: after every response the X-RateLimit-Remaining header is read.
    When it drops to `low_water` or below (or the API answers 429), the client
    waits until X-RateLimit-Reset if that is at most `max_wait` seconds away,
    and otherwise stops with RateLimitError so the remaining quota is kept.
    """

    def __init__(self, token, session=None, low_water=10, max_wait=900,
                 sleep=time.sleep, clock=time.time):
        if not token:
            raise ScixError("ADS_TOKEN is not set")
        self.session = session or requests.Session()
        self.headers = {"Authorization": f"Bearer {token}"}
        self.low_water = low_water
        self.max_wait = max_wait
        self.sleep = sleep
        self.clock = clock

    def query(self, q, rows=0, start=0, fl="bibcode", **extra):
        """One request; returns the raw JSON body. `extra` adds params such as facets."""
        params = {"q": q, "fl": fl, "rows": rows, "start": start, "sort": "bibcode asc", **extra}
        return self._get(params)

    def search(self, query):
        """Yield every document matching `query`, paging with rows/start."""
        start = 0
        while True:
            resp = self.query(query, rows=ROWS, start=start, fl=FIELDS)["response"]
            docs = resp["docs"]
            yield from docs
            start += len(docs)
            if not docs or start >= resp["numFound"]:
                return

    def _get(self, params):
        while True:
            r = self.session.get(API_URL, params=params, headers=self.headers, timeout=60)
            if r.status_code == 429:
                self._wait_for_reset(r, remaining=0)
                continue
            if r.status_code == 401:
                raise ScixError("ADS rejected the token (401): check ADS_TOKEN")
            if r.status_code != 200:
                raise ScixError(f"ADS returned HTTP {r.status_code}: {r.text[:300]}")
            remaining = r.headers.get("X-RateLimit-Remaining")
            if remaining is not None and int(remaining) <= self.low_water:
                self._wait_for_reset(r, remaining=int(remaining))
            return r.json()

    def _wait_for_reset(self, r, remaining):
        reset = r.headers.get("X-RateLimit-Reset")
        wait = int(reset) - self.clock() if reset else None
        if wait is None or wait > self.max_wait:
            when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(reset))) if reset else "unknown"
            raise RateLimitError(
                f"ADS rate limit low ({remaining} requests left); quota resets at {when}. "
                "Rerun then: fetching is incremental.")
        self.sleep(max(wait, 1))
