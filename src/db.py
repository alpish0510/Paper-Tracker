"""SQLite schema and IO. No API calls and no business logic."""

import json
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    bibcode      TEXT NOT NULL,
    topic        TEXT NOT NULL,
    part         INTEGER NOT NULL,   -- index of the first author's affiliation (0 unless split)
    year         INTEGER NOT NULL,
    title        TEXT,
    first_author TEXT,
    aff_raw      TEXT,
    ror_id       TEXT,               -- NULL = unresolved
    weight       REAL NOT NULL,
    PRIMARY KEY (bibcode, topic, part)
);
CREATE INDEX IF NOT EXISTS papers_topic_year ON papers(topic, year);
CREATE TABLE IF NOT EXISTS institutions (
    ror_id  TEXT PRIMARY KEY,
    name    TEXT NOT NULL,
    country TEXT,
    lat     REAL,
    lon     REAL
);
CREATE TABLE IF NOT EXISTS ror_cache (
    key  TEXT PRIMARY KEY,
    json TEXT NOT NULL
);
"""

PAPER_COLUMNS = ("bibcode", "topic", "part", "year", "title", "first_author",
                 "aff_raw", "ror_id", "weight")


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


class Cache:
    """Key/value cache backed by the ror_cache table. Each put is committed."""

    def __init__(self, conn):
        self.conn = conn

    def get(self, key):
        row = self.conn.execute("SELECT json FROM ror_cache WHERE key = ?", (key,)).fetchone()
        return None if row is None else json.loads(row["json"])

    def put(self, key, value):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO ror_cache(key, json) VALUES (?, ?)",
                              (key, json.dumps(value)))


def upsert_institution(conn, inst):
    with conn:
        conn.execute("INSERT OR REPLACE INTO institutions(ror_id, name, country, lat, lon) "
                     "VALUES (?, ?, ?, ?, ?)",
                     (inst.ror_id, inst.name, inst.country, inst.lat, inst.lon))


def replace_year(conn, topic, year, rows):
    """Atomically replace all papers of one topic and year. rows: dicts keyed by PAPER_COLUMNS."""
    cols = ", ".join(PAPER_COLUMNS)
    marks = ", ".join("?" for _ in PAPER_COLUMNS)
    with conn:
        conn.execute("DELETE FROM papers WHERE topic = ? AND year = ?", (topic, year))
        conn.executemany(f"INSERT INTO papers({cols}) VALUES ({marks})",
                         [tuple(r[c] for c in PAPER_COLUMNS) for r in rows])


def stored_years(conn, topic):
    return {r[0] for r in conn.execute("SELECT DISTINCT year FROM papers WHERE topic = ?", (topic,))}


def paper_rows(conn):
    """Every paper row joined with its institution (institution fields NULL if unresolved)."""
    sql = """SELECT p.bibcode, p.topic, p.year, p.weight, p.ror_id,
                    i.name, i.country, i.lat, i.lon
             FROM papers p LEFT JOIN institutions i ON i.ror_id = p.ror_id
             ORDER BY p.topic, p.year, p.bibcode, p.part"""
    return [dict(r) for r in conn.execute(sql)]
