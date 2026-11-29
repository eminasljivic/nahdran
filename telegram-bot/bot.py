"""NahDran – Telegram bot for help in Munich. Text only: no buttons, no commands needed.
Answers in the user's language (see texts.py).

People looking for help:
    "Ich suche nach einem Schlafplatz"  -> "Wo bist du gerade?"
    "80331" / "Marienplatz 1" / shared location -> nearby places + current offers from providers
    A message that already contains a PLZ ("Essen 80331") is answered right away.
    "abbrechen" / "cancel" cancels.

Providers – two kinds:
    verified charities: send the staff code, then the organisation name (once). Shown with ✅ in every search.
    private people:     just write "angebot" / "offer", then the name to show (once). Shown with 👤,
                        only when someone asks for private offers ("JA" / "YES").
    Location (asked once): verified charities send their OpenStreetMap link (or an address); then their
    offers appear right under their map search result. Private people send a PLZ / address / location;
    seekers only see the distance.
    Posting (both):
      "angebot" / "offer"       -> asks what you offer (bett, essen, kleidung, dusche, medizin, sonstiges)
      then e.g. "12"            -> 12 available
                "30 Portionen Suppe" -> 30 available + note
                "Wintermäntel Gr. M" -> note only
                "0"             -> remove the offer
      A plain number updates your last used category.

Files:
    bot.py           conversation (this file)
    texts.py         everything the bot says, per language
    ../common/       shared: keywords.py (all words the bot reacts to, category mappings)
    ../offers/       providers + offers (SQLite), shared package
    place_search.py  map search (wraps ../scrape) + result formatting
"""
import asyncio
import logging
import os
import re
import sys
import time
from pathlib import Path

from telegram import ReplyKeyboardRemove, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import Application, ContextTypes, MessageHandler, filters

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root -> ../offers, ../common
import offers  # noqa: E402
from common.keywords import (CANCEL, GREETINGS, POST, PROVIDER_CATEGORIES, YES, display_name, provider_category,
                      provider_category_of)
from place_search import RADIUS_KM, osm_details, resolve_provider_place, run_search  # also puts ../scrape on sys.path
from filtering import format_results, location_to_coordinates, split_location_need  # noqa: E402
from texts import TEXTS, language_for

HERE = Path(__file__).resolve().parent
NO_KEYBOARD = ReplyKeyboardRemove()  # removes the old button keyboard for existing users
PLZ = re.compile(r"\b\d{5}\b")
log = logging.getLogger("nahdran.bot")


# ---------- helpers ----------

def load_env():
    """Read KEY=VALUE lines from ~/.tg_env, ./.env and ../.env without overriding real env vars."""
    for f in (Path.home() / ".tg_env", HERE / ".env", HERE.parent / ".env"):
        if f.exists():
            for line in f.read_text().splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def texts_for(u: Update) -> tuple[str, dict]:
    lang = language_for(u.effective_user.language_code)
    return lang, TEXTS[lang]


async def reply(u: Update, text: str):
    """Send with *bold* formatting; fall back to plain text if Telegram can't parse it."""
    try:
        await u.message.reply_text(text, parse_mode=ParseMode.MARKDOWN, reply_markup=NO_KEYBOARD,
                                   disable_web_page_preview=True)
    except BadRequest:
        await u.message.reply_text(text.replace("*", ""), reply_markup=NO_KEYBOARD,
                                   disable_web_page_preview=True)


# ---------- people looking for help ----------

async def answer_search(u: Update, c: ContextTypes.DEFAULT_TYPE, need: str, location):
    """Run the map search and reply with results + matching provider offers."""
    t0 = time.perf_counter()
    uid = u.effective_user.id
    log.info("[%s] answer_search start: need=%r location=%r", uid, need, location)
    lang, T = texts_for(u)
    await u.message.chat.send_action("typing")
    log.info("[%s] typing sent (%.2fs)", uid, time.perf_counter() - t0)
    status, results, category, where, coords = await asyncio.to_thread(run_search, need, location, T)
    log.info("[%s] run_search done: status=%s, %d results, category=%r (%.2fs)",
             uid, status, len(results), category, time.perf_counter() - t0)

    if status == "unknown_place":
        c.user_data["need"] = need  # keep the need, ask for the place again
        await reply(u, T["unknown_place"])
        return

    provider_cat = provider_category_of(category)
    c.user_data["last_cat"] = provider_cat
    c.user_data["last_coords"] = coords
    title = display_name(category, lang) if category else need

    if status == "ok" and not results:
        # Nothing on the map – offer the providers' offers instead ("JA" / "YES").
        c.user_data["offer_yes"] = True
        await reply(u, T["nothing_found"].format(title=title, where=where))
        return

    # Verified charities: their offers are shown only under their own map result (same OSM id).
    # Results with an offer are shown even if they're not in the top 3.
    t1 = time.perf_counter()
    linked = offers.offers_at_osm([r.get("osm") for r in results], T)
    shown = results[:3] + [r for r in results[3:] if r.get("osm") in linked]
    log.info("[%s] %d of %d map results have verified offers", uid, len(linked), len(results))
    text = format_results(shown, T, linked, count=len(shown)) if status == "ok" else T[status]
    if provider_cat:
        n_private = offers.count_private([provider_cat], near=coords, max_km=RADIUS_KM)
        if n_private:
            c.user_data["offer_yes"] = True
            hint = T["private_hint_1"] if n_private == 1 else T["private_hint"].format(n=n_private)
            text += "\n\n" + hint
    log.info("[%s] offers DB + formatting: %.2fs", uid, time.perf_counter() - t1)
    t2 = time.perf_counter()
    await reply(u, text)
    log.info("[%s] reply sent in %.2fs – answer_search total %.2fs", uid, time.perf_counter() - t2, time.perf_counter() - t0)


