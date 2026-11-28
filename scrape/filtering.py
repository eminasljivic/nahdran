import logging
import re
import sys
import time

import requests

from search import (
    HEADERS, STOP_WORDS,
    detect_category, search_category, search_free_text,
    prepare_results, log_unknown,
)


def search_terms(text):
    """For the general search: keep only meaningful words."""
    words = re.findall(r"[a-zäöüßéè]+", text.lower())
    return [w for w in words if w not in STOP_WORDS and len(w) > 2]


log = logging.getLogger("nahdran.geocode")
_coordinates_cache = {}


def is_postcode(location):
    """True if the input is a 5-digit German postcode (PLZ)."""
    return re.fullmatch(r"\d{5}", location.strip()) is not None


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
    log.info("Geocode %r: HTTP %s after %.2fs -> %s", location, r.status_code, time.perf_counter() - t0, coords)
    _coordinates_cache[location] = coords
    return coords


def as_whatsapp_text(results, title, location, count=3):
    if not results:
        return (f"Sorry, I couldn't find anything for '{title}' near {location}.\n"
                "Would you like to see private helpers? Reply with *YES*.")
    lines = [f"*{title}* near {location}:\n"]

    shown = results[:count]
    for i, e in enumerate(shown, 1):
        lines.append(f"*{i}. {e['name']}*  ({e['distance']:.1f} km)")
        if e["operator"]:
            lines.append(f"🏢 {e['operator']}")
        if e["address"]:
            lines.append(f"📍 {e['address']}")
        if e["hours"]:
            lines.append(f"🕖 {e['hours']}")
        if e["phone"]:
            lines.append(f"📞 {e['phone']}")
        if e["website"]:
            lines.append(f"🌐 {e['website']}")
        if e["fee"] == "no":
            lines.append("💶 free")
        if e["wheelchair"] == "yes":
            lines.append("♿ wheelchair accessible")
        elif e["wheelchair"] == "limited":
            lines.append("♿ partly wheelchair accessible")
        if e["info"]:
            info = e["info"] if len(e["info"]) <= 150 else e["info"][:147] + "..."
            lines.append(f"ℹ️ {info}")
        lines.append(f"🗺️ {e['maps']}\n")
    if any(e["phone"] for e in shown):
        lines.append("Please call ahead to check whether there is still space.")
    return "\n".join(lines)


def search(location, text):
    """location: 5-digit postcode (e.g. "10115") or address (e.g. "Alexanderplatz, Berlin")."""
    coords = location_to_coordinates(location)
    if coords is None:
        if is_postcode(location):
            return f"Sorry, I don't know the postcode {location}."
        return f"Sorry, I couldn't find the address '{location}'."
    lat, lon = coords

    category = detect_category(text)
    elements = search_category(category, lat, lon) if category else []
    title = category or text

    # Known category without hits OR unknown term -> general search
    if not elements:
        elements = search_free_text(search_terms(text), lat, lon)

    results = prepare_results(elements, lat, lon)
    if not results:
        log_unknown(location, text)
    return as_whatsapp_text(results, title, location)


if __name__ == "__main__":
    location = sys.argv[1] if len(sys.argv) > 1 else "10115"
    text = " ".join(sys.argv[2:]) or "essen"
    print(search(location, text))
