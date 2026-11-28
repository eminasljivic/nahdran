"""Map search for the bot: wraps the team's OpenStreetMap search in scrape/ and formats the results.

Always a radius search around coordinates: a postcode or address is first turned into
coordinates (Nominatim), a shared Telegram location already is coordinates.
"""
import logging
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scrape"))
# Only the basic building blocks of the team's search are used, so changes there don't break the bot.
import search  # noqa: E402
from filtering import conduct_search, location_to_coordinates  # noqa: E402
from search import HEADERS, RADIUS_M  # noqa: E402

# Errors that mean "map server busy / unreachable" (not a bug)
MAP_BUSY = (requests.Timeout, requests.ConnectionError) + (
    (search.OverpassUnavailable,) if hasattr(search, "OverpassUnavailable") else ())
BUSY_STATUS = {429, 502, 503, 504}
RADIUS_KM = RADIUS_M / 1000  # provider offers are shown in the same radius as the map results

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root -> ../common
from common.keywords import category_of  # noqa: E402

log = logging.getLogger("nahdran.bot.search")


def run_search(need: str, location, T):
    """Search around a location. Blocking (HTTP) – call it in a thread.

    location: postcode/address string, or (lat, lon) from a shared location.
    Returns (status, results, category, where, coords) with status one of
    "ok", "unknown_place", "map_busy", "search_failed".
    """
    t0 = time.perf_counter()
    category = category_of(need)  # German + English; None -> conduct_search tries the German keywords
    log.info("run_search: need=%r -> category=%r, location=%r", need, category, location)
    coords = None
    try:
        if isinstance(location, str):
            location = location.strip()
        results, category, coords = conduct_search(location, need, category)  # also logs unknown requests
        if coords is None:
            log.info("run_search: unknown place %r (%.2fs)", location, time.perf_counter() - t0)
            return "unknown_place", [], category, "", None
        where = T["near_you"] if isinstance(location, tuple) else T["near_place"].format(place=location)
    except MAP_BUSY as e:
        log.warning("run_search: map busy after %.2fs: %r", time.perf_counter() - t0, e)
        return "map_busy", [], category, "", coords
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code in BUSY_STATUS:
            log.warning("run_search: map busy (HTTP %s) after %.2fs", e.response.status_code, time.perf_counter() - t0)
            return "map_busy", [], category, "", coords
        log.exception("run_search: search failed after %.2fs", time.perf_counter() - t0)
        return "search_failed", [], category, "", coords
    except Exception:
        log.exception("run_search: search failed after %.2fs", time.perf_counter() - t0)
        return "search_failed", [], category, "", coords

    log.info("run_search: ok, %d results, total %.2fs", len(results), time.perf_counter() - t0)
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


# ---------- OpenStreetMap details of verified charities ----------

def _address(place: dict) -> str | None:
    a = place.get("address", {})
    street = " ".join(filter(None, [a.get("road"), a.get("house_number")]))
    town = " ".join(filter(None, [a.get("postcode"), a.get("city") or a.get("town") or a.get("village")]))
    return ", ".join(filter(None, [street, town])) or place.get("display_name")


def osm_details(name: str, lat: float, lon: float, osm: str | None = None):
    """Look up a charity on OpenStreetMap (Nominatim – fast, not the busy Overpass server). Blocking.

    osm given ("node/123"): that entry. Otherwise: an entry with this name within ~500 m.
    Returns (osm_ref, {address, hours, phone, website, maps}) or None if not on the map.
    """
    t0 = time.perf_counter()
    params = {"format": "jsonv2", "extratags": 1, "addressdetails": 1}
    if osm:
        kind, osm_id = osm.split("/")
        r = requests.get("https://nominatim.openstreetmap.org/lookup",
                         params={**params, "osm_ids": f"{kind[0].upper()}{osm_id}"}, headers=HEADERS, timeout=10)
    else:
        d = 0.005  # ~500 m
        r = requests.get("https://nominatim.openstreetmap.org/search",
                         params={**params, "q": name, "limit": 1, "bounded": 1,
                                 "viewbox": f"{lon - d},{lat + d},{lon + d},{lat - d}"},
                         headers=HEADERS, timeout=10)
    r.raise_for_status()
    data = r.json()
    log.info("osm_details(%r, osm=%r): %d hits in %.2fs", name, osm, len(data), time.perf_counter() - t0)
    if not data:
        return None
    place, tags = data[0], data[0].get("extratags") or {}
    p_lat, p_lon = place["lat"], place["lon"]
    info = {
        "address": _address(place),
        "hours": tags.get("opening_hours"),
        "phone": tags.get("phone") or tags.get("contact:phone"),
        "website": tags.get("website") or tags.get("contact:website"),
        "maps": f"https://www.openstreetmap.org/?mlat={p_lat}&mlon={p_lon}#map=18/{p_lat}/{p_lon}",
    }
    return f"{place['osm_type']}/{place['osm_id']}", {k: v for k, v in info.items() if v}
