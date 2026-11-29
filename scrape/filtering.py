import logging
import re
import sys
import time

import requests

from categories import CATEGORIES, keyword_spans
from filters import apply_filters, filter_spans
from search import HEADERS, OverpassUnavailable, detect_category, log_unknown, prepare_results, search_category
import osm_cache

log = logging.getLogger("nahdran.geocode")
_coordinates_cache = {}


def is_postcode(location):
    """True if the input is a 5-digit German postcode (PLZ)."""
    return re.fullmatch(r"\d{5}", location.strip()) is not None


# Words around a request that belong neither to the place nor to a category ("ich brauche eine ...")
FILLER_WORDS = {
    "ich", "brauche", "suche", "such", "möchte", "will", "hätte", "gern", "gerne", "bitte", "dringend",
    "eine", "einen", "einem", "ein", "der", "die", "das", "den", "dem", "für", "mich", "mir", "mein", "meine",
    "meinen", "meinem", "meiner", "wo", "gibt", "es", "ist", "sind", "kann", "habe", "hab", "und", "oder", "mit",
    "zum", "zur", "heute", "nacht", "jetzt", "in", "im", "bei", "beim", "am", "an", "auf", "nähe", "nahe", "von",
    "vom", "um", "neben", "gegenüber",
    "i", "need", "a", "an", "the", "some", "for", "me", "my", "looking", "want", "please", "where", "is",
    "are", "can", "find", "get", "near", "nearby", "around", "at", "on", "and", "with", "tonight", "today", "now",
}
_TOKEN = re.compile(r"\S+")


def split_location_need(text):
    """
    Words that are category keywords, filter words ("kostenlos") or filler words ("ich brauche eine")
    are the request; the rest is the place. Works with the request at the end or at the start
    ("Dusche in München", "Essen 80331"). Returns (location or None, need or None).
    """
    tokens = list(_TOKEN.finditer(text))
    spans = keyword_spans(text) + filter_spans(text)

    def is_need(tok):
        word = tok.group().lower().strip(".,;:!?")
        return word in FILLER_WORDS or any(s < tok.end() and e > tok.start() for s, e in spans)

    flags = [is_need(t) for t in tokens]
    if not any(f and t.group().lower().strip(".,;:!?") not in FILLER_WORDS for f, t in zip(flags, tokens)):
        return None, None                         # no keyword at all -> can't tell what is the request
    tail = len(tokens)
    while tail > 0 and flags[tail - 1]:
        tail -= 1
    head = 0
    while head < len(tokens) and flags[head]:
        head += 1
    if tail < len(tokens):                        # request at the end: "<place> <need>"
        place, need = tokens[:tail], tokens[tail:]
    else:                                         # request at the start: "<need> <place>"
        place, need = tokens[head:], tokens[:head]
    # filler words at the edges of the place ("in München") don't belong to it
    while place and place[0].group().lower().strip(".,;:!?") in FILLER_WORDS:
        place = place[1:]
    while place and place[-1].group().lower().strip(".,;:!?") in FILLER_WORDS:
        place = place[:-1]
    # A request word inside the "place" ("ich suche ESSEN für meinen hund") -> it's all request, no place
    if any(is_need(t) and t.group().lower().strip(".,;:!?") not in FILLER_WORDS for t in place):
        return None, text
    location = text[place[0].start():place[-1].end()].strip(" ,") if place else None
    need_text = " ".join(t.group() for t in need) or None
    return location, need_text


def location_to_coordinates(location):
    """Postcode or address -> (lat, lon) via Nominatim, or None."""
    location = location.strip()
    if location in _coordinates_cache:
        log.info("Geocode %r: cache hit -> %s", location, _coordinates_cache[location])
        return _coordinates_cache[location]

    params = {"countrycodes": "de", "format": "json", "limit": 1}
    if is_postcode(location):
        params["postalcode"] = location
    else:
        params["q"] = location

    t0 = time.perf_counter()
    log.info("Geocode %r: asking Nominatim", location)
    r = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params=params, headers=HEADERS, timeout=10,
    )
    r.raise_for_status()
    data = r.json()
    coords = (float(data[0]["lat"]), float(data[0]["lon"])) if data else None
    log.info("Geocode %r: HTTP %s after %.2fs -> %s %s", location, r.status_code, time.perf_counter() - t0,
             coords, data[0].get("display_name", "") if data else "(not found)")
    _coordinates_cache[location] = coords
    return coords


