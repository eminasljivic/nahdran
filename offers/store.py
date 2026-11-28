"""Providers and their offers, stored in SQLite (offers/nahdran.db).

Two kinds of providers:
  - verified charities: registered with the staff code (verified = 1). Their location is ideally
    linked to their OpenStreetMap entry (osm = "node/123"), so map search results can show
    their current offers directly.
  - private people:     anyone who posts an offer without the code (verified = 0).
    Location from a postcode, address or shared location.

Every provider has one location (lat, lon); their offers are at that location.
"""
import json
import math
import re
import sqlite3
import time
from pathlib import Path

DB = Path(__file__).resolve().parent / "nahdran.db"
MAX_AGE_H = 12  # offers older than this are not shown

PROVIDER_COLUMNS = {
    "user_id": "INTEGER PRIMARY KEY", "name": "TEXT", "username": "TEXT", "verified": "INTEGER",
    "last_cat": "TEXT", "lat": "REAL", "lon": "REAL", "osm": "TEXT", "place": "TEXT",
    "info": "TEXT",  # JSON from OpenStreetMap: address, hours, phone, website, maps (verified charities)
}


def connect():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE IF NOT EXISTS providers ("
                + ", ".join(f"{k} {v}" for k, v in PROVIDER_COLUMNS.items()) + ")")
    con.execute(
        "CREATE TABLE IF NOT EXISTS provider_offers ("
        " user_id INTEGER, category TEXT, amount INTEGER, note TEXT, updated REAL,"
        " PRIMARY KEY (user_id, category))"
    )
    _migrate(con)
    return con


