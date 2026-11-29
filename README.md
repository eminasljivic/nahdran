<p align="center">
  <img src="assets/logo/logo.svg" alt="NahDran logo" width="280">
</p>

<h1 align="center">NahDran</h1>

<p align="center">
  <b>Help nearby, just a text away.</b><br>
  A Telegram bot that connects people in need with shelters, food, showers, medical care and more, plus live offers from charities and neighbours.
</p>

<p align="center">
  Built at <b>HackaTUM</b> 🚀
</p>

---

## 💡 The Problem

When you're homeless or in a crisis, finding help *right now* is surprisingly hard. Information is
spread across websites, PDFs and flyers. It's often outdated and rarely tells you whether a place
is open tonight or still has a free bed. Many people in need have a phone with a messenger app but no data plan, no
patience for complex apps, and sometimes don't speak German.

## ✨ Our Solution

**NahDran** ("close by") is a Telegram bot you can just *talk to*. There are no buttons, commands or sign-up.

> 🧑 *"Ich suche einen Schlafplatz"*
> 🤖 *"📍 Wo bist du gerade?"*
> 🧑 *"Marienplatz"*
> 🤖 *Lists nearby shelters with distance, opening hours, 🟢 open now, and today's free beds from verified charities*

### For people looking for help
- **Free text in German or English**, e.g. "kostenlose Dusche in der Nähe vom Marienplatz", "I need food 80331"
- **Location by postcode, address or shared GPS location**
- **13+ categories**: food, places to sleep, laundry, clothing, showers, toilets, drinking water, doctors, dentists, hospitals, pharmacies, counselling, vets (for people with pets)
- **Smart filters from plain language**: "free", "wheelchair accessible", …
- **Open now** detection from OpenStreetMap opening hours, including overnight shelters
- **Any other search term works too.** Unknown requests fall back to a name/description search and are logged so we can grow the keyword list

### For helpers
- **✅ Verified charities** register with a staff code and link their OpenStreetMap entry. Their live offers (e.g. *"12 beds free"*, *"30 portions of soup"*) show up **directly under their map result**
- **👤 Private people** can post offers too (shown only on request, with a safety hint; seekers only see the distance, never the exact location)
- Posting is just a chat: `angebot` → `essen` → `30 Portionen Suppe`. Offers expire after 12 hours, so nothing goes stale

## 🏗️ How It Works

```
 Telegram user
      │  free text / location
      ▼
 telegram-bot/bot.py ──── texts.py (DE / EN)
      │
      ├─► scrape/filtering.py   split "where" from "what", geocode (Nominatim)
      │        │
      │        ├─► categories.yaml   keywords → OSM tags
      │        ├─► filters.yaml      "free", "wheelchair", …
      │        ├─► search.py         Overpass API (with fallback mirrors)
      │        ├─► open_now.py       parse opening_hours
      │        └─► osm_cache.py      SQLite cache (serves stale data if OSM is down)
      │
      └─► offers/store.py       providers + live offers (SQLite)
```

| Folder          | What's inside                                                        |
|-----------------|----------------------------------------------------------------------|
| `telegram-bot/` | Conversation logic, multilingual texts, map search wrapper           |
| `scrape/`       | OpenStreetMap search: categories, filters, opening hours, caching    |
| `offers/`       | Provider & offer storage (SQLite)                                    |
| `common/`       | Shared keywords used by the bot and the search                       |
| `assets/`       | Logo                                                                 |

**Tech stack:** Python 3.10+, [python-telegram-bot](https://python-telegram-bot.org/), OpenStreetMap ([Overpass](https://overpass-api.de/) + [Nominatim](https://nominatim.org/)), SQLite, YAML.

No API keys are needed apart from the Telegram bot token. All map data is open.

## 🚀 Getting Started

```bash
git clone <repo-url> nahdran && cd nahdran
python3 -m venv .venv && source .venv/bin/activate
pip install -r telegram-bot/requirements.txt
```

Create a `.env` file in the repo root (or `telegram-bot/.env`, or `~/.tg_env`):

```env
TG_TOKEN=123456:ABC...        # from @BotFather
STAFF_CODE=some-secret-code   # charities send this to become verified
LOG_LEVEL=INFO                # optional, DEBUG also prints Overpass queries
```

Run the bot:

```bash
python3 telegram-bot/bot.py
```

### Try the search without Telegram

```bash
cd scrape
python3 filtering.py 80331 essen
python3 filtering.py kostenlose Dusche in der Nähe vom Marienplatz
```

## 🛠️ Extending

- **New category or keyword:** edit `scrape/categories.yaml`. The bot and the search both read from this one file.
- **New filter:** edit `scrape/filters.yaml`.
- **New language:** copy the `"en"` block in `telegram-bot/texts.py`, translate it, and extend `language_for()`.
- Check `unknown_requests.log` to see what people searched for that we didn't understand yet.

## 🔮 What's Next

- More language
- WhatsApp / SMS channel for people without Telegram
- Dashboard for charities to manage capacity

## 👥 Team

Made with 💛 at HackaTUM.
