"""Words the bot reacts to, and how categories map onto each other.

Two kinds of categories:
  - provider categories ("bed", "food", …): what organisations post offers for (offers.py)
  - search categories ("Place to sleep", "Food", …): defined in scrape/search.py, used for the map search
"""

# Short answers (compared with the whole message, lowercased)
GREETINGS = {"hi", "hallo", "hello", "hey", "servus", "moin", "start", "/start", "help", "hilfe", "?"}
CANCEL = {"abbrechen", "cancel", "stop", "nein", "no"}
YES = {"ja", "yes", "j", "y"}
POST = {"angebot", "angebot melden", "melden", "offer", "post offer"}

# Provider category -> words a provider can type to pick it (any language)
PROVIDER_CATEGORY_WORDS = {
    "bed": ["bett", "betten", "schlafplatz", "schlafplätze", "schlafen", "übernachtung", "bed", "beds", "sleep"],
    "food": ["essen", "food", "mahlzeit", "suppe", "lebensmittel", "meal"],
    "clothes": ["kleidung", "kleider", "clothes", "clothing", "jacke", "jacken", "schuhe", "jacket", "shoes"],
    "hygiene": ["dusche", "duschen", "hygiene", "shower", "showers", "waschen"],
    "medical": ["medizin", "arzt", "medical", "doctor", "medicine"],
    "other": ["sonstiges", "other", "anderes"],
}

# Search category -> provider category (to show live offers next to the map results)
SEARCH_TO_PROVIDER_CATEGORY = {
    "Place to sleep": "bed", "Food": "food", "Clothing": "clothes", "Showers": "hygiene",
    "Doctor": "medical", "Pharmacy": "medical",
}

# German display names of the search categories (their keys in search.py are English)
SEARCH_CATEGORY_DE = {
    "Food": "Essen", "Place to sleep": "Schlafplatz", "Clothing": "Kleidung", "Showers": "Duschen",
    "Toilets": "Toiletten", "Drinking water": "Trinkwasser", "Vet": "Tierarzt", "Doctor": "Arzt",
    "Pharmacy": "Apotheke", "Counselling": "Beratung", "Internet/Power": "Internet/Strom",
    "Police/Emergency": "Polizei/Notfall",
}

# search.py only knows German keywords -> English ones here.
# Matched as whole words only, so "bed" doesn't match "bedroht".
SEARCH_KEYWORDS_EN = {
    "Food": ["food", "hungry", "hunger", "eat", "meal", "soup", "breakfast", "lunch", "dinner"],
    "Place to sleep": ["sleep", "bed", "shelter", "homeless", "overnight", "place to stay"],
    "Clothing": ["clothes", "clothing", "jacket", "coat", "shoes", "sleeping bag", "blanket"],
    "Showers": ["shower", "showers", "wash", "hygiene"],
    "Toilets": ["toilet", "toilets", "restroom", "bathroom"],
    "Drinking water": ["water", "thirsty", "drink"],
    "Vet": ["vet", "dog", "cat", "pet"],
    "Doctor": ["doctor", "sick", "ill", "injured", "hurt", "pain", "medical"],
    "Pharmacy": ["pharmacy", "medicine", "medication", "pills"],
    "Counselling": ["advice", "counselling", "counseling", "lawyer", "legal", "debt", "addiction"],
    "Internet/Power": ["wifi", "internet", "charge", "charging", "power", "socket"],
    "Police/Emergency": ["police", "violence", "threatened", "danger", "emergency"],
}

# English filler words, removed before the free-text map search (search.py only has German ones)
STOP_WORDS_EN = {"need", "looking", "for", "the", "where", "can", "find", "some", "please", "near", "free",
                 "help", "and", "with", "tonight", "today", "any", "there", "get", "want", "place", "am"}


def provider_category(text: str) -> str | None:
    """'Bett' / 'food' / … -> provider category key, or None."""
    word = text.lower().strip(" .!?")
    for key, words in PROVIDER_CATEGORY_WORDS.items():
        if word in words:
            return key
    return None
