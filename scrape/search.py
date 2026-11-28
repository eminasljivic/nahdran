"""
Prototype: find help services near a German postcode (PLZ) or address using OpenStreetMap.
Works with ANY search term, not just fixed categories.

Flow:
  1. Match the user's free text to a known category (keyword list)
  2. Postcode/address -> coordinates (Nominatim)
  3a. Known category -> targeted search via OSM tags
  3b. Unknown term   -> general search: term in name/description
  4. Nothing found   -> the term is logged (to extend the keyword list)

Usage:  python filtering.py 10115 "ich brauche eine dusche"
        python filtering.py 10115 schuldnerberatung
"""

import math
import re
from datetime import datetime

import requests

from categories import CATEGORIES

HEADERS = {"User-Agent": "hilfe-prototyp/0.1"}
LOG_FILE = "unknown_requests.log"

# German filler words that don't help in the general search
STOP_WORDS = {"ich", "brauche", "suche", "eine", "einen", "ein", "bitte", "wo",
                "gibt", "es", "kostenlos", "kostenlose", "kostenlosen", "hilfe", "mit",
                "für", "in", "der", "die", "das", "nähe", "mir", "mein", "meine", "und",
                "kann", "zum", "zur", "wer", "hat", "kostenloses",
                "ist", "sind", "habe", "keine", "kein", "heute", "nacht"}


def detect_category(text):
    """Step 1: free text -> known category (or None).
    On a tie, the category listed first wins."""
    text = text.lower()
    hits = {}
    for name, cat in CATEGORIES.items():
        score = sum(1 for w in cat["keywords"] if w in text)
        if score:
            hits[name] = score
    return max(hits, key=hits.get) if hits else None


def overpass(filters, lat, lon, radius_m):
    parts = "".join(f"nwr{f}(around:{radius_m},{lat},{lon});" for f in filters)
    query = f"[out:json][timeout:25];({parts});out center tags;"
    r = requests.post("https://overpass-api.de/api/interpreter",
                      data={"data": query}, headers=HEADERS, timeout=120)
    r.raise_for_status()
    return r.json()["elements"]


def search_category(category, lat, lon, radius_m=5000):
    """Step 3a: targeted search using the category's tags."""
    return overpass(CATEGORIES[category]["tags"], lat, lon, radius_m)


def search_free_text(words, lat, lon, radius_m=5000):
    """Step 3b: general search - term anywhere in name or description.
    Finds e.g. 'Schuldnerberatung', 'Frauenhaus', 'Kältebus', 'Repair Café' ..."""
    filters = []
    for w in words:
        w = re.escape(w)
        filters.append(f'["name"~"{w}",i]')
        filters.append(f'["description"~"{w}",i]')
    return overpass(filters, lat, lon, radius_m) if filters else []


def distance_km(lat1, lon1, lat2, lon2):
    R = 6371
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def prepare_results(elements, lat, lon):
    results, seen = [], set()
    for e in elements:
        t = e.get("tags", {})
        e_lat = e.get("lat") or e.get("center", {}).get("lat")
        e_lon = e.get("lon") or e.get("center", {}).get("lon")
        if e_lat is None or e["id"] in seen:
            continue
        seen.add(e["id"])
        street = " ".join(filter(None, [t.get("addr:street"), t.get("addr:housenumber")]))
        town = " ".join(filter(None, [t.get("addr:postcode"), t.get("addr:city")]))
        results.append({
            "name": t.get("name", "Unnamed"),
            "address": ", ".join(filter(None, [street, town])) or None,
            "phone": t.get("phone") or t.get("contact:phone"),
            "hours": t.get("opening_hours"),
            "distance": distance_km(lat, lon, e_lat, e_lon),
            "maps": f"https://www.openstreetmap.org/?mlat={e_lat}&mlon={e_lon}#map=18/{e_lat}/{e_lon}",
            "osm": f"{e['type']}/{e['id']}",  # e.g. "node/123" – links the place to a verified charity
        })
    return sorted(results, key=lambda x: x["distance"])


def log_unknown(location, text):
    """Step 4: remember what wasn't found - this is how the keyword list grows."""
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M}\t{location}\t{text}\n")
