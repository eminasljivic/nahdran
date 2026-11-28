"""

Flow:
  1. Match the user's free text to a known category (keyword list)
  2. Postcode/address -> coordinates (Nominatim)
  3a. Known category -> targeted search via OSM tags
  3b. Unknown term   -> general search: term in name/description
  4. Nothing found   -> the term is logged (to extend the keyword list)
"""

import math
import re
import time
from datetime import datetime

import requests

HEADERS = {"User-Agent": "hilfe-prototyp/0.1"}
LOG_FILE = "unknown_requests.log"
COUNTRY_ISO = "DE"
country_iso="DE"

# ---------------------------------------------------------------------------
# Categories: keywords (what users write) -> OSM tags (where it is mapped)
# The keywords stay German because they are matched against German user input.
# Extend this list freely without touching the rest of the code.
# ---------------------------------------------------------------------------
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
    """free text -> known category (or None).
    On a tie, the category listed first wins."""

    text = text.lower()
    hits = {}
    for name, cat in CATEGORIES.items():
        score = sum(1 for w in cat["keywords"] if re.search(rf"\b{re.escape(w)}", text))
        if score:
            hits[name] = score
    return max(hits, key=hits.get) if hits else None


# Public Overpass servers, tried in this order. The main one is often overloaded.
OVERPASS_SERVERS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
RETRY_STATUS = {429, 502, 503, 504}  # "busy"/"overloaded" - worth trying another server
HTTP_TIMEOUT = 30  # a bit more than the [timeout:25] inside the query


class OverpassUnavailable(Exception):
    """All Overpass servers failed or were too busy."""


def overpass_request(query):
    """Send a query to Overpass; if a server is busy or unreachable, try the next one.
    A timeout means the query itself is too heavy, so other servers won't do better:
    give up right away instead of waiting on every server."""
    last_error = None
    for i, url in enumerate(OVERPASS_SERVERS):
        if i:
            time.sleep(2)  # short pause before trying the next server
        try:
            r = requests.post(url, data={"data": query}, headers=HEADERS, timeout=HTTP_TIMEOUT)
        except requests.Timeout as e:
            raise OverpassUnavailable(f"Overpass timed out on {url}") from e
        except requests.ConnectionError as e:
            last_error = e
            continue
        if r.status_code in RETRY_STATUS:
            last_error = f"{r.status_code} from {url}"
            continue
        r.raise_for_status()  # other errors (e.g. 400 = broken query) are real bugs
        return r.json()["elements"]
    raise OverpassUnavailable(f"All Overpass servers failed, last error: {last_error}")


def overpass_coords(filters, lat, lon, radius_m):
    parts = "".join(f"nwr{f}(around:{radius_m},{lat},{lon});" for f in filters)
    query = f"[out:json][timeout:25];({parts});out center tags;"
    return overpass_request(query)

def overpass_postcode(filters, postcode):
    # Find the postcode boundary inside Germany first (fast, uses the tag index),
    # then search only inside that small area - never across the whole country.
    parts = "".join(f"nwr{f}(area.plz);" for f in filters)
    query = (f"[out:json][timeout:25];"
        f'area["ISO3166-1"="{COUNTRY_ISO}"][boundary=administrative]->.country;'
        f'rel["boundary"="postal_code"]["postal_code"="{postcode}"](area.country);'
        f"map_to_area->.plz;"
        f"({parts});"
        f"out center tags;")
    return overpass_request(query)

def search_category_coords(category, lat, lon, radius_m=5000):
    return overpass_coords(CATEGORIES[category]["tags"], lat, lon, radius_m)

def search_category_postcode(category, postcode):
    return overpass_postcode(CATEGORIES[category]["tags"], postcode)

def search_free_text_coords(words, lat, lon, radius_m=5000):
    """general search - term anywhere in name or description.
    Finds e.g. 'Schuldnerberatung', 'Frauenhaus', 'Kältebus', 'Repair Café' ..."""
    filters = []
    for w in words:
        w = re.escape(w)
        filters.append(f'["name"~"{w}",i]')
        filters.append(f'["description"~"{w}",i]')
    return overpass_coords(filters, lat, lon, radius_m) if filters else []

def search_free_text_postcode(words, postcode):
    """general search - term anywhere in name or description.
    Finds e.g. 'Schuldnerberatung', 'Frauenhaus', 'Kältebus', 'Repair Café' ..."""
    filters = []
    for w in words:
        w = re.escape(w)
        filters.append(f'["name"~"{w}",i]')
        filters.append(f'["description"~"{w}",i]')
    return overpass_postcode(filters, postcode) if filters else []


def distance_km(lat1, lon1, lat2, lon2):
    R = 6371
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def prepare_results(elements, lat=None, lon=None):
    """OSM elements -> result dicts.
    With lat/lon (address search): adds the distance and sorts by it.
    Without (postcode search): distance is None, sorted by name."""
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
            "distance": distance_km(lat, lon, e_lat, e_lon) if lat is not None else None,
            "maps": f"https://www.openstreetmap.org/?mlat={e_lat}&mlon={e_lon}#map=18/{e_lat}/{e_lon}",
        })
    if lat is not None:
        return sorted(results, key=lambda x: x["distance"])
    return sorted(results, key=lambda x: x["name"] == "Unnamed")  # named places first


def log_unknown(location, text):
    """Step 4: remember what wasn't found - this is how the keyword list grows."""
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M}\t{location}\t{text}\n")
