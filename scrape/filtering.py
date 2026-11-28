import re
import sys

import requests

from search import (
    HEADERS, STOP_WORDS,
    detect_category,
    search_category_coords, search_category_postcode,
    search_free_text_coords, search_free_text_postcode,
    prepare_results, log_unknown, OverpassUnavailable,
)

additional_free_search_threshold = 3

def search_terms(text):
    """For the general search: keep only meaningful words."""
    words = re.findall(r"[a-zäöüßéè]+", text.lower())
    return [w for w in words if w not in STOP_WORDS and len(w) > 2]

_coordinates_cache = {}

def is_postcode(location):
    """True if the input is a 5-digit German postcode (PLZ)."""
    return re.fullmatch(r"\d{5}", location.strip()) is not None


def location_to_coordinates(location):
    """Address -> (lat, lon) via Nominatim, or None."""
    location = location.strip()
    if location in _coordinates_cache:
        return _coordinates_cache[location]

    params = {"countrycodes": "de", "format": "json", "limit": 1}
    if is_postcode(location):
        params["postalcode"] = location
    else:
        params["q"] = location

    r = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params=params, headers=HEADERS, timeout=10,
    )
    r.raise_for_status()
    data = r.json()
    coords = (float(data[0]["lat"]), float(data[0]["lon"])) if data else None
    _coordinates_cache[location] = coords
    return coords


def as_whatsapp_text(results, title, location, count=3):
    where = f"in {location}" if is_postcode(location) else f"near {location}"
    if not results:
        return (f"Sorry, I couldn't find anything for '{title}' {where}.\n"
                "Would you like to see private helpers? Reply with *YES*.")
    lines = [f"*{title}* {where}:\n"]

    for i, e in enumerate(results[:count], 1):
        distance = f"  ({e['distance']:.1f} km)" if e["distance"] is not None else ""
        lines.append(f"*{i}. {e['name']}*{distance}")
        if e["address"]:
            lines.append(f"📍 {e['address']}")
        if e["hours"]:
            lines.append(f"🕖 {e['hours']}")
        if e["phone"]:
            lines.append(f"📞 {e['phone']}")
        lines.append(f"🗺️ {e['maps']}\n")
    lines.append("Please call ahead to check whether there is still space.")
    return "\n".join(lines)


def search_by_postcode(postcode, category, text):
    """Everything inside the postcode area."""
    elements = search_category_postcode(category, postcode) if category else []
    if len(elements) <= additional_free_search_threshold:
        # Few category hits: add free-text hits (duplicates are removed in prepare_results)
        elements = elements + search_free_text_postcode(search_terms(text), postcode)
    return prepare_results(elements)


def search_by_address(lat, lon, category, text):
    """Everything within the radius around the address, sorted by distance."""
    elements = search_category_coords(category, lat, lon) if category else []
    if len(elements) <= additional_free_search_threshold:
        # Few category hits: add free-text hits (duplicates are removed in prepare_results)
        elements = elements + search_free_text_coords(search_terms(text), lat, lon)
    return prepare_results(elements, lat, lon)


def search(location, text):
    """location: 5-digit postcode (e.g. "10115") or address (e.g. "Alexanderplatz, Berlin")."""
    location = location.strip()
    category = detect_category(text)
    title = category or text
    results = []

    try:
        if is_postcode(location):
            results = search_by_postcode(location, category, text)

        if not results:
            coords = location_to_coordinates(location)
            if coords is None:
                return f"Sorry, I couldn't find the address '{location}'."
            results = search_by_address(*coords, category, text)
    except OverpassUnavailable:
        return "Sorry, the map service is busy right now. Please try again in a few minutes."

    if not results:
        log_unknown(location, text)
    return as_whatsapp_text(results, title, location)


if __name__ == "__main__":
    location = sys.argv[1] if len(sys.argv) > 1 else "10115"
    text = " ".join(sys.argv[2:]) or "essen"
    print(search(location, text))
