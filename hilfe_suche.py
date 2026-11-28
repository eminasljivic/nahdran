"""
Prototyp: Hilfsangebote in der Nähe einer PLZ über OpenStreetMap finden.
Funktioniert mit JEDEM Suchbegriff, nicht nur mit festen Kategorien.

Ablauf:
  1. Freitext des Nutzers einer bekannten Kategorie zuordnen (Stichwortliste)
  2. PLZ -> Koordinaten (Nominatim)
  3a. Bekannte Kategorie  -> gezielte Suche über OSM-Tags
  3b. Unbekannter Begriff -> allgemeine Suche: Begriff in Name/Beschreibung
  4. Nichts gefunden -> Begriff wird protokolliert (um die Liste zu erweitern)

Aufruf:  python hilfe_suche.py 10115 "ich brauche eine dusche"
         python hilfe_suche.py 10115 schuldnerberatung
"""

import math
import re
import sys
from datetime import datetime

import requests

HEADERS = {"User-Agent": "hilfe-prototyp/0.1"}
LOGDATEI = "unbekannte_anfragen.log"

# ---------------------------------------------------------------------------
# Kategorien: Stichwörter (was Nutzer schreiben) -> OSM-Tags (wo es steht)
# Diese Liste lässt sich beliebig erweitern, ohne den restlichen Code anzufassen.
# ---------------------------------------------------------------------------
KATEGORIEN = {
    "Essen": {
        "stichwoerter": ["essen", "hunger", "tafel", "suppenküche", "lebensmittel",
                         "mahlzeit", "foodsharing", "frühstück", "mittagessen"],
        "tags": ['["social_facility"="food_bank"]', '["social_facility"="soup_kitchen"]',
                 '["amenity"="food_sharing"]'],
    },
    "Schlafplatz": {
        "stichwoerter": ["schlafen", "schlafplatz", "übernachtung", "notunterkunft",
                         "bett", "obdach", "wohnungslos", "obdachlos", "unterkunft"],
        "tags": ['["social_facility"="shelter"]'],
    },
    "Kleidung": {
        "stichwoerter": ["kleidung", "kleider", "jacke", "schuhe", "kleiderkammer",
                         "schlafsack", "decke"],
        "tags": ['["social_facility"="clothing_bank"]', '["amenity"="give_box"]'],
    },
    "Duschen": {
        "stichwoerter": ["dusche", "duschen", "waschen", "hygiene"],
        "tags": ['["amenity"="shower"]'],
    },
    "Toilette": {
        "stichwoerter": ["toilette", "klo", "wc"],
        "tags": ['["amenity"="toilets"]'],
    },
    "Trinkwasser": {
        "stichwoerter": ["wasser", "trinkwasser", "durst", "trinken"],
        "tags": ['["amenity"="drinking_water"]'],
    },
    "Tierarzt": {
        "stichwoerter": ["tierarzt", "hund", "katze", "haustier"],
        "tags": ['["amenity"="veterinary"]'],
    },
    "Arzt": {
        "stichwoerter": ["arzt", "ärztin", "krank", "medizin", "verletzt",
                         "schmerzen", "praxis"],
        "tags": ['["amenity"="doctors"]', '["amenity"="clinic"]',
                 '["healthcare"="doctor"]'],
    },
    "Apotheke": {
        "stichwoerter": ["apotheke", "medikament", "tabletten"],
        "tags": ['["amenity"="pharmacy"]'],
    },
    "Beratung": {
        "stichwoerter": ["beratung", "hilfe", "sozialberatung", "anlaufstelle",
                         "rechtsberatung", "anwalt", "recht", "schulden",
                         "schuldnerberatung", "psychisch", "sucht"],
        "tags": ['["social_facility"="outreach"]', '["healthcare"="counselling"]',
                 '["office"="lawyer"]'],
    },
    "Internet/Strom": {
        "stichwoerter": ["wlan", "internet", "handy laden", "strom", "steckdose",
                         "computer"],
        "tags": ['["amenity"="library"]', '["internet_access"="wlan"]["internet_access:fee"="no"]'],
    },
    "Polizei/Notfall": {
        "stichwoerter": ["polizei", "gewalt", "bedroht", "angst", "notfall"],
        "tags": ['["amenity"="police"]'],
    },
}

# Wörter, die bei der allgemeinen Suche nicht helfen
FUELLWOERTER = {"ich", "brauche", "suche", "eine", "einen", "ein", "bitte", "wo",
                "gibt", "es", "kostenlos", "kostenlose", "kostenlosen", "hilfe", "mit",
                "für", "in", "der", "die", "das", "nähe", "mir", "mein", "meine", "und",
                "kann", "zum", "zur", "wer", "hat", "kostenloses",
                "ist", "sind", "habe", "keine", "kein", "heute", "nacht"}


def erkenne_kategorie(text):
    """Schritt 1: Freitext -> bekannte Kategorie (oder None).
    Bei Gleichstand gewinnt die Kategorie, die weiter oben in der Liste steht."""
    text = text.lower()
    treffer = {}
    for name, kat in KATEGORIEN.items():
        punkte = sum(1 for w in kat["stichwoerter"] if w in text)
        if punkte:
            treffer[name] = punkte
    return max(treffer, key=treffer.get) if treffer else None


