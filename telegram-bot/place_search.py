"""Map search for the bot: wraps the team's OpenStreetMap search in scrape/ and formats the results.

Always a radius search around coordinates: a postcode or address is first turned into
coordinates (Nominatim), a shared Telegram location already is coordinates.
"""
import re
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scrape"))
# Only the basic building blocks of the team's search are used, so changes there don't break the bot.
import search  # noqa: E402
from filtering import location_to_coordinates, search_terms  # noqa: E402
from search import (HEADERS, detect_category, log_unknown, prepare_results,  # noqa: E402
                    search_category, search_free_text)

# Errors that mean "map server busy / unreachable" (not a bug)
MAP_BUSY = (requests.Timeout, requests.ConnectionError) + (
    (search.OverpassUnavailable,) if hasattr(search, "OverpassUnavailable") else ())
BUSY_STATUS = {429, 502, 503, 504}
FEW_RESULTS = 3  # with this many category hits or fewer, also run the free-text search

from keywords import SEARCH_KEYWORDS_EN, STOP_WORDS_EN  # noqa: E402


def category_of(need: str) -> str | None:
    """Free text -> search category: German keywords via search.py, then English ones."""
    category = detect_category(need)
    if category:
        return category
    text = need.lower()
    hits = {cat: sum(1 for w in words if re.search(rf"\b{re.escape(w)}\b", text))
            for cat, words in SEARCH_KEYWORDS_EN.items()}
    best = max(hits, key=hits.get)
    return best if hits[best] else None


def search_around(lat, lon, category, text):
    """Radius search around coordinates, sorted by distance."""
    elements = search_category(category, lat, lon) if category else []
    if len(elements) <= FEW_RESULTS:
        elements = elements + search_free_text(search_terms(text), lat, lon)  # duplicates removed below
    return prepare_results(elements, lat, lon)


def run_search(need: str, location, T):
    """Search around a location. Blocking (HTTP) – call it in a thread.

    location: postcode/address string, or (lat, lon) from a shared location.
    Returns (status, results, category, where, coords) with status one of
    "ok", "unknown_place", "map_busy", "search_failed".
    """
    category = category_of(need)
    text = " ".join(w for w in need.split() if w.lower() not in STOP_WORDS_EN)  # for the free-text search
    coords = None
    try:
        if isinstance(location, tuple):
            coords, where = location, T["near_you"]
        else:
            location = location.strip()
            coords = location_to_coordinates(location)
            if coords is None:
                return "unknown_place", [], category, "", None
            where = T["near_place"].format(place=location)
        results = search_around(*coords, category, text)
    except MAP_BUSY:
        return "map_busy", [], category, "", coords
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code in BUSY_STATUS:
            return "map_busy", [], category, "", coords
        print("Search error:", repr(e))
        return "search_failed", [], category, "", coords
    except Exception as e:
        print("Search error:", repr(e))
        return "search_failed", [], category, "", coords

    if not results:
        log_unknown(str(location), need)
    return "ok", results, category, where, coords


def format_results(results, title, where, T, linked_offers=None, count=3) -> str:
    """linked_offers: {osm_ref: [offer lines]} of verified charities linked to these places."""
    linked_offers = linked_offers or {}
    lines = [T["results_title"].format(title=title, where=where)]
    for i, r in enumerate(results[:count], 1):
        name = T["unnamed"] if r["name"] == "Unnamed" else r["name"]
        distance = f"  ({r['distance']:.1f} km)" if r["distance"] is not None else ""
        lines.append(f"*{i}. {name}*{distance}")
        if r["address"]:
            lines.append(f"📍 {r['address']}")
        if r["hours"]:
            lines.append(f"🕖 {r['hours']}")
        if r["phone"]:
            lines.append(f"📞 {r['phone']}")
        for offer in linked_offers.get(r.get("osm"), []):
            lines.append(f"*{offer}*")
        lines.append(f"🗺️ {r['maps']}\n")
    lines.append(T["call_ahead"])
    return "\n".join(lines)


# ---------- provider locations ----------

OSM_REF = re.compile(r"\b(node|way|relation)[/ ](\d+)", re.I)


def resolve_provider_place(text: str):
    """Where a provider is. Blocking (HTTP) – call it in a thread.

    text: OpenStreetMap link / "node/123" (verified charities), or a postcode / address.
    Returns (lat, lon, osm_ref or None, label) or None if not found.
    """
    m = OSM_REF.search(text)
    if m:
        kind, osm_id = m.group(1).lower(), m.group(2)
        r = requests.get(
            "https://nominatim.openstreetmap.org/lookup",
            params={"osm_ids": f"{kind[0].upper()}{osm_id}", "format": "jsonv2"},
            headers=HEADERS, timeout=10,
        )
        r.raise_for_status()
        data = r.json()
        if not data:
            return None
        place = data[0]
        label = place.get("name") or place.get("display_name", "").split(",")[0]
        return float(place["lat"]), float(place["lon"]), f"{kind}/{osm_id}", label

    coords = location_to_coordinates(text.strip())
    return (*coords, None, text.strip()) if coords else None
