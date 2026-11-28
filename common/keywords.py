"""All words the bot reacts to – one table for every category, German + English.

The same keywords are used for people looking for help ("ich suche einen Schlafplatz", "I need food")
and for providers picking what they offer ("bett", "food").
The German keywords in scrape/categories.yaml (the team's list) are included automatically –
add words there or in WORDS below.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scrape"))
from categories import CATEGORIES as SEARCH_CATEGORIES  # noqa: E402

# Short answers (compared with the whole message, lowercased)
GREETINGS = {"hi", "hallo", "hello", "hey", "servus", "moin", "start", "/start", "help", "hilfe", "?"}
CANCEL = {"abbrechen", "cancel", "stop", "nein", "no"}
YES = {"ja", "yes", "j", "y"}
POST = {"angebot", "angebot melden", "melden", "offer", "post offer"}

# search category (key in scrape/categories.yaml) -> German name, provider category, extra words (any language)
CATEGORIES = {
    "Place to sleep": {
        "de": "Schlafplatz", "provider": "bed",
        "words": ["betten", "schlafplätze", "pennen", "sleep", "bed", "beds", "shelter", "homeless", "overnight"],
    },
    "Food": {
        "de": "Essen", "provider": "food",
        "words": ["suppe", "food", "hungry", "eat", "meal", "soup", "breakfast", "lunch", "dinner"],
    },
    # Before Clothing/Showers so "wash clothes" / "wäsche waschen" wins the tie
    "Laundry": {"de": "Waschsalon", "words": ["laundry", "laundromat", "washing machine", "wash clothes"]},
    "Clothing": {
        "de": "Kleidung", "provider": "clothes",
        "words": ["jacken", "clothes", "clothing", "jacket", "coat", "shoes", "sleeping bag", "blanket"],
    },
    "Showers": {
        "de": "Duschen", "provider": "hygiene",
        "words": ["shower", "showers", "wash", "hygiene"],
    },
    "Toilets": {"de": "Toiletten", "words": ["toilet", "toilets", "restroom", "bathroom"]},
    "Drinking water": {"de": "Trinkwasser", "words": ["water", "thirsty", "drink"]},
    "Vet": {"de": "Tierarzt", "words": ["vet", "dog", "cat", "pet"]},
    # Before Doctor so "zahnarzt" / "krankenhaus" win the tie against "arzt" / "krank"
    "Dentist": {"de": "Zahnarzt", "provider": "medical", "words": ["dentist", "tooth", "teeth", "toothache"]},
    "Hospital": {
        "de": "Krankenhaus", "provider": "medical",
        "words": ["hospital", "emergency room", "ambulance"],
    },
    "Doctor": {
        "de": "Arzt", "provider": "medical",
        "words": ["doctor", "sick", "ill", "injured", "hurt", "pain", "medical"],
    },
    "Pharmacy": {
        "de": "Apotheke", "provider": "medical",
        "words": ["pharmacy", "medicine", "medication", "pills"],
    },
    # Before Counselling so "sozialhilfe" wins the tie against "hilfe"
    "Job centre/Social office": {
        "de": "Jobcenter/Amt",
        "words": ["job centre", "job center", "jobcentre", "benefits", "welfare", "unemployed", "social office"],
    },
    "Counselling": {
        "de": "Beratung",
        "words": ["advice", "counselling", "counseling", "lawyer", "legal", "debt", "addiction"],
    },
    "Internet/Power": {"de": "Internet/Strom", "words": ["wifi", "internet", "charge", "charging", "power", "socket"]},
    "Police/Emergency": {
        "de": "Polizei/Notfall",
        "words": ["police", "violence", "threatened", "danger", "emergency"],
    },
}

# Provider categories (what providers post offers for). "other" has no search category.
PROVIDER_CATEGORIES = ["bed", "food", "clothes", "hygiene", "medical", "other"]
OTHER_WORDS = {"sonstiges", "anderes", "other"}

# English filler words, removed before the free-text map search (search.py has the German ones)
STOP_WORDS_EN = {"need", "looking", "for", "the", "where", "can", "find", "some", "please", "near", "free",
                 "help", "and", "with", "tonight", "today", "any", "there", "get", "want", "place", "am"}


def keywords(category: str) -> list[str]:
    """All words for a search category: the team's German keywords + the extra words above."""
    german = SEARCH_CATEGORIES.get(category, {}).get("keywords", [])
    return german + CATEGORIES.get(category, {}).get("words", [])


def _matches(word: str, text: str) -> bool:
    """Whole word, allowing common endings ("bett" -> "betten"), so "bed" doesn't match "bedroht"."""
    return re.search(rf"\b{re.escape(word)}(e|en|er|es|n|s)?\b", text) is not None


def category_of(text: str) -> str | None:
    """Free text -> search category (most matching words wins; on a tie the first listed)."""
    text = text.lower()
    hits = {cat: sum(_matches(w, text) for w in keywords(cat)) for cat in CATEGORIES}
    best = max(hits, key=hits.get)
    return best if hits[best] else None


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
