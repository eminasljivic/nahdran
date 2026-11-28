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

import logging
import math
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

HEADERS = {"User-Agent": "hilfe-prototyp/0.1"}
LOG_FILE = "unknown_requests.log"
RADIUS_M = 5000  # search radius around the person – the bot shows provider offers in the same radius
log = logging.getLogger("nahdran.search")

FILTER_RULES = {
    "wheelchair": {"yes", "limited"},              # wheelchair accessible
    "fee": {"no"},                                 # free of charge
    "access": {"yes", "permissive", "customers"},  # open to everyone / customers
}
STRICT_FILTERS = False


def passes_filters(tags):
    """True if the place doesn't contradict any of the FILTER_RULES."""
    for key, allowed in FILTER_RULES.items():
        value = tags.get(key)
        if value is None:
            if STRICT_FILTERS:
                return False
            continue
        if value.strip().lower() not in allowed:
            return False
    return True


CATEGORIES = {
    "Food": {
        "keywords": ["essen", "hunger", "tafel", "suppenküche", "lebensmittel",
                         "mahlzeit", "foodsharing", "frühstück", "mittagessen"],
        "tags": ['["social_facility"="food_bank"]', '["social_facility"="soup_kitchen"]',
                 '["amenity"="food_sharing"]'],
    },
    "Place to sleep": {
        "keywords": ["schlafen", "schlafplatz", "übernachtung", "notunterkunft",
                         "bett", "obdach", "wohnungslos", "obdachlos", "unterkunft"],
        "tags": ['["social_facility"="shelter"]'],
    },
    "Clothing": {
        "keywords": ["kleidung", "kleider", "jacke", "schuhe", "kleiderkammer",
                         "schlafsack", "decke"],
        "tags": ['["social_facility"="clothing_bank"]', '["amenity"="give_box"]'],
    },
    "Showers": {
        "keywords": ["dusche", "duschen", "waschen", "hygiene"],
        "tags": ['["amenity"="shower"]'],
    },
    "Toilets": {
        "keywords": ["toilette", "klo", "wc"],
        "tags": ['["amenity"="toilets"]'],
    },
    "Drinking water": {
        "keywords": ["wasser", "trinkwasser", "durst", "trinken"],
        "tags": ['["amenity"="drinking_water"]'],
    },
    "Vet": {
        "keywords": ["tierarzt", "hund", "katze", "haustier"],
        "tags": ['["amenity"="veterinary"]'],
    },
    "Doctor": {
        "keywords": ["arzt", "ärztin", "krank", "medizin", "verletzt",
                         "schmerzen", "praxis"],
        "tags": ['["amenity"="doctors"]', '["amenity"="clinic"]',
                 '["healthcare"="doctor"]'],
    },
    "Pharmacy": {
        "keywords": ["apotheke", "medikament", "tabletten"],
        "tags": ['["amenity"="pharmacy"]'],
    },
    "Counselling": {
        "keywords": ["beratung", "hilfe", "sozialberatung", "anlaufstelle",
                         "rechtsberatung", "anwalt", "recht", "schulden",
                         "schuldnerberatung", "psychisch", "sucht"],
        "tags": ['["social_facility"="outreach"]', '["healthcare"="counselling"]',
                 '["office"="lawyer"]'],
    },
    "Internet/Power": {
        "keywords": ["wlan", "internet", "handy laden", "strom", "steckdose",
                         "computer"],
        "tags": ['["amenity"="library"]', '["internet_access"="wlan"]["internet_access:fee"="no"]'],
    },
    "Police/Emergency": {
        "keywords": ["polizei", "gewalt", "bedroht", "angst", "notfall"],
        "tags": ['["amenity"="police"]'],
    },
}