OSM_CACHE_TTL = 24 * 3600  # seconds; OSM places rarely change


def cached_category_search(category, coords):
    """search_category with a persistent cache of the raw OSM elements.

    Key: category (not the free text) + coordinates rounded to ~100 m, so different wordings
    and nearby users share an entry. If Overpass is down, an expired entry is used instead.
    """
    lat, lon = coords
    key = f"overpass:{category}:{lat:.3f},{lon:.3f}"
    elements = osm_cache.get(key)
    if elements is not osm_cache.MISS:
        log.info("OSM cache hit %s (%d elements)", key, len(elements))
        return elements
    try:
        elements = search_category(category, lat, lon)
    except requests.RequestException:
        elements = osm_cache.get(key, allow_stale=True)
        if elements is osm_cache.MISS:
            raise
        log.warning("Overpass unavailable, using stale cache entry %s", key)
        return elements
    osm_cache.put(key, elements, OSM_CACHE_TTL)
    return elements


def conduct_search(location, text, category=None):
    if category is None:
        category = detect_category(text)
    coords = location if isinstance(location, tuple) else location_to_coordinates(location)
    if coords is None:
        return [], category, None

    elements = cached_category_search(category, *coords) if category else []
    # "kostenlos", "rollstuhlgerecht", ... in the message -> only matching places (filters.yaml).
    # Filtered before prepare_results, so "everything filtered out" counts as nothing found.
    elements = apply_filters(elements, text)
    results = prepare_results(elements, *coords)  # open now first, then by distance
    if not results:
        log_unknown(str(location), text)
    return results, category, coords


# German default texts (the command line uses these). The Telegram bot passes its own texts
# from telegram-bot/texts.py (German, or English for English phones); missing keys fall back to these.
RESULT_TEXTS = {
    "near_place": "in der Nähe von {place}",
    "map_busy": "⚠️ Der Kartendienst ist überlastet. Versuch es bitte gleich nochmal.",
    "nothing_found": "Leider habe ich {where} nichts zu „{title}“ gefunden.\n"
                     "Möchtest du private Helfer sehen? Antworte mit *JA*.",
    "unknown_postcode": "Die PLZ {place} kenne ich leider nicht.",
    "unknown_address": "Die Adresse „{place}“ habe ich leider nicht gefunden.",
    "unnamed": "Ohne Namen",
    "open_now": "🟢 *jetzt geöffnet*",
    "fee_free": "💶 kostenlos",
    "wheelchair": "♿ rollstuhlgerecht",
    "wheelchair_limited": "♿ teilweise rollstuhlgerecht",
    # OSM opening_hours words -> shown text (see readable_hours)
    "hours_words": {
        "mo": "Mo", "tu": "Di", "we": "Mi", "th": "Do", "fr": "Fr", "sa": "Sa", "su": "So",
        "ph": "Feiertage", "sh": "Schulferien", "off": "geschlossen", "closed": "geschlossen",
        "open": "geöffnet", "24/7": "rund um die Uhr",
        "sunrise": "Sonnenaufgang", "sunset": "Sonnenuntergang",
        "jan": "Jan", "feb": "Feb", "mar": "Mär", "apr": "Apr", "may": "Mai", "jun": "Jun",
        "jul": "Jul", "aug": "Aug", "sep": "Sep", "oct": "Okt", "nov": "Nov", "dec": "Dez",
    },
}
INFO_MAX = 150  # longer descriptions are cut off

_HOURS_WORD = re.compile(r"24/7|\b[a-z]+\b", re.I)


