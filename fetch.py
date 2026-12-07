"""Fetch papers for a topic from SciX, resolve first-author affiliations, store in SQLite.

    python fetch.py --topic sz_xray_joint
    python fetch.py --all

Incremental by year: a stored year is skipped unless it is the latest stored
year for the topic or within one year of today (those may still gain papers).
Each fetched year replaces that topic's rows for that year, so reruns are idempotent.
"""

import argparse
import datetime
import os
import sys
from dataclasses import dataclass

import yaml

from src import db
from src.env import load_env
from src.ror import Resolver
from src.scix import ScixClient, ScixError

CONFIG = "config/topics.yaml"
ENV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
RULES = ("first", "split")
TOPIC_KEYS = {"query", "years", "refereed"}


@dataclass(frozen=True)
class Topic:
    name: str
    query: str
    first_year: int
    last_year: int
    refereed: bool = False

    def query_for_year(self, year):
        return self.query_for_years(year, year)

    def query_for_years(self, first, last):
        years = str(first) if first == last else f"{first}-{last}"
        q = f"({self.query}) year:{years}"
        return q + " property:refereed" if self.refereed else q


def load_config(path=CONFIG):
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    rule = cfg.get("multi_affiliation", "first")
    if rule not in RULES:
        raise ValueError(f"multi_affiliation must be one of {RULES}, got {rule!r}")
    topics = {}
    for name, t in (cfg.get("topics") or {}).items():
        unknown = set(t) - TOPIC_KEYS
        if unknown or "query" not in t or "years" not in t:
            raise ValueError(f"topic {name!r}: needs query and years; unknown keys {sorted(unknown)}")
        first, last = (int(y) for y in t["years"])
        topics[name] = Topic(name, t["query"], first, last, bool(t.get("refereed", False)))
    return rule, topics


def _split(value):
    """Split an ADS ';'-separated field; '-' (ADS's empty marker) becomes None."""
    parts = [p.strip() for p in (value or "").split(";")]
    parts = [None if p in ("", "-") else p for p in parts]
    return parts if any(parts) else []


def first_author_units(doc, rule):
    """[(aff_raw, ads_id, weight)] for the first author of an ADS doc.

    The first author has several affiliations when aff[0] has several
    ';'-separated parts or aff_id[0] has several IDs. Pairing:
      - same number of strings and IDs: zip them
      - one string, several IDs: each ID with the whole string
      - otherwise IDs cannot be aligned: use the strings alone
    rule 'first' keeps the first unit with weight 1; 'split' keeps all with 1/k.
    """
    affs = _split((doc.get("aff") or [""])[0])
    ids = _split((doc.get("aff_id") or [""])[0])
    if len(affs) == len(ids):
        units = list(zip(affs, ids))
    elif len(affs) <= 1 and ids:
        units = [(affs[0] if affs else None, i) for i in ids]
    else:
        units = [(a, None) for a in affs]
    if not units:
        units = [(None, None)]
    if rule == "first":
        units = units[:1]
    w = 1.0 / len(units)
    return [(a, i, w) for a, i in units]


def years_to_fetch(stored, first, last, this_year):
    latest = max(stored) if stored else None
    return [y for y in range(first, last + 1)
            if not (y in stored and y < latest and y < this_year - 1)]


def fetch_topic(conn, client, resolver, topic, rule, this_year):
    for year in years_to_fetch(db.stored_years(conn, topic.name), topic.first_year,
                               topic.last_year, this_year):
        rows, resolved = [], 0.0
        for doc in client.search(topic.query_for_year(year)):
            for part, (aff, ads_id, weight) in enumerate(first_author_units(doc, rule)):
                inst = resolver.resolve(aff, ads_id)
                if inst:
                    db.upsert_institution(conn, inst)
                    resolved += weight
                rows.append({
                    "bibcode": doc["bibcode"], "topic": topic.name, "part": part, "year": year,
                    "title": (doc.get("title") or [None])[0],
                    "first_author": (doc.get("author") or [None])[0],
                    "aff_raw": aff, "ror_id": inst.ror_id if inst else None, "weight": weight,
                })
        db.replace_year(conn, topic.name, year, rows)
        n = len({r["bibcode"] for r in rows})
        print(f"  {topic.name} {year}: {n} papers, {resolved:g} resolved to ROR", flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--topic", help="topic name from config/topics.yaml")
    which.add_argument("--all", action="store_true", help="fetch every topic")
    ap.add_argument("--db", default="clusters.db")
    ap.add_argument("--config", default=CONFIG)
    args = ap.parse_args(argv)

    load_env(ENV_FILE)
    rule, topics = load_config(args.config)
    if args.topic and args.topic not in topics:
        ap.error(f"unknown topic {args.topic!r}; known: {', '.join(topics)}")
    selected = list(topics.values()) if args.all else [topics[args.topic]]

    conn = db.connect(args.db)
    try:
        client = ScixClient(os.environ.get("ADS_TOKEN"))
        resolver = Resolver(db.Cache(conn), client_id=os.environ.get("ROR_CLIENT_ID"))
        this_year = datetime.date.today().year
        for topic in selected:
            print(f"{topic.name} ({topic.first_year}-{topic.last_year}, rule={rule})", flush=True)
            fetch_topic(conn, client, resolver, topic, rule, this_year)
    except ScixError as e:
        sys.exit(f"error: {e}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
