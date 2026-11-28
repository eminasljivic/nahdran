"""All words the bot reacts to, German + English.

Used for people looking for help ("ich suche einen Schlafplatz", "I need food")
and for providers picking what they offer ("bett", "food").
The categories themselves (names, keywords, OpenStreetMap tags) are in scrape/categories.yaml –
the same list the map search in scrape/search.py uses. Add words there.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scrape"))
from categories import CATEGORIES, category_of  # noqa: E402, F401 (category_of is used by the bots)

# Short answers (compared with the whole message, lowercased)
GREETINGS = {"hi", "hallo", "hello", "hey", "servus", "moin", "start", "/start", "help", "hilfe", "?"}
CANCEL = {"abbrechen", "cancel", "stop", "nein", "no"}
YES = {"ja", "yes", "j", "y"}
POST = {"angebot", "angebot melden", "melden", "offer", "post offer"}

# Provider categories (what providers post offers for). "other" has no search category.
PROVIDER_CATEGORIES = ["bed", "food", "clothes", "hygiene", "medical", "other"]
OTHER_WORDS = {"sonstiges", "anderes", "other"}


def provider_category_of(category: str | None) -> str | None:
    """Search category -> provider category (to show offers next to map results)."""
    return CATEGORIES.get(category or "", {}).get("provider")


def provider_category(text: str) -> str | None:
    """What a provider typed ('Bett', 'food', 'sonstiges', …) -> provider category, or None."""
    if text.lower().strip(" .!?") in OTHER_WORDS:
        return "other"
    return provider_category_of(category_of(text))


def display_name(category: str, lang: str) -> str:
    return CATEGORIES.get(category, {}).get("de", category) if lang == "de" else category