def readable_hours(value, words):
    """'Th,Fr 09:30-14:00; PH off' -> 'Do, Fr 09:30-14:00 · Feiertage geschlossen' (with German words).

    Only the OSM codes are translated; unknown words and "comments in quotes" stay as they are.
    """
    parts = re.split(r'("[^"]*")', value)            # odd parts are quoted comments
    out = []
    for i, part in enumerate(parts):
        if i % 2:
            out.append(part.strip('"'))
            continue
        part = _HOURS_WORD.sub(lambda m: words.get(m.group().lower(), m.group()), part)
        part = re.sub(r",(?=\S)", ", ", part)        # "Do,Fr" -> "Do, Fr"
        part = re.sub(r"\s*(;|\|\|)\s*", " · ", part)  # rule separator
        out.append(part)
    return "".join(out).strip(" ·")


def format_results(results, T=None, linked_offers=None, count=3) -> str:
    """The first `count` results as a chat message (Markdown), with everything we know about each place.

    T: texts (see RESULT_TEXTS).
    linked_offers: {osm_ref: [offer lines]} of verified charities linked to these places (bot only).
    """
    T = {**RESULT_TEXTS, **(T or {})}
    linked_offers = linked_offers or {}
    lines = []
    for i, r in enumerate(results[:count], 1):
        name = T["unnamed"] if r["name"] == "Unnamed" else r["name"]
        distance = f"  ({r['distance']:.1f} km)" if r["distance"] is not None else ""
        lines.append(f"*{i}. {name}*{distance}")
        if r.get("operator"):
            lines.append(f"🏢 {r['operator']}")
        if r["address"]:
            lines.append(f"📍 {r['address']}")
        if r["hours"]:
            hours = readable_hours(r["hours"], T["hours_words"])
            lines.append(f"🕖 {hours}" + (f"  {T['open_now']}" if r.get("open_now") else ""))
        if r["phone"]:
            lines.append(f"📞 {r['phone']}")
        if r.get("website"):
            lines.append(f"🌐 {r['website']}")
        if r.get("fee") == "no":
            lines.append(T["fee_free"])
        if r.get("wheelchair") == "yes":
            lines.append(T["wheelchair"])
        elif r.get("wheelchair") == "limited":
            lines.append(T["wheelchair_limited"])
        if r.get("info"):
            info = r["info"] if len(r["info"]) <= INFO_MAX else r["info"][:INFO_MAX - 3] + "..."
            lines.append(f"ℹ️ {info}")
        for offer in linked_offers.get(r.get("osm"), []):
            lines.append(f"*{offer}*")
        lines.append(f"🗺️ {r['maps']}\n")
    return "\n".join(lines).rstrip()


def search(location, text):
    """location: 5-digit postcode (e.g. "10115") or address (e.g. "Alexanderplatz, Berlin")."""
    try:
        results, category, coords = conduct_search(location, text)
    except (OverpassUnavailable, requests.RequestException):
        return RESULT_TEXTS["map_busy"]
    if coords is None:
        key = "unknown_postcode" if is_postcode(location) else "unknown_address"
        return RESULT_TEXTS[key].format(place=location)
    if not results:
        where = RESULT_TEXTS["near_place"].format(place=location)
        title = CATEGORIES[category]["de"] if category else text
        return RESULT_TEXTS["nothing_found"].format(title=title, where=where)
    return format_results(results)


if __name__ == "__main__":
    # python3 filtering.py Albert-Schweitzer-Straße München bed
    # python3 filtering.py kostenlose Dusche in der Nähe vom Marienplatz
    # python3 filtering.py 80331 essen
    words = " ".join(sys.argv[1:])
    if not words:
        sys.exit("Aufruf: python3 filtering.py <Ort> <was du suchst>   z. B. python3 filtering.py 10115 dusche")
    location, need = split_location_need(words)
    if not location or not need:          # can't tell -> old rule: first word = place, rest = request
        location, _, need = words.partition(" ")
    print(search(location, need or "essen"))
