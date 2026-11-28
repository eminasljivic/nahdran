"""All categories and words the bot reacts to – one table, German + English.

Used for people looking for help ("ich suche einen Schlafplatz", "I need food"),
for providers picking what they offer ("bett", "food") and by the map search in scrape/search.py.
"""
import re

# Short answers (compared with the whole message, lowercased)
GREETINGS = {"hi", "hallo", "hello", "hey", "servus", "moin", "start", "/start", "help", "hilfe", "?"}
CANCEL = {"abbrechen", "cancel", "stop", "nein", "no"}
YES = {"ja", "yes", "j", "y"}
POST = {"angebot", "angebot melden", "melden", "offer", "post offer"}

# ---------------------------------------------------------------------------
# Categories – used by the map search (scrape/search.py) and by the bots.
#   de:       German display name
#   provider: provider category for offers (bed, food, …), if any
#   keywords: what people write, German + English (whole words, common endings allowed)
#   tags:     OpenStreetMap tags where such places are mapped
# On a tie the category listed first wins. Extend freely; nothing else needs to change.
# ---------------------------------------------------------------------------
CATEGORIES = {
    "Food": {
        "de": "Essen", "provider": "food",
        "keywords": ["essen", "hunger", "tafel", "suppenküche", "lebensmittel", "mahlzeit", "foodsharing",
                     "frühstück", "mittagessen", "suppe", "food", "hungry", "eat", "meal", "soup",
                     "breakfast", "lunch", "dinner"],
        "tags": ['["social_facility"="food_bank"]', '["social_facility"="soup_kitchen"]',
                 '["amenity"="food_sharing"]'],
    },
    "Place to sleep": {
        "de": "Schlafplatz", "provider": "bed",
        "keywords": ["schlafen", "schlafplatz", "übernachtung", "notunterkunft", "bett", "obdach",
                     "wohnungslos", "obdachlos", "unterkunft", "betten", "schlafplätze", "pennen", "sleep",
                     "bed", "beds", "shelter", "homeless", "overnight"],
        "tags": ['["social_facility"="shelter"]'],
    },
    "Clothing": {
        "de": "Kleidung", "provider": "clothes",
        "keywords": ["kleidung", "kleider", "jacke", "schuhe", "kleiderkammer", "schlafsack", "decke",
                     "jacken", "clothes", "clothing", "jacket", "coat", "shoes", "sleeping bag", "blanket"],
        "tags": ['["social_facility"="clothing_bank"]', '["amenity"="give_box"]'],
    },
    "Showers": {
        "de": "Duschen", "provider": "hygiene",
        "keywords": ["dusche", "duschen", "waschen", "hygiene", "shower", "showers", "wash"],
        "tags": ['["amenity"="shower"]'],
    },
    "Toilets": {
        "de": "Toiletten",
        "keywords": ["toilette", "klo", "wc", "toilet", "toilets", "restroom", "bathroom"],
        "tags": ['["amenity"="toilets"]'],
    },
    "Drinking water": {
        "de": "Trinkwasser",
        "keywords": ["wasser", "trinkwasser", "durst", "trinken", "water", "thirsty", "drink"],
        "tags": ['["amenity"="drinking_water"]'],
    },
    "Vet": {
        "de": "Tierarzt",
        "keywords": ["tierarzt", "hund", "katze", "haustier", "vet", "dog", "cat", "pet"],
        "tags": ['["amenity"="veterinary"]'],
    },
    "Doctor": {
        "de": "Arzt", "provider": "medical",
        "keywords": ["arzt", "ärztin", "krank", "medizin", "verletzt", "schmerzen", "praxis", "doctor",
                     "sick", "ill", "injured", "hurt", "pain", "medical"],
        "tags": ['["amenity"="doctors"]', '["amenity"="clinic"]', '["healthcare"="doctor"]'],
    },
    "Pharmacy": {
        "de": "Apotheke", "provider": "medical",
        "keywords": ["apotheke", "medikament", "tabletten", "pharmacy", "medicine", "medication", "pills"],
        "tags": ['["amenity"="pharmacy"]'],
    },
    "Counselling": {
        "de": "Beratung",
        "keywords": ["beratung", "hilfe", "sozialberatung", "anlaufstelle", "rechtsberatung", "anwalt",
                     "recht", "schulden", "schuldnerberatung", "psychisch", "sucht", "advice",
                     "counselling", "counseling", "lawyer", "legal", "debt", "addiction"],
        "tags": ['["social_facility"="outreach"]', '["healthcare"="counselling"]', '["office"="lawyer"]'],
    },
    "Internet/Power": {
        "de": "Internet/Strom",
        "keywords": ["wlan", "internet", "handy laden", "strom", "steckdose", "computer", "wifi", "charge",
                     "charging", "power", "socket"],
        "tags": ['["amenity"="library"]', '["internet_access"="wlan"]["internet_access:fee"="no"]'],
    },
    "Police/Emergency": {
        "de": "Polizei/Notfall",
        "keywords": ["polizei", "gewalt", "bedroht", "angst", "notfall", "police", "violence",
                     "threatened", "danger", "emergency"],
        "tags": ['["amenity"="police"]'],
    },
}

# Provider categories (what providers post offers for). "other" has no search category.
PROVIDER_CATEGORIES = ["bed", "food", "clothes", "hygiene", "medical", "other"]
OTHER_WORDS = {"sonstiges", "anderes", "other"}

# Filler words that don't help in the free-text map search
STOP_WORDS_DE = {"ich", "brauche", "suche", "eine", "einen", "ein", "bitte", "wo",
                 "gibt", "es", "kostenlos", "kostenlose", "kostenlosen", "hilfe", "mit",
                 "für", "in", "der", "die", "das", "nähe", "mir", "mein", "meine", "und",
                 "kann", "zum", "zur", "wer", "hat", "kostenloses",
                 "ist", "sind", "habe", "keine", "kein", "heute", "nacht"}
STOP_WORDS_EN = {"need", "looking", "for", "the", "where", "can", "find", "some", "please", "near", "free",
                 "help", "and", "with", "tonight", "today", "any", "there", "get", "want", "place", "am"}


def keywords(category: str) -> list[str]:
    return CATEGORIES.get(category, {}).get("keywords", [])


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
