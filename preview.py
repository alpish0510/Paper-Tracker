"""Preview a topic query without storing anything: papers per year, a random sample
of titles (to judge precision) and which known papers it finds (to judge recall).

    python preview.py --topic sz_xray_joint
    python preview.py --query 'title:"galaxy cluster" abs:"weak lensing"' --years 2010 2026 --refereed
    python preview.py --topic sz_xray_joint --known "<bibcode1>" "<bibcode2>"

Costs about 7 ADS requests per run.
"""

import argparse
import datetime
import math
import os
import random
import sys

from fetch import CONFIG, ENV_FILE, Topic, load_config
from src.env import load_env
from src.scix import ScixClient, ScixError

PAGES = 5  # the sample is drawn from this many random positions in the result list
YEAR_FACET = {"facet": "true", "facet.field": "year", "facet.limit": 200, "facet.mincount": 1}


def year_counts(body):
    """Solr facet list ['2020', 12, '2019', 9, ...] -> {2020: 12, 2019: 9}."""
    flat = body.get("facet_counts", {}).get("facet_fields", {}).get("year", [])
    return {int(flat[i]): flat[i + 1] for i in range(0, len(flat), 2)}


def sample_docs(client, query, total, size, rng):
    """Up to `size` docs from PAGES random, non-overlapping blocks of the result list."""
    if total == 0 or size == 0:
        return []
    rows = max(1, math.ceil(size / PAGES))
    blocks = range(0, total, rows)
    docs = {}
    for start in sorted(rng.sample(blocks, min(PAGES, len(blocks)))):
        body = client.query(query, rows=rows, start=start, fl="bibcode,title,year")
        for d in body["response"]["docs"]:
            docs[d["bibcode"]] = d
    return sorted(docs.values(), key=lambda d: (d.get("year", ""), d["bibcode"]))[:size]


def check_known(client, query, known):
    """(found by the query, exists in SciX at all) as sets of bibcodes."""
    if not known:
        return set(), set()
    clause = "bibcode:(" + " OR ".join(f'"{b}"' for b in known) + ")"
    found = client.query(f"({query}) {clause}", rows=len(known))["response"]["docs"]
    exists = client.query(clause, rows=len(known))["response"]["docs"]
    return {d["bibcode"] for d in found}, {d["bibcode"] for d in exists}


def report(query, total, years, docs, known, found, exists):
    print(f"Query: {query}\n\nTotal: {total} papers")
    if years:
        print("\nPer year:")
        peak = max(years.values())
        for y in sorted(years):
            print(f"  {y}  {years[y]:>5}  {'#' * max(1, round(40 * years[y] / peak))}")
    if docs:
        print(f"\nRandom sample ({len(docs)} of {total}). Count the off-topic ones to estimate precision:")
        for d in docs:
            title = (d.get("title") or ["(no title)"])[0]
            print(f"  {d.get('year', '????')}  {d['bibcode']:<19}  {title[:90]}")
    if known:
        print(f"\nKnown papers found: {len(found)}/{len(known)}  (recall check)")
        for b in known:
            mark = "found" if b in found else ("MISSED" if b in exists else "not in SciX: typo?")
            print(f"  {mark:<18} {b}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--topic", help="topic name from config/topics.yaml")
    which.add_argument("--query", help="a SciX query to try before adding it as a topic")
    ap.add_argument("--years", nargs=2, type=int, metavar=("FIRST", "LAST"),
                    help="year range (default: the topic's, or 2000 to this year)")
    ap.add_argument("--refereed", action="store_true", help="with --query: refereed only")
    ap.add_argument("--sample", type=int, default=20, help="how many titles to show (default 20)")
    ap.add_argument("--known", nargs="+", default=[], metavar="BIBCODE",
                    help="papers the query should find (quote them: bibcodes can contain &)")
    ap.add_argument("--config", default=CONFIG)
    args = ap.parse_args(argv)

    load_env(ENV_FILE)
    if args.topic:
        _, topics = load_config(args.config)
        if args.topic not in topics:
            ap.error(f"unknown topic {args.topic!r}; known: {', '.join(topics)}")
        topic = topics[args.topic]
    else:
        topic = Topic("preview", args.query, 2000, datetime.date.today().year, args.refereed)
    first, last = args.years or (topic.first_year, topic.last_year)
    query = topic.query_for_years(first, last)

    sys.stdout.reconfigure(errors="replace")
    try:
        client = ScixClient(os.environ.get("ADS_TOKEN"))
        body = client.query(query, rows=0, **YEAR_FACET)
        total = body["response"]["numFound"]
        docs = sample_docs(client, query, total, args.sample, random.Random())
        found, exists = check_known(client, query, args.known)
    except ScixError as e:
        sys.exit(f"error: {e}")
    report(query, total, year_counts(body), docs, args.known, found, exists)


if __name__ == "__main__":
    main()
