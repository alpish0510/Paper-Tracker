# Paper-Tracker

Maps where research on a galaxy-cluster topic is happening, using the **first author's
affiliation** of each paper found in SciX/ADS.

```
config/topics.yaml   topics: query + year range (+ optional refereed flag)
src/scix.py          SciX/ADS search client (pagination, rate limits)
src/ror.py           affiliation -> ROR organization, with caching
src/db.py            SQLite schema and IO
fetch.py             SciX -> resolve -> clusters.db
export.py            clusters.db -> web/data.json + coverage report
web/                 static Leaflet map (index.html, app.js, style.css)
tests/               pytest, HTTP mocked
```

## Setup

```
python -m pip install -r requirements.txt
```

Your keys go in two git-ignored files. Each person creates their own copy from the
committed templates:

```
cp .env.example .env                       # then fill in ADS_TOKEN (and ROR_CLIENT_ID)
cp web/config.example.js web/config.js     # then fill in the CARTO key
```

- `ADS_TOKEN`: get it from SciX (Account → Settings → API Token).
- `ROR_CLIENT_ID` (optional, free, from https://ror.org/api-client-id) is sent as the
  `Client-Id` header. ROR gives requests without one a much lower rate limit, so set it
  for large topics. The resolver backs off and retries on HTTP 429 either way.

`fetch.py` and `preview.py` read `.env` automatically. A variable already set in your
environment (for example with `$env:ADS_TOKEN = "..."`) takes priority over the file.

## Run

```
python fetch.py --topic sz_xray_joint     # or: python fetch.py --all
python export.py                          # writes web/data.json, prints coverage
python -m http.server -d web              # open http://localhost:8000
```

The map has to be served over HTTP, because it loads `data.json` with `fetch()`.
Opening `index.html` from disk will not work.

CARTO's Positron and Dark Matter basemaps need a free API key
(https://carto.com/basemaps/apikey/). Copy `web/config.example.js` to `web/config.js`
and paste the key there. `config.js` is git-ignored. Without a key, the markers and
panels still work, but every tile shows an "API KEY REQUIRED" watermark.

`fetch.py` queries one year at a time and replaces that topic's rows for each year it
fetches, so reruns are safe. It skips years already stored, except the latest stored
year and the last two calendar years, which may still gain papers. After you change a
topic's query, delete `clusters.db` (or that topic's rows) and fetch again.
ROR lookups are cached in the `ror_cache` table, so a rerun makes no repeat ROR calls.

If the ADS quota runs low (`X-RateLimit-Remaining` ≤ 10), the client waits for the
reset when it is at most 15 minutes away. Otherwise it stops with a message, and you
can rerun after the reset.

## Adding a topic

Add an entry under `topics:` in `config/topics.yaml`:

```yaml
  cluster_weak_lensing:
    query: 'abs:("galaxy cluster" OR "galaxy clusters") abs:("weak lensing") collection:astronomy'
    years: [2005, 2026]
    refereed: true        # optional; appends property:refereed
```

Do not put `year:` or `property:refereed` in `query`: they are added for you.

### Designing a query

Use `preview.py` to try a query before you fetch it. It stores nothing and costs
about 7 ADS requests per run:

```
python preview.py --query 'title:("galaxy cluster" OR "galaxy clusters") abs:"weak lensing"' --years 2010 2026 --refereed --known "<bibcode1>" "<bibcode2>"
```

It prints the total, the papers per year, 20 random titles and whether each `--known`
paper was found. Repeat until the result is right:

1. **Precision:** count the off-topic titles in the sample. If more than 2–3 of 20 are
   off-topic, tighten the query. Move the core concept from `abs:` to `title:`, use
   `NEAR5` (`abs:("Sunyaev-Zel'dovich" NEAR5 "X-ray")`), use `=` for exact terms, or
   exclude terms with `-title:(...)`.
2. **Recall:** list 5–10 papers that must be in the topic and pass them with `--known`.
   If one is `MISSED`, read its abstract to see which word your query lacks, then add
   it with `OR`.
3. Run it again. A rerun draws a fresh random sample.

When it's right, copy the query into `topics.yaml` and run `fetch.py`. If you changed
an existing topic, delete `clusters.db` first.
`python preview.py --topic NAME` checks a topic that is already in the config.

## How affiliations are resolved

Only `aff[0]`, `aff_id[0]` (the first author) are used. When the first author has
several affiliations (`;`-separated in `aff`, or several IDs in `aff_id`), the
`multi_affiliation` setting in `topics.yaml` chooses the rule:

- `first` (default): the first affiliation gets the paper.
- `split`: each affiliation gets an equal fraction, so counts can be fractional.

Strings and IDs are paired by position when their counts match. When there is one
string and several IDs, each ID is paired with the whole string. In any other case
the IDs cannot be aligned, so only the strings are used.

Each affiliation is resolved in this order:

1. **ADS affiliation ID → ROR ID**, using the ADS mapping file
   [`ROR_ADS.tsv`](https://github.com/adsabs/CanonicalAffiliations). If the ADS ID has
   no ROR ID, its ADS canonical name (from `parent_child.tsv`) is matched with the ROR
   affiliation endpoint. Both files are downloaded once and then kept in `ror_cache`.
2. **The raw affiliation string**, matched with the ROR affiliation endpoint.
3. Otherwise the affiliation is stored as **unresolved** (`ror_id` NULL).

A match from the ROR affiliation endpoint is accepted only when `chosen` is true.
Coordinates always come from ROR (GeoNames) and are never guessed. Institutions that
ROR has no coordinates for are counted as resolved but left off the map.

## Data

`clusters.db` tables:

- `papers(bibcode, topic, part, year, title, first_author, aff_raw, ror_id, weight)`,
  primary key `(bibcode, topic, part)`. `part` is the index of the first author's
  affiliation. It is always 0 under `first`. Under `split` a paper has one row per
  affiliation.
- `institutions(ror_id, name, country, lat, lon)`
- `ror_cache(key, json)`

`web/data.json` is a list of
`{ror_id, name, country, lat, lon, topic, year, n, bibcodes[]}`, with one entry per
institution × topic × year. `n` is the summed weight.

The coverage report gives the fraction of papers per topic and per year whose
first-author affiliation resolved to a ROR ID.

## Tests

```
python -m pytest
```
