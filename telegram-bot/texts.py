"""Everything the bot says, per language.

The language comes from Telegram (the user's app language, which by default follows the phone).
English for "en…", German for everything else (and when Telegram sends no language). To add a language, copy the "en" block,
translate it and extend language_for().
"""

TEXTS = {
    "de": {
        "cats": {"bed": "🛏 Schlafplätze", "food": "🍲 Essen", "clothes": "👕 Kleidung",
                 "hygiene": "🚿 Hygiene", "medical": "🩺 Medizin", "other": "📦 Sonstiges"},
        # people looking for help
        "welcome": "🤝 NahDran – Hilfe in München\n\n"
                   "Schreib einfach, was du suchst.\n\n"
                   "Notfall: 112",
        "ask_location": "📍 Wo bist du gerade? (PLZ, Adresse oder Standort)",
        "ask_need": "Was suchst du?",
        "cancelled": "Abgebrochen.",
        "unknown_place": "🤔 Diesen Ort kenne ich nicht. Schick deine PLZ oder deinen Standort.",
        # search results
        "near_you": "in deiner Nähe",
        "near_place": "in der Nähe von {place}",
        "nothing_found": "Leider habe ich {where} nichts zu „{title}“ gefunden.\n"
                         "Möchtest du private Helfer sehen? Antworte mit *JA*.",
        "unnamed": "Ohne Namen",
        "open_now": "🟢 *jetzt geöffnet*",
        "fee_free": "💶 kostenlos",
        "wheelchair": "♿ rollstuhlgerecht",
        "wheelchair_limited": "♿ teilweise rollstuhlgerecht",
        "map_busy": "⚠️ Der Kartendienst ist überlastet. Versuch es bitte gleich nochmal.",
        "search_failed": "⚠️ Die Suche hat nicht geklappt. Versuch es bitte gleich nochmal.",
        "verified_now": "*Jetzt frei (✅ verifiziert):*",
        "private_hint": "👤 {n} private Angebote – *JA* zum Anzeigen.",
        "private_hint_1": "👤 1 privates Angebot – *JA* zum Anzeigen.",
        "private_header": "*Private Angebote (👤 nicht geprüft)* – triff dich nur an öffentlichen Orten.",
        "no_offers": "Gerade keine aktuellen Angebote.",
        # offers
        "free": "frei",
        "ago_min": "vor {m} Min.",
        "ago_h": "vor {h} Std.",
        # providers (verified charities: staff code / private people: just "angebot")
        "code_ok": "🔑 Code richtig. Wie heißt deine Einrichtung / Organisation?",
        "registered": "✅ Als verifizierte Einrichtung „{org}“ registriert.\n\n",
        "ask_display_name": "Danke fürs Helfen! 💛 Unter welchem Namen sollen wir dich anzeigen?",
        "private_registered": "✅ Danke, {name}! Deine Angebote erscheinen als privat (👤).\n\n",
        "private_tip": "\nSchreib dazu, wie man dich erreicht.",
        "ask_place_verified": "📍 Wo ist eure Einrichtung? Am besten den openstreetmap.org-Link schicken – "
                              "dann erscheinen eure Angebote direkt in den Suchergebnissen. "
                              "Adresse oder Standort geht auch.",
        "ask_place_private": "📍 Wo bist du ungefähr? (PLZ, Adresse oder Standort – andere sehen nur die Entfernung)",
        "place_linked": "📍 Verknüpft mit OpenStreetMap: {place}\n\n",
        "place_saved": "📍 Ort gespeichert: {place}\n\n",
        "shared_location": "geteilter Standort",
        "unknown_place_provider": "🤔 Nicht gefunden. Schick einen OpenStreetMap-Link, eine Adresse, PLZ oder deinen Standort.",
        "what_offer": "Was bietest du an? (bett, essen, kleidung, dusche, medizin, sonstiges)",
        "unknown_cat": "Bitte eins davon: bett, essen, kleidung, dusche, medizin, sonstiges.",
        "how_much": "{cat}: Wie viel bzw. was genau? („0“ entfernt das Angebot)",
        "saved": "✅ Gespeichert: {cat} – {offer}",
        "removed": "🗑 Angebot „{cat}“ für „{org}“ entfernt.",
    },
    "en": {
        "cats": {"bed": "🛏 Beds", "food": "🍲 Food", "clothes": "👕 Clothes",
                 "hygiene": "🚿 Showers & hygiene", "medical": "🩺 Medical", "other": "📦 Other"},
        # people looking for help
        "welcome": "🤝 NahDran – help in Munich\n\n"
                   "Just write what you need.\n\n"
                   "Emergency: 112",
        "ask_location": "📍 Where are you right now? (postcode, address or location)",
        "ask_need": "What do you need?",
        "cancelled": "Cancelled.",
        "unknown_place": "🤔 I don't know that place. Send your postcode or your location.",
        # search results
        "near_you": "near you",
        "near_place": "near {place}",
        "nothing_found": "Sorry, I couldn't find anything for “{title}” {where}.\n"
                         "Would you like to see private helpers? Reply *YES*.",
        "unnamed": "Unnamed",
        "open_now": "🟢 *open now*",
        "fee_free": "💶 free",
        "wheelchair": "♿ wheelchair accessible",
        "wheelchair_limited": "♿ partly wheelchair accessible",
        # OSM opening_hours words -> shown text (German ones: RESULT_TEXTS in scrape/filtering.py)
        "hours_words": {
            "mo": "Mon", "tu": "Tue", "we": "Wed", "th": "Thu", "fr": "Fri", "sa": "Sat", "su": "Sun",
            "ph": "public holidays", "sh": "school holidays", "off": "closed", "closed": "closed",
            "open": "open", "24/7": "24/7",
            "sunrise": "sunrise", "sunset": "sunset",
            "jan": "Jan", "feb": "Feb", "mar": "Mar", "apr": "Apr", "may": "May", "jun": "Jun",
            "jul": "Jul", "aug": "Aug", "sep": "Sep", "oct": "Oct", "nov": "Nov", "dec": "Dec",
        },
        "map_busy": "⚠️ The map service is busy. Please try again shortly.",
        "search_failed": "⚠️ The search failed. Please try again shortly.",
        "verified_now": "*Available now (✅ verified):*",
        "private_hint": "👤 {n} private offers – reply *YES* to see them.",
        "private_hint_1": "👤 1 private offer – reply *YES* to see it.",
        "private_header": "*Private offers (👤 not checked)* – only meet in public places.",
        "no_offers": "No current offers right now.",
        # offers
        "free": "available",
        "ago_min": "{m} min ago",
        "ago_h": "{h} h ago",
        # providers (verified charities: staff code / private people: just "offer")
        "code_ok": "🔑 Code correct. What is the name of your organisation?",
        "registered": "✅ Registered as verified organisation “{org}”.\n\n",
        "ask_display_name": "Thanks for helping! 💛 What name should we show?",
        "private_registered": "✅ Thanks, {name}! Your offers are shown as private (👤).\n\n",
        "private_tip": "\nAdd how people can reach you.",
        "ask_place_verified": "📍 Where is your organisation? Best: send its openstreetmap.org link – "
                              "then your offers appear right in the search results. "
                              "An address or location works too.",
        "ask_place_private": "📍 Where are you roughly? (postcode, address or location – others only see the distance)",
        "place_linked": "📍 Linked to OpenStreetMap: {place}\n\n",
        "place_saved": "📍 Place saved: {place}\n\n",
        "shared_location": "shared location",
        "unknown_place_provider": "🤔 Not found. Send an OpenStreetMap link, an address, a postcode or your location.",
        "what_offer": "What do you offer? (bed, food, clothes, shower, medical, other)",
        "unknown_cat": "Please pick one: bed, food, clothes, shower, medical, other.",
        "how_much": "{cat}: How many / what exactly? (“0” removes the offer)",
        "saved": "✅ Saved: {cat} – {offer}",
        "removed": "🗑 Offer “{cat}” for “{org}” removed.",
    },
}


def language_for(language_code: str | None) -> str:
    """Telegram language code ("de", "de-AT", "en-US", …) -> key in TEXTS. German unless the app is English."""
    return "en" if (language_code or "").lower().startswith("en") else "de"