async def handle_seeker(u: Update, c: ContextTypes.DEFAULT_TYPE, msg: str, low: str):
    ud = c.user_data
    _, T = texts_for(u)

    if low in GREETINGS:
        ud.clear()
        await reply(u, T["welcome"])
        return

    # "JA" / "YES" after a search -> show private offers nearby
    # (verified charities' offers are already shown under their map result)
    if ud.pop("offer_yes", False) and low in YES:
        cat = ud.get("last_cat")
        cats = [cat] if cat else PROVIDER_CATEGORIES
        near = ud.get("last_coords")
        private = offers.live_offers(cats, T, verified=False, near=near, max_km=RADIUS_KM)
        await reply(u, f"{T['private_header']}\n\n{private}" if private else T["no_offers"])
        return

    # We asked "where are you?" -> this message is the PLZ / address
    if "need" in ud:
        plz = PLZ.search(msg)
        await answer_search(u, c, ud.pop("need"), plz.group() if plz else msg)
        return

    # Location was shared before -> this message is the need
    if "location" in ud:
        await answer_search(u, c, msg, ud.pop("location"))
        return

    # Need and PLZ in one message ("Essen 80331")
    plz = PLZ.search(msg)
    rest = (msg[:plz.start()] + msg[plz.end():]).strip() if plz else ""
    if plz and re.search(r"[a-zA-ZäöüÄÖÜß]{3,}", rest):
        await answer_search(u, c, rest, plz.group())
        return

    # Need and place in one message ("Dusche am Marienplatz", "Albert-Schweitzer-Straße bed") –
    # only if the place part is really found on the map, otherwise ask as usual
    place, need = split_location_need(msg)
    if place and need and await asyncio.to_thread(location_to_coordinates, place):
        log.info("[%s] need %r + place %r in one message", u.effective_user.id, need, place)
        await answer_search(u, c, need, place)
        return

    # A new need -> ask where they are
    ud["need"] = msg
    await reply(u, T["ask_location"])


# ---------- providers ----------

async def handle_signup(u: Update, c: ContextTypes.DEFAULT_TYPE, msg: str) -> bool:
    """Verified charity: staff code -> organisation name. Private person: name to show.
    Returns True if the message was handled."""
    ud = c.user_data
    user = u.effective_user
    _, T = texts_for(u)

    if ud.pop("awaiting_name", False):
        offers.register_provider(user.id, msg, user.username, verified=True)
        ud["awaiting_place"] = True
        await reply(u, T["registered"].format(org=msg) + T["ask_place_verified"])
        return True

    if ud.pop("awaiting_display_name", False):
        offers.register_provider(user.id, msg, user.username, verified=False)
        ud["awaiting_place"] = True
        await reply(u, T["private_registered"].format(name=msg) + T["ask_place_private"])
        return True

    if ud.pop("awaiting_place", False):
        await u.message.chat.send_action("typing")
        try:
            place = await asyncio.to_thread(resolve_provider_place, msg)
        except Exception as e:
            print("Place lookup error:", repr(e))
            place = None
        if place is None:
            ud["awaiting_place"] = True
            await reply(u, T["unknown_place_provider"])
            return True
        await save_provider_place(u, c, *place)
        return True

    if os.environ.get("STAFF_CODE") and msg == os.environ["STAFF_CODE"]:
        ud.clear()
        ud["awaiting_name"] = True
        await reply(u, T["code_ok"])
        return True

    return False


async def save_provider_place(u: Update, c: ContextTypes.DEFAULT_TYPE, lat, lon, osm, label):
    _, T = texts_for(u)
    offers.set_location(u.effective_user.id, lat, lon, osm, label)
    provider = offers.get_provider(u.effective_user.id)
    if provider["verified"]:
        await asyncio.to_thread(fetch_osm_info, provider)
        osm = osm or offers.get_provider(u.effective_user.id)["osm"]
    c.user_data["picking"] = True
    confirm = T["place_linked" if osm else "place_saved"].format(place=label)
    await reply(u, confirm + T["what_offer"])