# German filler words that don't help in the general search
STOP_WORDS = {"ich", "brauche", "suche", "eine", "einen", "ein", "bitte", "wo",
                "gibt", "es", "kostenlos", "kostenlose", "kostenlosen", "hilfe", "mit",
                "für", "in", "der", "die", "das", "nähe", "mir", "mein", "meine", "und",
                "kann", "zum", "zur", "wer", "hat", "kostenloses",
                "ist", "sind", "habe", "keine", "kein", "heute", "nacht"}


def detect_category(text):
    """Step 1: free text -> known category (or None).
    Same matching as the bots (common/keywords.py): whole words, so "bed" doesn't match "bedroht".
    On a tie, the category listed first wins."""
    text = text.lower()
    hits = {}
    for name, cat in CATEGORIES.items():
        score = sum(1 for w in cat["keywords"] if w in text)
        if score:
            hits[name] = score
    return max(hits, key=hits.get) if hits else None


OVERPASS_SERVERS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]


def overpass(filters, lat, lon, radius_m):
    parts = "".join(f"nwr{f}(around:{radius_m},{lat},{lon});" for f in filters)
    query = f"[out:json][timeout:25];({parts});out center tags;"

    last_error = None
    for url in OVERPASS_SERVERS:
        try:
            r = requests.post(url, data={"data": query}, headers=HEADERS, timeout=120)
            r.raise_for_status()
            elements = r.json()["elements"]
            # Filter right here, so that a category search whose hits are all filtered out
            # counts as "nothing found" and the free-text search still runs.
            return [e for e in elements if passes_filters(e.get("tags", {}))]
        except requests.RequestException as e:
            last_error = e   # this server failed -> try the next one
    raise last_error


def search_category(category, lat, lon, radius_m=RADIUS_M):
    """Step 3a: targeted search using the category's tags."""
    log.info("Category search: %r", category)
    return overpass(CATEGORIES[category]["tags"], lat, lon, radius_m)


def search_free_text(words, lat, lon, radius_m=RADIUS_M):
    """Step 3b: general search - term anywhere in name or description.
    Finds e.g. 'Schuldnerberatung', 'Frauenhaus', 'Kältebus', 'Repair Café' ..."""
    filters = []
    for w in words:
        w = re.escape(w)
        filters.append(f'["name"~"{w}",i]')
        filters.append(f'["description"~"{w}",i]')
    log.info("Free-text search: words=%r (%d regex filters – these are slow on Overpass)", words, len(filters))
    if not filters:
        log.info("Free-text search: no words left, skipped")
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
        operator = t.get("operator")  # e.g. "Caritas", "DRK", "Diakonie", "AWO"
        results.append({
            # Many social facilities have no name, but the operator is mapped
            "name": t.get("name") or operator or "Unnamed",
            # Only show the operator separately if it isn't already used as the name
            "operator": operator if t.get("name") and operator != t.get("name") else None,
            "address": ", ".join(filter(None, [street, town])) or None,
            # German mappers use both "phone" and "contact:phone" (same for website/email)
            "phone": t.get("phone") or t.get("contact:phone") or t.get("contact:mobile"),
            "website": t.get("website") or t.get("contact:website"),
            "email": t.get("email") or t.get("contact:email"),
            "hours": t.get("opening_hours"),
            "wheelchair": t.get("wheelchair"),
            "fee": t.get("fee"),
            # Free text, often eligibility rules ("nur für Frauen", "Ausweis erforderlich")
            "info": t.get("description") or t.get("note"),
            "distance": distance_km(lat, lon, e_lat, e_lon),
            "maps": f"https://www.openstreetmap.org/?mlat={e_lat}&mlon={e_lon}#map=18/{e_lat}/{e_lon}",
            "osm": f"{e['type']}/{e['id']}",  # e.g. "node/123" – links the place to a verified charity
        })
    log.info("prepare_results: %d elements -> %d unique places", len(elements), len(results))
    return sorted(results, key=lambda x: x["distance"])


def log_unknown(location, text):
    """Step 4: remember what wasn't found - this is how the keyword list grows."""
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M}\t{location}\t{text}\n")
