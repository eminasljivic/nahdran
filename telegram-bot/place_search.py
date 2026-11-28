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
from filtering import location_to_coordinates, search_terms  # noqa: E402
from search import HEADERS, RADIUS_M, log_unknown, prepare_results, search_category, search_free_text  # noqa: E402

# Errors that mean "map server busy / unreachable" (not a bug)
MAP_BUSY = (requests.Timeout, requests.ConnectionError) + (
    (search.OverpassUnavailable,) if hasattr(search, "OverpassUnavailable") else ())
BUSY_STATUS = {429, 502, 503, 504}
RADIUS_KM = RADIUS_M / 1000  # provider offers are shown in the same radius as the map results
FEW_RESULTS = 3  # with this many category hits or fewer, also run the free-text search

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root -> ../common
from common.keywords import STOP_WORDS_EN, category_of  # noqa: E402

log = logging.getLogger("nahdran.bot.search")


def search_around(lat, lon, category, text):
    """Radius search around coordinates, sorted by distance."""
    t0 = time.perf_counter()
    elements = search_category(category, lat, lon) if category else []
    log.info("search_around: category %r -> %d elements in %.2fs", category, len(elements), time.perf_counter() - t0)
    if len(elements) <= FEW_RESULTS:
        terms = search_terms(text)
        log.info("search_around: only %d category hits (<= %d) -> also free-text search for %r",
                 len(elements), FEW_RESULTS, terms)
        t1 = time.perf_counter()
        free = search_free_text(terms, lat, lon)
        log.info("search_around: free-text -> %d elements in %.2fs", len(free), time.perf_counter() - t1)
        elements = elements + free  # duplicates removed below
    results = prepare_results(elements, lat, lon)
    log.info("search_around: %d results, total %.2fs", len(results), time.perf_counter() - t0)
    return results


def run_search(need: str, location, T):
    """Search around a location. Blocking (HTTP) – call it in a thread.

    location: postcode/address string, or (lat, lon) from a shared location.
    Returns (status, results, category, where, coords) with status one of
    "ok", "unknown_place", "map_busy", "search_failed".
    """
    t0 = time.perf_counter()
    category = category_of(need)
    text = " ".join(w for w in need.split() if w.lower() not in STOP_WORDS_EN)  # for the free-text search
    log.info("run_search: need=%r -> category=%r, free text=%r, location=%r", need, category, text, location)
    coords = None
    try:
        if isinstance(location, tuple):
            coords, where = location, T["near_you"]
        else:
            location = location.strip()
            coords = location_to_coordinates(location)
            if coords is None:
                log.info("run_search: unknown place %r (%.2fs)", location, time.perf_counter() - t0)
                return "unknown_place", [], category, "", None
            where = T["near_place"].format(place=location)
        results = search_around(*coords, category, text)
    except MAP_BUSY as e:
        log.warning("run_search: map busy after %.2fs: %r", time.perf_counter() - t0, e)
        return "map_busy", [], category, "", coords
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code in BUSY_STATUS:
            log.warning("run_search: map busy (HTTP %s) after %.2fs", e.response.status_code, time.perf_counter() - t0)
            return "map_busy", [], category, "", coords
        log.exception("run_search: search failed after %.2fs", time.perf_counter() - t0)
        return "search_failed", [], category, "", coords
    except Exception as e:
        log.exception("run_search: search failed after %.2fs", time.perf_counter() - t0)
        return "search_failed", [], category, "", coords

    if not results:
        log_unknown(str(location), need)
    log.info("run_search: ok, %d results, total %.2fs", len(results), time.perf_counter() - t0)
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
