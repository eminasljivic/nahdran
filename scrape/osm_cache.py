"""Small persistent cache for OpenStreetMap data (SQLite, scrape/osm_cache.db).

Stores raw OSM elements, never prepared results: open_now and distance are computed fresh
on every search. After changing FILTER_RULES in search.py, delete osm_cache.db once.
"""
import json
import sqlite3
import time
from pathlib import Path

DB = Path(__file__).resolve().parent / "osm_cache.db"
MISS = object()  # "not in the cache" – distinguishes it from a cached empty result


def _connect():
    con = sqlite3.connect(DB, timeout=10)
    con.execute("PRAGMA journal_mode=WAL")  # the bot searches from several threads
    con.execute("CREATE TABLE IF NOT EXISTS cache ("
                " key TEXT PRIMARY KEY, value TEXT, fetched REAL, ttl REAL)")
    return con


def get(key, allow_stale=False):
    """Cached value, or MISS. allow_stale: also return expired entries (server down)."""
    con = _connect()
    try:
        row = con.execute("SELECT value, fetched, ttl FROM cache WHERE key = ?", (key,)).fetchone()
    finally:
        con.close()
    if row is None:
        return MISS
    value, fetched, ttl = row
    if not allow_stale and time.time() - fetched > ttl:
        return MISS
    return json.loads(value)


def put(key, value, ttl):
    con = _connect()
    try:
        with con:
            con.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?, ?)",
                        (key, json.dumps(value), time.time(), ttl))
    finally:
        con.close()
