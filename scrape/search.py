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

from categories import CATEGORIES, category_of
from open_now import is_open

HEADERS = {"User-Agent": "hilfe-prototyp/0.1"}
LOG_FILE = "unknown_requests.log"
RADIUS_M = 5000  # search radius around the person – the bot shows provider offers in the same radius
log = logging.getLogger("nahdran.search")

# Filters (wheelchair accessible, free, ...) are in filters.yaml / filters.py and applied in
# filtering.conduct_search, because they depend on what the user wrote.


def detect_category(text):
    """Step 1: free text -> known category (or None).
    Same matching as the bots (see categories.py): whole words, so "bed" doesn't match "bedroht".
    On a tie, the category listed first wins."""
    return category_of(text)


OVERPASS_SERVERS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]


class OverpassUnavailable(Exception):
    """All Overpass servers failed or were too slow - the bot tells the user "map busy, try again"."""


SERVER_TIMEOUT = 35  # s per server: the query itself may run 25 s ([timeout:25]) + time to send the answer
TOTAL_TIMEOUT = 60   # s for all servers together - after that the user gets "map busy" instead of waiting
_preferred = [0]     # index of the server that answered last time - tried first next time


def overpass(filters, lat, lon, radius_m):
    parts = "".join(f"nwr{f}(around:{radius_m},{lat},{lon});" for f in filters)
    query = f"[out:json][timeout:25];({parts});out center tags;"

    order = [_preferred[0]] + [i for i in range(len(OVERPASS_SERVERS)) if i != _preferred[0]]
    start = time.perf_counter()
    last_error = None
    for i in order:
        url = OVERPASS_SERVERS[i]
        remaining = TOTAL_TIMEOUT - (time.perf_counter() - start)
        if remaining < 5:
            log.warning("Overpass: no time left for %s", url)
            break
        t0 = time.perf_counter()
        try:
            r = requests.post(url, data={"data": query}, headers=HEADERS, timeout=min(SERVER_TIMEOUT, remaining))
            r.raise_for_status()
            data = r.json()
            # Overpass answers HTTP 200 with a "remark" when the query ran out of time - that's a failure,
            # not "nothing there", so try the next server
            if "runtime error" in data.get("remark", ""):
                raise requests.RequestException(f"Overpass runtime error: {data['remark'][:120]}")
            log.info("Overpass %s: %d elements in %.1fs", url, len(data["elements"]), time.perf_counter() - t0)
            _preferred[0] = i
            return data["elements"]
        except (requests.RequestException, ValueError) as e:  # ValueError: answer wasn't JSON
            log.warning("Overpass %s failed after %.1fs: %r", url, time.perf_counter() - t0, e)
            last_error = e   # this server failed -> try the next one
    raise OverpassUnavailable(f"no Overpass server answered within {TOTAL_TIMEOUT}s (last error: {last_error!r})")


def search_category(category, lat, lon, radius_m=RADIUS_M):
    log.info("Category search: %r", category)
    return overpass(CATEGORIES[category]["tags"], lat, lon, radius_m)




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
            "open_now": is_open(t.get("opening_hours")),  # True / False / None (no or unreadable hours)
            "wheelchair": t.get("wheelchair"),
            "fee": t.get("fee"),
            # Free text, often eligibility rules ("nur für Frauen", "Ausweis erforderlich")
            "info": t.get("description") or t.get("note"),
            "distance": distance_km(lat, lon, e_lat, e_lon),
            "maps": f"https://www.openstreetmap.org/?mlat={e_lat}&mlon={e_lon}#map=18/{e_lat}/{e_lon}",
            "osm": f"{e['type']}/{e['id']}",  # e.g. "node/123" – links the place to a verified charity
        })
    # Open now first, then unknown hours, then closed - each group sorted by distance
    rank = {True: 0, None: 1, False: 2}
    log.info("prepare_results: %d elements -> %d unique places", len(elements), len(results))
    return sorted(results, key=lambda x: (rank[x["open_now"]], x["distance"]))

def log_unknown(location, text):
    """Step 4: remember what wasn't found - this is how the keyword list grows."""
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M}\t{location}\t{text}\n")
