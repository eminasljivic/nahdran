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
from filtering import conduct_search, format_results, location_to_coordinates  # noqa: E402, F401 (bot.py imports format_results from here)
from search import HEADERS  # noqa: E402

# Errors that mean "map server busy / unreachable" (not a bug)
MAP_BUSY = (requests.Timeout, requests.ConnectionError) + (
    (search.OverpassUnavailable,) if hasattr(search, "OverpassUnavailable") else ())
BUSY_STATUS = {429, 502, 503, 504}

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root -> ../common
from common.keywords import category_of  # noqa: E402


def run_search(need: str, location, T):
    """Search around a location. Blocking (HTTP) – call it in a thread.

    location: postcode/address string, or (lat, lon) from a shared location.
    Returns (status, results, category, where, coords) with status one of
    "ok", "unknown_place", "map_busy", "search_failed".
    """
    category = category_of(need)  # German + English; None -> conduct_search tries the German keywords
    coords = None
    try:
        if isinstance(location, str):
            location = location.strip()
        results, category, coords = conduct_search(location, need, category)
        if coords is None:
            return "unknown_place", [], category, "", None
        where = T["near_you"] if isinstance(location, tuple) else T["near_place"].format(place=location)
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

    return "ok", results, category, where, coords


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