def _migrate(con):
    """Bring databases of older versions up to date."""
    existing = {r["name"] for r in con.execute("PRAGMA table_info(providers)")}
    for column, kind in PROVIDER_COLUMNS.items():
        if column not in existing:  # location columns were added later
            con.execute(f"ALTER TABLE providers ADD COLUMN {column} {kind}")

    tables = {r["name"] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "staff" in tables:  # first version: staff(user_id, org, last_cat) + offers(org, …), all verified
        con.execute("INSERT OR IGNORE INTO providers (user_id, name, verified, last_cat)"
                    " SELECT user_id, org, 1, last_cat FROM staff")
        if "offers" in tables:
            con.execute(
                "INSERT OR IGNORE INTO provider_offers"
                " SELECT s.user_id, o.category, o.amount, o.note, o.updated"
                " FROM offers o JOIN staff s ON s.org = o.org"
            )
            con.execute("DROP TABLE offers")
        con.execute("DROP TABLE staff")
    con.commit()


def distance_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


# ---------- providers ----------

def get_provider(user_id: int):
    """Row with name, verified, last_cat, lat, lon, osm, place – or None."""
    with connect() as con:
        return con.execute("SELECT * FROM providers WHERE user_id = ?", (user_id,)).fetchone()


def register_provider(user_id: int, name: str, username: str | None, verified: bool):
    """New provider, or update name / verification of an existing one.
    Switching between private and verified removes the old offers and location
    (they belonged to the other status)."""
    with connect() as con:
        old = con.execute("SELECT verified FROM providers WHERE user_id = ?", (user_id,)).fetchone()
        if old and old["verified"] != int(verified):
            con.execute("DELETE FROM provider_offers WHERE user_id = ?", (user_id,))
            con.execute("UPDATE providers SET lat = NULL, lon = NULL, osm = NULL, place = NULL, info = NULL"
                        " WHERE user_id = ?", (user_id,))
        con.execute(
            "INSERT INTO providers (user_id, name, username, verified) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(user_id) DO UPDATE SET name = excluded.name, username = excluded.username,"
            " verified = excluded.verified",
            (user_id, name, username, int(verified)),
        )


def set_location(user_id: int, lat: float, lon: float, osm: str | None, place: str | None):
    """osm: "node/123" / "way/45" / "relation/6" if linked to OpenStreetMap, else None."""
    with connect() as con:
        con.execute("UPDATE providers SET lat = ?, lon = ?, osm = ?, place = ?, info = NULL WHERE user_id = ?",
                    (lat, lon, osm, place, user_id))


def set_osm_info(user_id: int, osm: str | None, info: dict):
    """Store the OpenStreetMap details of a provider. osm: the matched OSM entry (links the charity
    to map search results), or None to keep the current one."""
    with connect() as con:
        con.execute("UPDATE providers SET osm = COALESCE(?, osm), info = ? WHERE user_id = ?",
                    (osm, json.dumps(info, ensure_ascii=False), user_id))


def providers_without_info():
    """Verified charities with a location but no OpenStreetMap details yet."""
    with connect() as con:
        return con.execute("SELECT * FROM providers WHERE verified = 1 AND lat IS NOT NULL"
                           " AND info IS NULL").fetchall()


def set_last_category(user_id: int, category: str):
    with connect() as con:
        con.execute("UPDATE providers SET last_cat = ? WHERE user_id = ?", (category, user_id))


# ---------- offers ----------

def parse_offer(text: str):
    """'30 Portionen Suppe' -> (30, 'Portionen Suppe'); 'Mäntel' -> (None, 'Mäntel'); '12' -> (12, '')."""
    m = re.match(r"^(\d+)\s*(.*)$", text, re.S)
    if m:
        return int(m.group(1)), m.group(2).strip()
    return None, text.strip()


def ago(ts: float, T) -> str:
    minutes = int((time.time() - ts) / 60)
    return T["ago_min"].format(m=minutes) if minutes < 60 else T["ago_h"].format(h=minutes // 60)


def _what(amount, note, T) -> str:
    if amount is None:
        return note
    return f"{amount} {note}" if note else f"{amount} {T['free']}"


def format_offer(row, T, km: float | None = None) -> str:
    """One line: '✅ Tafel (1.2 km) – 5 frei (vor 3 Min.)' / '👤 Anna (@anna) – 2 Schlafsäcke (…)'."""
    who = row["name"]
    if not row["verified"] and row["username"]:
        who += f" (@{row['username']})"
    if km is not None:
        who += f" ({km:.1f} km)"
    icon = "✅" if row["verified"] else "👤"
    line = f"{icon} {who} – {_what(row['amount'], row['note'], T)} ({ago(row['updated'], T)})"
    return line + details(row) if row["verified"] else line


def details(row) -> str:
    """Address, opening hours, phone, website and map link of a verified charity ('' if unknown)."""
    info = json.loads(row["info"]) if row["info"] else {}
    address = info.get("address") or row["place"]
    maps = info.get("maps") or (
        f"https://www.openstreetmap.org/?mlat={row['lat']}&mlon={row['lon']}#map=18/{row['lat']}/{row['lon']}"
        if row["lat"] is not None else None)
    lines = [f"📍 {address}" if address else None,
             f"🕖 {info['hours']}" if info.get("hours") else None,
             f"📞 {info['phone']}" if info.get("phone") else None,
             f"🌐 {info['website']}" if info.get("website") else None,
             f"🗺️ {maps}" if maps else None]
    return "".join(f"\n{line}" for line in lines if line)


def save_offer(user_id: int, category: str, text: str, username: str | None, T) -> str:
    """Store (or with "0" remove) an offer. Returns the confirmation message."""
    amount, note = parse_offer(text)
    label = T["cats"][category]
    with connect() as con:
        con.execute("UPDATE providers SET username = ? WHERE user_id = ?", (username, user_id))
        if amount == 0 and not note:
            con.execute("DELETE FROM provider_offers WHERE user_id = ? AND category = ?", (user_id, category))
            name = con.execute("SELECT name FROM providers WHERE user_id = ?", (user_id,)).fetchone()["name"]
            return T["removed"].format(cat=label, org=name)
        con.execute("INSERT OR REPLACE INTO provider_offers VALUES (?, ?, ?, ?, ?)",
                    (user_id, category, amount, note, time.time()))
        row = con.execute(
            "SELECT p.*, o.amount, o.note, o.updated FROM provider_offers o"
            " JOIN providers p ON p.user_id = o.user_id WHERE o.user_id = ? AND o.category = ?",
            (user_id, category),
        ).fetchone()
    return T["saved"].format(cat=label, offer=format_offer(row, T))


_CURRENT = ("o.updated > ? AND (o.amount IS NULL OR o.amount > 0)")


def _rows(con, category, verified: bool):
    return con.execute(
        "SELECT p.*, o.category, o.amount, o.note, o.updated"
        " FROM provider_offers o JOIN providers p ON p.user_id = o.user_id"
        f" WHERE o.category = ? AND p.verified = ? AND {_CURRENT}"
        " ORDER BY o.amount IS NULL, o.amount DESC, o.updated DESC",
        (category, int(verified), time.time() - MAX_AGE_H * 3600),
    ).fetchall()


def _nearby(rows, near, max_km):
    """[(km, row)] – with near=(lat, lon) only offers within max_km (the map search radius), closest first
    (offers without a location are left out, we can't tell if they're close).
    Without near: all offers, km = None."""
    if not near:
        return [(None, r) for r in rows]
    found = [(distance_km(*near, r["lat"], r["lon"]), r) for r in rows if r["lat"] is not None]
    return sorted((x for x in found if x[0] <= max_km), key=lambda x: x[0])


def live_offers(categories, T, verified: bool, near=None, max_km=None, exclude_osm=()) -> str:
    """Current offers of verified charities (verified=True) or private people (False) as text ('' if none).
    near=(lat, lon) + max_km: only offers within max_km (same radius as the map search), closest first.
    exclude_osm: charities already shown next to their map result."""
    blocks = []
    with connect() as con:
        for category in categories:
            rows = [r for r in _rows(con, category, verified) if not (r["osm"] and r["osm"] in exclude_osm)]
            lines = [format_offer(r, T, km) for km, r in _nearby(rows, near, max_km)]
            if not lines:
                continue
            sep = "\n\n" if verified else "\n"  # verified entries have several lines each
            blocks.append(T["cats"][category] + "\n" + sep.join(lines))
    return "\n\n".join(blocks)


def count_private(categories, near=None, max_km=None) -> int:
    with connect() as con:
        return sum(len(_nearby(_rows(con, c, verified=False), near, max_km)) for c in categories)


def offers_at_osm(osm_refs, T) -> dict:
    """{osm_ref: ["✅ 🛏 Schlafplätze: 5 frei (vor 3 Min.)", …]} for verified charities linked to these places."""
    refs = [r for r in osm_refs if r]
    if not refs:
        return {}
    found = {}
    with connect() as con:
        rows = con.execute(
            "SELECT p.osm, o.category, o.amount, o.note, o.updated"
            " FROM provider_offers o JOIN providers p ON p.user_id = o.user_id"
            f" WHERE p.verified = 1 AND p.osm IN ({','.join('?' * len(refs))}) AND {_CURRENT}"
            " ORDER BY o.category",
            (*refs, time.time() - MAX_AGE_H * 3600),
        ).fetchall()
    for r in rows:
        line = f"✅ {T['cats'][r['category']]}: {_what(r['amount'], r['note'], T)} ({ago(r['updated'], T)})"
        found.setdefault(r["osm"], []).append(line)
    return found
