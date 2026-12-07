"""Write web/data.json (papers per institution x topic x year) and print ROR coverage.

    python export.py
"""

import argparse
import json
import os
from collections import defaultdict

from src import db


def aggregate(rows):
    """Group resolved rows with coordinates by (ror_id, topic, year).

    n is the summed weight (a paper count; fractional under the 'split' rule).
    """
    groups = {}
    for r in rows:
        if r["ror_id"] is None or r["lat"] is None or r["lon"] is None:
            continue
        key = (r["ror_id"], r["topic"], r["year"])
        g = groups.setdefault(key, {
            "ror_id": r["ror_id"], "name": r["name"], "country": r["country"],
            "lat": r["lat"], "lon": r["lon"], "topic": r["topic"], "year": r["year"],
            "n": 0.0, "bibcodes": set(),
        })
        g["n"] += r["weight"]
        g["bibcodes"].add(r["bibcode"])
    out = []
    for key in sorted(groups):
        g = groups[key]
        g["n"] = round(g["n"], 3)
        g["bibcodes"] = sorted(g["bibcodes"])
        out.append(g)
    return out


def coverage(rows):
    """{topic: {"all": (resolved, total), year: (resolved, total)}}.

    total counts distinct papers; resolved sums the weight of rows with a ROR ID,
    so a paper split across two affiliations with one resolved counts 0.5.
    """
    papers = defaultdict(set)
    resolved = defaultdict(float)
    for r in rows:
        for k in ((r["topic"], "all"), (r["topic"], r["year"])):
            papers[k].add(r["bibcode"])
            if r["ror_id"] is not None:
                resolved[k] += r["weight"]
    out = defaultdict(dict)
    for (topic, year), bibs in papers.items():
        out[topic][year] = (resolved[(topic, year)], len(bibs))
    return dict(out)


def print_coverage(cov, no_coords):
    print("ROR coverage (fraction of papers whose first-author affiliation resolved)")
    for topic in sorted(cov):
        res, tot = cov[topic]["all"]
        print(f"\n{topic}: {res:g}/{tot} = {res / tot:.1%}")
        for year in sorted(y for y in cov[topic] if y != "all"):
            res, tot = cov[topic][year]
            print(f"  {year}  {res:>8g}/{tot:<5} {res / tot:6.1%}")
    if no_coords:
        print(f"\n{no_coords} resolved institution(s) have no coordinates in ROR and are left off the map.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", default="clusters.db")
    ap.add_argument("--out", default=os.path.join("web", "data.json"))
    args = ap.parse_args(argv)

    conn = db.connect(args.db)
    try:
        rows = db.paper_rows(conn)
    finally:
        conn.close()
    data = aggregate(rows)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"wrote {len(data)} records to {args.out}\n")
    no_coords = len({r["ror_id"] for r in rows if r["ror_id"] and r["lat"] is None})
    print_coverage(coverage(rows), no_coords)


if __name__ == "__main__":
    main()
