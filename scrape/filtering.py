import re
import sys
import requests

from search import (
    HEADERS, FUELLWOERTER,
    erkenne_kategorie, suche_kategorie, suche_freitext,
    aufbereiten, protokolliere_unbekannt,
)

def suchbegriffe(text):
    """Für die allgemeine Suche: bedeutungstragende Wörter herausfiltern."""
    woerter = re.findall(r"[a-zäöüßéè]+", text.lower())
    return [w for w in woerter if w not in FUELLWOERTER and len(w) > 2]

def addresse_zu_koordinaten(address):
    r = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": address, "country": "de", "format": "json", "limit": 1},
        headers=HEADERS, timeout=10,
    )
    r.raise_for_status()
    daten = r.json()
    return (float(daten[0]["lat"]), float(daten[0]["lon"])) if daten else None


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

def suche(address, text):
    koord = addresse_zu_koordinaten(address)
    if koord is None:
        return f"Unknown address {address}."
    lat, lon = koord

    kategorie = erkenne_kategorie(text)
    elemente = suche_kategorie(kategorie, lat, lon) if kategorie else []
    titel = kategorie or text

    # Bekannte Kategorie ohne Treffer ODER unbekannter Begriff -> allgemeine Suche
    if not elemente:
        elemente = suche_freitext(suchbegriffe(text), lat, lon)

    ergebnisse = aufbereiten(elemente, lat, lon)
    if not ergebnisse:
        protokolliere_unbekannt(address, text)
    return als_whatsapp_text(ergebnisse, titel, address)

if __name__ == "__main__":
    plz = sys.argv[1] if len(sys.argv) > 1 else "10115"
    text = " ".join(sys.argv[2:]) or "essen"
    print(suche(plz, text))