def suchbegriffe(text):
    """Für die allgemeine Suche: bedeutungstragende Wörter herausfiltern."""
    woerter = re.findall(r"[a-zäöüßéè]+", text.lower())
    return [w for w in woerter if w not in FUELLWOERTER and len(w) > 2]


def plz_zu_koordinaten(plz):
    """Schritt 2: PLZ -> (lat, lon) über Nominatim."""
    r = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"postalcode": plz, "country": "de", "format": "json", "limit": 1},
        headers=HEADERS, timeout=10,
    )
    r.raise_for_status()
    daten = r.json()
    return (float(daten[0]["lat"]), float(daten[0]["lon"])) if daten else None


def overpass(filter_liste, lat, lon, radius_m):
    teile = "".join(f"nwr{f}(around:{radius_m},{lat},{lon});" for f in filter_liste)
    query = f"[out:json][timeout:25];({teile});out center tags;"
    r = requests.post("https://overpass-api.de/api/interpreter",
                      data={"data": query}, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()["elements"]


def suche_kategorie(kategorie, lat, lon, radius_m=5000):
    """Schritt 3a: gezielte Suche über die Tags der Kategorie."""
    return overpass(KATEGORIEN[kategorie]["tags"], lat, lon, radius_m)


def suche_freitext(woerter, lat, lon, radius_m=5000):
    """Schritt 3b: allgemeine Suche – Begriff irgendwo in Name oder Beschreibung.
    Findet z. B. 'Schuldnerberatung', 'Frauenhaus', 'Kältebus', 'Repair Café' ..."""
    filter_liste = []
    for w in woerter:
        w = re.escape(w)
        filter_liste.append(f'["name"~"{w}",i]')
        filter_liste.append(f'["description"~"{w}",i]')
    return overpass(filter_liste, lat, lon, radius_m) if filter_liste else []


def entfernung_km(lat1, lon1, lat2, lon2):
    R = 6371
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def aufbereiten(elemente, lat, lon):
    ergebnisse, gesehen = [], set()
    for e in elemente:
        t = e.get("tags", {})
        e_lat = e.get("lat") or e.get("center", {}).get("lat")
        e_lon = e.get("lon") or e.get("center", {}).get("lon")
        if e_lat is None or e["id"] in gesehen:
            continue
        gesehen.add(e["id"])
        strasse = " ".join(filter(None, [t.get("addr:street"), t.get("addr:housenumber")]))
        ort = " ".join(filter(None, [t.get("addr:postcode"), t.get("addr:city")]))
        ergebnisse.append({
            "name": t.get("name", "Ohne Namen"),
            "adresse": ", ".join(filter(None, [strasse, ort])) or None,
            "telefon": t.get("phone") or t.get("contact:phone"),
            "zeiten": t.get("opening_hours"),
            "entfernung": entfernung_km(lat, lon, e_lat, e_lon),
            "maps": f"https://www.openstreetmap.org/?mlat={e_lat}&mlon={e_lon}#map=18/{e_lat}/{e_lon}",
        })
    return sorted(ergebnisse, key=lambda x: x["entfernung"])


def protokolliere_unbekannt(plz, text):
    """Schritt 4: Was nicht gefunden wurde, merken – so wächst die Stichwortliste."""
    with open(LOGDATEI, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M}\t{plz}\t{text}\n")


def als_whatsapp_text(ergebnisse, titel, plz, anzahl=3):
    if not ergebnisse:
        return (f"Leider habe ich in der Nähe von {plz} nichts zu '{titel}' gefunden.\n"
                "Möchtest du private Helfer sehen? Antworte mit *JA*.")
    zeilen = [f"*{titel}* in der Nähe von {plz}:\n"]
    for i, e in enumerate(ergebnisse[:anzahl], 1):
        zeilen.append(f"*{i}. {e['name']}*  ({e['entfernung']:.1f} km)")
        if e["adresse"]:
            zeilen.append(f"📍 {e['adresse']}")
        if e["zeiten"]:
            zeilen.append(f"🕖 {e['zeiten']}")
        if e["telefon"]:
            zeilen.append(f"📞 {e['telefon']}")
        zeilen.append(f"🗺️ {e['maps']}\n")
    zeilen.append("Bitte vorher anrufen, ob noch Platz frei ist.")
    return "\n".join(zeilen)


def suche(plz, text):
    koord = plz_zu_koordinaten(plz)
    if koord is None:
        return f"Die PLZ {plz} kenne ich leider nicht."
    lat, lon = koord

    kategorie = erkenne_kategorie(text)
    elemente = suche_kategorie(kategorie, lat, lon) if kategorie else []
    titel = kategorie or text

    # Bekannte Kategorie ohne Treffer ODER unbekannter Begriff -> allgemeine Suche
    if not elemente:
        elemente = suche_freitext(suchbegriffe(text), lat, lon)

    ergebnisse = aufbereiten(elemente, lat, lon)
    if not ergebnisse:
        protokolliere_unbekannt(plz, text)
    return als_whatsapp_text(ergebnisse, titel, plz)


if __name__ == "__main__":
    plz = sys.argv[1] if len(sys.argv) > 1 else "10115"
    text = " ".join(sys.argv[2:]) or "essen"
    print(suche(plz, text))