def ask_place_text(provider, T) -> str:
    return T["ask_place_verified" if provider["verified"] else "ask_place_private"]


async def handle_provider(u: Update, c: ContextTypes.DEFAULT_TYPE, msg: str, low: str) -> bool:
    """Posting offers: "angebot" -> category -> amount. Anyone can post; people without the staff code
    are asked for a name first and become private providers. Returns True if the message was handled."""
    user = u.effective_user
    provider = offers.get_provider(user.id)
    ud = c.user_data
    _, T = texts_for(u)

    if low in POST:
        if provider and provider["lat"] is None:  # registered before locations existed
            ud["awaiting_place"] = True
            await reply(u, ask_place_text(provider, T))
        elif provider:
            ud["picking"] = True
            await reply(u, T["what_offer"])
        else:
            ud.clear()
            ud["awaiting_display_name"] = True
            await reply(u, T["ask_display_name"])
        return True

    if not provider:
        return False
    verified, last_cat = provider["verified"], provider["last_cat"]

    if ud.pop("picking", False):
        cat = provider_category(msg)
        if not cat:
            ud["picking"] = True
            await reply(u, T["unknown_cat"])
            return True
        ud["cat"] = cat
        offers.set_last_category(u.effective_user.id, cat)
        await reply(u, T["how_much"].format(cat=T["cats"][cat]) + ("" if verified else T["private_tip"]))
        return True

    if "cat" in ud:
        await reply(u, offers.save_offer(user.id, ud.pop("cat"), msg, user.username, T))
        return True

    # Shortcut: a plain number updates the last category – but not when answering "where are you?"
    if msg.isdigit() and last_cat and "need" not in ud:
        await reply(u, offers.save_offer(user.id, last_cat, msg, user.username, T))
        return True

    return False


# ---------- Telegram handlers ----------

async def on_text(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg = u.message.text.strip()
    low = msg.lower().strip(" .!?")

    if low in CANCEL:
        c.user_data.clear()
        _, T = texts_for(u)
        await reply(u, f"{T['cancelled']} {T['ask_need']}")
        return
    if await handle_signup(u, c, msg):
        return
    if await handle_provider(u, c, msg, low):
        return
    await handle_seeker(u, c, msg, low)


async def on_location(u: Update, c: ContextTypes.DEFAULT_TYPE):
    location = (u.message.location.latitude, u.message.location.longitude)
    sent = u.message.date.timestamp()
    log.info("[%s] location received: %s (Telegram delivered it %.1fs after sending)",
             u.effective_user.id, location, time.time() - sent)
    if c.user_data.pop("awaiting_place", False):  # provider telling us where they are
        await save_provider_place(u, c, *location, None, texts_for(u)[1]["shared_location"])
        return
    need = c.user_data.pop("need", None)
    if need:
        await answer_search(u, c, need, location)
    else:
        c.user_data["location"] = location
        await reply(u, texts_for(u)[1]["ask_need"])


def fetch_osm_info(provider):
    """Store address, opening hours, phone, … of a verified charity from OpenStreetMap. Blocking."""
    try:
        found = osm_details(provider["name"], provider["lat"], provider["lon"], provider["osm"])
    except Exception:
        log.exception("OSM details for %r failed – will retry on next start", provider["name"])
        return
    osm, info = found if found else (None, {})
    offers.set_osm_info(provider["user_id"], osm, info)
    log.info("OSM details for %r: %s %s", provider["name"], osm or "not on the map", info)


def backfill_osm_info():
    """Charities registered before OSM details existed: look them up once (Nominatim: max 1 request/s)."""
    for provider in offers.providers_without_info():
        fetch_osm_info(provider)
        time.sleep(1)


def setup_logging():
    level = os.environ.get("LOG_LEVEL", "INFO").upper()  # LOG_LEVEL=DEBUG also prints the Overpass queries
    logging.basicConfig(level=level, format="%(asctime)s.%(msecs)03d %(levelname)-7s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # Telegram polls every few seconds – too noisy


def main():
    load_env()
    setup_logging()
    if "TG_TOKEN" not in os.environ:
        raise SystemExit("TG_TOKEN missing – save it in ~/.tg_env (TG_TOKEN=...)")
    offers.connect().close()
    backfill_osm_info()
    app = Application.builder().token(os.environ["TG_TOKEN"]).build()
    app.add_handler(MessageHandler(filters.LOCATION, on_location))
    app.add_handler(MessageHandler(filters.TEXT, on_text))  # incl. /start
    print("Bot läuft – Ctrl+C zum Beenden")
    app.run_polling()


if __name__ == "__main__":
    main()
