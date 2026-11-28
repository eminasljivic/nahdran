"""Offers from providers (verified charities + private people), stored in SQLite (offers/nahdran.db).

Usage (with the repo root on sys.path):
    import offers
    offers.save_offer(...); offers.live_offers(...)
"""
from .store import (  # noqa: F401
    DB, MAX_AGE_H, connect, count_private, distance_km, get_provider, live_offers, offers_at_osm,
    providers_without_info, register_provider, save_offer, set_last_category, set_location, set_osm_info,
)
