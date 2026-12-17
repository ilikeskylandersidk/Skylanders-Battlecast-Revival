"""Stand-in server for Skylanders Battlecast single-player.

Usage: py -I server.py [--port 8080] [--host 127.0.0.1]

Needs gamedata.json (made by extract_data.py). Progress is kept in save.json.
Unknown requests are answered with {} and written to requests.log so they can be added.
"""
import argparse
import json
import os
import random
import re
import time
import uuid
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import sys
sys.path.insert(0, str(Path(__file__).parent))   # -I leaves this folder out
import scan
import set_vuforia_key

HERE = Path(__file__).parent
SAVE = HERE / "save.json"
LOG = HERE / "requests.log"

GAME = json.loads((HERE / "gamedata.json").read_text(encoding="utf-8"))
CARDS = {c["id"]: c for c in GAME["cards"].values()}
CHARACTERS = {c["id"]: c for c in GAME["characters"].values()}
DECKS = {d["id"]: d for d in GAME["decks"].values()}


def starter_collection():
    """What a new player owns before scanning anything: the Skylanders and cards that the
    forced-deck tutorial and story missions use, so those missions can always be played."""
    chars, decks = set(), set()
    for mission in GAME["missions"].values():
        if mission.get("forcePlayerToUseDeck"):
            chars.update(mission.get("playerCharacterIDs", []))
            decks.update(mission.get("playerDeckIDs", []))
    cards = {c["CardDefId"] for d in DECKS.values()
             if d.get("CharacterID") in chars or d["id"] in decks for c in d["DeckCards"]}
    return chars & set(CHARACTERS), cards & set(CARDS)


STARTER_CHARACTERS, STARTER_CARDS = starter_collection()

# Daily quests, three at most (the game's limit): id -> (goal, coins, title, what to do).
QUESTS = {
    "story": (1, 150, "STORY TIME", "Win a story mission you have not beaten yet."),
    "spin": (1, 50, "SPIN TO WIN", "Spin the daily wheel."),
    "shop": (1, 50, "NEW CARDS", "Get a card or pack from the store."),
}


# Menu labels missing from the game's partial English file.
MENU_TEXT = {
    "mainmenu_play": "PLAY", "mainmenu_play_mode_text": "PLAY", "mainmenu_story": "STORY",
    "mainmenu_vs": "VS", "mainmenu_scan": "SCAN OFF", "mainmenu_store": "SHOP",
    "mainmenu_collection": "COLLECTION", "mainmenu_quest": "QUESTS",
    "mainmenu_tutorial": "TUTORIAL", "mainmenu_daily_spin": "DAILY SPIN",
    # Advanced Training mission 5, from a video. Here, not in ui_text.json: the game files hold a placeholder.
    "tutorial_mission_5_new": "RANKING",
    "tutorial_mission_5_desc_new": "Your characters can attack, gain XP, and grow in power. I'll show you how!",
    "spin_available": "SPIN AVAILABLE",     # main menu wheel button, as in a gameplay video
    **{f"tutorial_mission_{n}{suffix}": f"TUTORIAL {n}" for n in (1, 2, 3, 4) for suffix in ("", "_new")
       if not (n in (3, 4) and suffix)},    # 3 and 4 are named in ui_text.json (GEAR, RELICS)
}


def game_strings():
    """The game's surviving English, plus stand-ins for text that only lived on the old server.

    Names are rebuilt from the game's internal names. Card and ability descriptions come
    from card_text.json (made by fetch_card_text.py). Mission briefings cannot be
    recovered, so they are left blank.
    """
    spaced = {}   # "shortcircuit" -> "Short Circuit", learnt from names like "ShortCircuit"

    def learn(value):
        if isinstance(value, dict):
            value = list(value.values())
        if isinstance(value, list):
            for item in value:
                learn(item)
        elif isinstance(value, str) and re.fullmatch(r"(?:[A-Z][a-z0-9]+){2,}", value.split("/")[-1]):
            name = value.split("/")[-1]
            spaced[name.lower()] = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)

    learn([GAME["cards"], GAME["characters"]])

    def title(stem):
        stem = stem.removeprefix("ability_").removeprefix("specialability_")
        return spaced.get(stem.replace("_", ""), stem.replace("_", " ")).upper()

    text = {}
    for card in GAME["cards"].values():
        if card:
            text[card.get("CardName", "")] = title(card.get("CardName", "").removesuffix("_name"))
            text[card.get("CardDescription", "")] = ""
    for character in GAME["characters"].values():
        if character:
            key = character.get("characterlockey", "")
            text[key] = title(key.removesuffix("_name"))
    for mission in GAME["missions"].values():
        if mission:
            key = mission.get("namelockey", "")
            # The game files keep a developer note here, e.g. '"Engulfed" Mission 1. Flames of ...'.
            # The quoted part is the mission's name.
            note = mission.get("description") or ""
            quoted = re.match(r'\s*["\u201c]([^"\u201d]+)["\u201d]', note)
            after = re.search(r"MISSION \d+:\s*(.+)$", note, re.I)      # "ADVENTURE 1, AIR CAMPAIGN, MISSION 1: GUST OR GLORY"
            name = quoted.group(1) if quoted else after.group(1) if after else note
            text[key] = (name or title(key.removesuffix("_name"))).upper()
            for field, value in mission.items():
                if field.startswith("briefing"):
                    text[value] = ""
    real = {k: v for k, v in GAME.get("strings", {}).items() if v != "TRANSLATION NEEDED"}
    labels = json.loads((HERE / "ui_text.json").read_text(encoding="utf-8"))
    # Written from what each card and effect does in the game data.
    effects = json.loads((HERE / "effect_text.json").read_text(encoding="utf-8"))
    # Unfinished text in the game files ("$ATK", "WIP ...") gives way to ours.
    real = {k: v for k, v in real.items() if k not in effects or not ("$" in v or v.startswith("WIP"))}
    merged = {**text, **labels, **effects, **real, **MENU_TEXT}
    add_card_text(merged, title)
    add_card_names(merged)
    for quest, (_, _, name, task) in QUESTS.items():
        merged[f"quest_{quest}_title"], merged[f"quest_{quest}_desc"] = name, task
    merged.pop("", None)
    return merged


def add_card_names(text):
    """Final card names and printed descriptions from card_names.json, for cards whose text in the
    game files is an early placeholder (names such as "TRAINING DAMAGE 1") or is not what is printed
    on the card."""
    path = HERE / "card_names.json"
    if not path.exists():
        return
    for key, fix in json.loads(path.read_text(encoding="utf-8")).items():
        card = GAME["cards"].get(key)
        if card:
            if fix.get("name"):
                text[card["CardName"]] = fix["name"].upper()
            if fix.get("description"):
                text[card["CardDescription"]] = fix["description"]


# Cards the website spells differently from the game.
WEB_NAMES = {
    "abracaboom": "abrakaboom", "burp": "buurrrp", "lightningstorm": "lightningstrike",
    "dragondrop": "dragondive", "duplicatordd2": "duplicatormarkii",
}


def plain_key(value):
    return re.sub(r"[^a-z0-9]", "", value.lower())


def web_pages():
    """The website's card text: ({card name: text}, {Skylander: (ability, text)})."""
    path = HERE / "card_text.json"
    cards, abilities = {}, {}
    if not path.exists():
        return cards, abilities
    for url, page in json.loads(path.read_text(encoding="utf-8")).items():
        name = plain_key(re.sub(r"\s*\(.*\)\s*$", "", page["title"]))
        if url.endswith("skylander/"):
            parts = re.split(r"\s+[–—-]\s+|:\s+", page["text"], maxsplit=1)
            if len(parts) == 2:
                abilities[name] = tuple(parts)
        elif page["text"] not in ("", "Stuff and things."):   # the site's placeholder
            cards[name] = page["text"]
    return cards, abilities


def with_numbers(line, card):
    """Fill $DMG and $HEAL from what the card actually does, or return "" if unknown."""
    amounts = {"DMG": [], "HEAL": []}
    for step in card.get("OnDropCardJson", []):
        kind = {"Damage": "DMG", "Heal": "HEAL"}.get(step.get("Action"))
        value = str(step.get("Args", {}).get("Expression", "")).replace(" ", "")
        if kind and re.fullmatch(r"[+-]?\d+", value):
            amounts[kind].append(str(abs(int(value))))

    def fill(match):
        found = amounts.get(match[1], [])
        at = int(match[2] or 1) - 1
        return found[at] if at < len(found) else match[0]

    line = re.sub(r"\$([A-Z]+)(\d?)", fill, line)
    return "" if "$" in line else line


def add_card_text(text, title):
    """Add card, ability and buff descriptions to the strings."""
    pages, abilities = web_pages()

    def ability_for(stem):
        wanted = plain_key(re.sub(r"^(special)?ability_", "", stem))
        return next((v for k, v in abilities.items() if wanted.startswith(k)), None)

    for name, card in GAME["cards"].items():
        if not card:
            continue
        name_key, desc_key = card.get("CardName", ""), card.get("CardDescription", "")
        stem = name_key.removesuffix("_name")
        ability = None
        if stem.startswith(("ability_", "specialability_")):
            ability = ability_for(stem)
        if stem.startswith("basicattack_"):
            text[name_key] = "ATTACK"
        candidates = [stem, name, text.get(name_key, "")]
        candidates += [p.split("/")[-1] for p in card.get("PortraitMaterialOrTexturePaths", [])]
        web = ability[1] if ability else next(
            (pages[k] for k in (WEB_NAMES.get(plain_key(c), plain_key(c)) for c in candidates)
             if k in pages), None)
        old = text.get(desc_key, "")
        if not old or "$" in old or old.startswith("WIP"):
            text[desc_key] = web or with_numbers("" if old.startswith("WIP") else old, card)
        if ability and name_key not in GAME.get("strings", {}):
            text[name_key] = ability[0]

    # The text under a Skylander's picture is looked up by the Skylander's own name.
    for character in GAME["characters"].values():
        if not character:
            continue
        stem = character.get("characterlockey", "").removesuffix("_name")
        ability = ability_for(stem) or ability_for(character.get("foldername", "").lower())
        if ability:
            for spelling in {stem, stem.replace("_", ""), character.get("foldername", "").lower()}:
                text[f"ability_{spelling}_name"], text[f"ability_{spelling}_desc"] = ability

    # A buff is described by whichever card puts it on a Skylander.
    sources = {}
    for card in GAME["cards"].values():
        if card:
            everything = json.dumps(card)
            for buff in GAME.get("buffs", {}).values():
                if buff and buff.get("id") and buff["id"] in everything:
                    sources.setdefault(buff["id"], card)
    for buff in GAME.get("buffs", {}).values():
        if not buff:
            continue
        card = sources.get(buff.get("id"))
        name_key = buff.get("BuffName", "")
        if card:
            name, desc = text.get(card.get("CardName"), ""), text.get(card.get("CardDescription"), "")
        else:
            name, desc = title(re.sub(r"_?buff\d*(_name)?$|_name$", "", name_key)), ""
        for key, value in ((name_key, name), (buff.get("BuffDescription"), desc),
                           (buff.get("BuffHelpText"), desc)):
            if key and not text.get(key):
                text[key] = value


STRINGS = game_strings()
if set_vuforia_key.enabled():
    STRINGS["mainmenu_scan"] = STRINGS["mainmenu_scanner_text"] = "CARDS TO LIFE"    # both say it is off

PATH_KEYS = [
    "assetbundles", "audioAssets", "commerce", "definitions", "friends", "localization",
    "locker", "matchmaking", "missions", "payments", "playercards", "playerdata", "playerdecks_v2",
    "quests", "singleplayer", "stats",
]


def retry_file(action):
    """The folder is synced by OneDrive, which now and then locks a file for a moment
    (PermissionError). Try again for a few seconds instead of failing the request."""
    for attempt in range(40):
        try:
            return action()
        except PermissionError:
            if attempt == 39:
                raise
            time.sleep(0.1)


def load_save():
    state = {"name": "Portal Master", "coins": 1000, "decks": {}, "missions": {}, "tutorials": {}}
    if SAVE.exists():
        state.update(json.loads(retry_file(lambda: SAVE.read_text(encoding="utf-8"))))
    return state


def write_save(state):
    tmp = SAVE.with_suffix(".tmp")
    retry_file(lambda: tmp.write_text(json.dumps(state, indent=1), encoding="utf-8"))
    retry_file(lambda: os.replace(tmp, SAVE))


MAX_LEVEL = 10
DECK_SIZE = 30
NEUTRAL_SHARE = 10      # of those, how many are element-less cards (a guess)
# Coins to level up once, the same at every level (gameplay videos: Spit Fire, common, 100 at
# levels 1, 2 and 3; Jet-Vac, rare, 150 at level 1). Epic and ultimate are guesses.
LEVEL_PRICE = {"common": 100, "rare": 150, "epic": 200, "ultimate": 400}

# Magic tickets. The meter fills from scanning physical epic or ultimate cards and from buying
# coins; each full meter gives one ticket. A ticket unlocks or levels any card of its rarity or
# lower. ALL NUMBERS BELOW ARE GUESSES: the videos only showed that ultimate gives more than epic.
RARITIES = ["common", "rare", "epic", "ultimate"]
TICKET_METER = 100                  # points for one ticket (the game may show this as a percentage)
SCAN_POINTS = {"epic": 10, "ultimate": 25}     # points for scanning a new physical card of that rarity
COIN_PURCHASE_POINTS = 10           # per coin purchase; unused, since real-money purchases are blocked
FIRST_NEXT_TICKET = "ultimate"      # the scan screen's meter was headed ULTIMATE in a video
NEW_EXPIRY_SECONDS = 1800           # see mark_new()


def rarity_of(def_id):
    return (CARDS.get(def_id) or CHARACTERS.get(def_id) or {}).get("CardRarity") or "rare"


def level_price(def_id, level):
    """Coins to take a card or Skylander from `level` to the next one (0 at the top)."""
    if level >= MAX_LEVEL:
        return 0
    return LEVEL_PRICE.get(rarity_of(def_id), 100)


def mark_new(state, def_id):
    """Remember a card or Skylander the player just got, so the game can show "New!".
    No request that says "the player has seen it" is known: the game's own request list has only
    the locker's pop call, which is for notices. So the flag lapses after NEW_EXPIRY_SECONDS
    (a guess), or at once if the game sends a request that looks like marking as seen."""
    state.setdefault("new", {})[def_id] = int(time.time())


def is_new(state, def_id):
    since = state.get("new", {}).get(def_id)
    return since is not None and time.time() - since < NEW_EXPIRY_SECONDS


def tickets(state):
    return state.setdefault("tickets", {r: 0 for r in RARITIES})


def ticket_inventory(state):
    return {"playerId": "local", "nextTicket": state.get("next_ticket", FIRST_NEXT_TICKET),
            "goldenPointsProgress": state.get("ticket_points", 0),
            **{f"{r}Tickets": n for r, n in tickets(state).items()}}


def add_ticket_points(state, points):
    """Fill the meter; each time it is full, the next ticket in the cycle is earned."""
    state["ticket_points"] = state.get("ticket_points", 0) + points
    while state["ticket_points"] >= TICKET_METER:
        state["ticket_points"] -= TICKET_METER
        kind = state.get("next_ticket", FIRST_NEXT_TICKET)
        tickets(state)[kind] = tickets(state).get(kind, 0) + 1
        state["next_ticket"] = RARITIES[(RARITIES.index(kind) + 1) % len(RARITIES)]   # the cycle is a guess


def spend_ticket(state, def_id, wanted=None):
    """Use the lowest ticket that covers the card's rarity. Returns the kind, or None."""
    need = RARITIES.index(rarity_of(def_id)) if rarity_of(def_id) in RARITIES else 1
    kinds = [wanted] if wanted in RARITIES else RARITIES[need:]
    for kind in kinds:
        if RARITIES.index(kind) >= need and tickets(state).get(kind, 0) > 0:
            tickets(state)[kind] -= 1
            return kind
    return None


def xp_info(def_id, count=1, state=None):
    level = (state or {}).get("levels", {}).get(def_id, 1)
    return {
        "defId": def_id, "playerId": "local", "level": level, "earnedXp": 100, "maxXp": 100,
        "heroicLevel": 0, "levelUpPrice": level_price(def_id, level), "cardVariant": "None",
        "isNew": is_new(state or {}, def_id),
        "purchaseDate": "0", "ownership": {"owned": {"digitalCount": count, "physicalCount": 0}},
    }


def card_copies(state, def_id):
    """Three of each starter card, plus a copy for every unlock or store purchase."""
    base = 3 if def_id in STARTER_CARDS else 0
    return base + state.get("extra", {}).get(def_id, 0)


def owned_cards(state):
    owned = [(i, card_copies(state, i)) for i, c in CARDS.items() if c.get("IsCollectable")]
    return [xp_info(i, n, state) for i, n in owned if n > 0]


def owns_character(state, def_id):
    return def_id in STARTER_CHARACTERS or def_id in state.get("unlocked", [])


def owned_characters(state):
    return [xp_info(i, 1, state) for i, c in CHARACTERS.items()
            if c.get("IsPlayable") and owns_character(state, i)]


def owns(state, def_id):
    return owns_character(state, def_id) if def_id in CHARACTERS else card_copies(state, def_id) > 0


def unlock(state, def_id):
    """Give the player a card or Skylander they did not have, at level 1, flagged as new."""
    if def_id in CHARACTERS:
        state.setdefault("unlocked", []).append(def_id)
    else:
        extra = state.setdefault("extra", {})
        extra[def_id] = extra.get(def_id, 0) + 1
    mark_new(state, def_id)


def level_up(state, def_id):
    """Raise the card's or Skylander's level by one, whatever paid for it."""
    levels = state.setdefault("levels", {})
    levels[def_id] = min(levels.get(def_id, 1) + 1, MAX_LEVEL)


def scan_card(state, action, body):
    """A card held up to the game's SCAN screen: "check" it, then "register" a new one.

    The game sends the serial number it read from the notches on the card's edge. The first
    printed copy of a card unlocks it at level 1; each further copy (another serial) raises its
    level by one, up to MAX_LEVEL (a gameplay video showed the LEVEL UP banner after a scan).
    Scanning the same printed card again changes nothing. Scanning an epic or ultimate card
    also fills the magic ticket meter.
    """
    status_owned, status_available, status_ten_copies = 0, 2, 3    # the game's numbers
    def_id = GAME.get("artargets", {}).get(body.get("targetName"))
    serial = f"{body.get('targetName')}:{body.get('serial')}"
    known = (def_id in CHARACTERS and CHARACTERS[def_id].get("IsPlayable")) or \
            (def_id in CARDS and CARDS[def_id].get("IsCollectable"))
    scanned = state.setdefault("scanned", [])
    if not known or serial in scanned:
        status = status_owned          # not a card we know, or this very card was scanned before
    elif owns(state, def_id) and state.get("levels", {}).get(def_id, 1) >= MAX_LEVEL:
        status = status_ten_copies
    else:
        status = status_available
    level = state.get("levels", {}).get(def_id, 1)
    if action == "check":
        return {"status": status}
    if status == status_available:
        scanned.append(serial)
        if owns(state, def_id):
            level_up(state, def_id)
        else:
            unlock(state, def_id)
        level = state.get("levels", {}).get(def_id, 1)
        add_ticket_points(state, SCAN_POINTS.get(rarity_of(def_id), 0))
    return {"status": status, "cardDefId": def_id or "", "cardLevel": level}


def config(base):
    return {
        "version": "1", "force_upgrade": False, "use_remote_assets": False,
        "device_quality": "high", "definition_version": 1,
        "paths": {k: f"{base}/api/{k}" for k in PATH_KEYS},
        "settings": {
            "motd_content": "Welcome to Battlecast!", "offline_names": "", "post_match_reset_mode": 0,
            "post_match_data_timeout": 5,
            "activesets": "[%s]" % ",".join(map(str, sorted({c.get("SetId", 0) for c in CARDS.values()}))),
        },
        # True means the feature is switched ON, except for "maintenance".
        "killswitches": {
            # scan stays on although it cannot work: off, the game shows a message whose OK
            # button is dead. Without your own Vuforia key, patch_apk.py makes SCAN do nothing instead.
            "maintenance": False, "store": True, "scan": True, "versus": False,
            "story": True, "tutorial": True, "collection": True, "quests": True,
            # friends off: on, the game looks for a live presence server and throws
            # The store's loading screen only clears once the game has asked for the ticket
            # count, which it does only with golden_ticket_v2 on.
            "rewards": True, "golden_ticket_v2": True,
            "friends": False,
            "customplayername": True,
        },
    }


def mission_list(state):
    return [{"missionId": m, "progress": p} for m, p in state["missions"].items()]


def story_deck(state, wanted):
    """The deck for a battle where the player has only picked Skylanders: 30 cards at random from
    the cards they own (up to three copies of each), shuffled because the game draws in the order
    it is given. Only element-less cards and cards of the three Skylanders' own elements, as in
    gameplay videos: a team of Undead, Air and Earth Skylanders drew only element-less cards
    (their owner probably had no cards of those elements), while a team of Life, Undead and
    Earth Skylanders drew cards of those elements. The real rule is not known. If fewer than 30
    cards qualify, their other cards fill the rest, then the Skylanders' starter decks."""
    elements = {"NONE"} | {str(CHARACTERS.get(who, {}).get("element", "")).upper() for who in wanted}
    owned = [i for i, c in CARDS.items() if c.get("IsCollectable") and card_copies(state, i) > 0]
    def pool(ids):
        cards = [i for i in ids for _ in range(min(card_copies(state, i), 3))]
        random.shuffle(cards)
        return cards
    # About a third of the deck is element-less ("less frequent" in the videos); this share is a guess.
    neutral = pool(i for i in owned if CARDS[i].get("Element") == "NONE")
    matching = pool(i for i in owned if CARDS[i].get("Element") in elements - {"NONE"})
    other = pool(i for i in owned if CARDS[i].get("Element") not in elements)
    deck = matching[:DECK_SIZE - NEUTRAL_SHARE] + neutral[:NEUTRAL_SHARE]
    deck += (matching[DECK_SIZE - NEUTRAL_SHARE:] + neutral[NEUTRAL_SHARE:])[:DECK_SIZE - len(deck)]
    deck += other[:DECK_SIZE - len(deck)]
    random.shuffle(deck)
    if len(deck) < DECK_SIZE:
        starters = [c["CardDefId"] for who in wanted for d in DECKS.values()
                    if d.get("CharacterID") == who for c in d["DeckCards"]]
        random.shuffle(starters)
        deck += starters[:DECK_SIZE - len(deck)]
    return deck


def star_coins(mission_id, before, after):
    """Coins for the star levels newly reached in a mission (the game shows them ticked off).
    Each mission lists its coin reward for 1, 2 and 3 stars."""
    mission = next((m for m in GAME["missions"].values() if m and m.get("id") == mission_id), None)
    total = 0
    for star in range(before, min(after, 3)):
        try:
            total += int(mission["rewards"][star]["rewardValues"][0].get("coins", 0))
        except (TypeError, KeyError, IndexError, ValueError):
            pass
    return total


def mission_deck(state, body):
    wanted = body.get("characters") or []
    deck_id = body.get("deckId")
    custom = state["decks"].get(deck_id)
    if custom:
        card_ids = custom.get("cards", [])
    else:
        deck = DECKS.get(deck_id)
        if deck:
            card_ids = [c["CardDefId"] for c in deck["DeckCards"]]
        else:
            card_ids = story_deck(state, wanted)
    return {
        "cards": [xp_info(i, 1, state) for i in card_ids],
        "characters": [xp_info(i, 1, state) for i in wanted],
        "usingCustomDeck": bool(custom),
    }


def save_deck(state, deck_id, body):
    state["decks"][deck_id] = {
        "deckID": deck_id,
        "name": body.get("name", "Deck"),
        "characters": body.get("characters", []),
        "cards": body.get("cards", []),
    }
    return {"id": deck_id}


WHEEL_PRIZES = [25, 50, 10, 100, 25, 75, 10, 50, 25, 200]   # coins; the wheel has 10 slots


def midnight():
    """Tonight's midnight as seconds since 1970."""
    today = date.today() + timedelta(days=1)
    return int(time.mktime(today.timetuple()))


def wheel_today(state):
    """Today's spin record. "day" counts 0-4 over consecutive days; 4 is the super spin."""
    wheel = state.get("wheel", {})
    today = date.today()
    if wheel.get("date") != today.isoformat():
        in_a_row = wheel.get("date") == (today - timedelta(days=1)).isoformat() and wheel.get("spins")
        day = (wheel.get("day", 0) + 1) % 5 if in_a_row else 0
        wheel = state["wheel"] = {"date": today.isoformat(), "day": day, "spins": 0}
    return wheel


def wheel_status(state):
    wheel = wheel_today(state)
    used = wheel["spins"] > 0       # one free spin a day, then nothing until midnight
    return {
        "canSpinWheel": not used, "freeSpinTaken": used,
        "hasSuperSpin": wheel["day"] == 4 and not used,
        "consecutiveSpin": wheel["day"] + used, "nextSpinPrice": 0,
        "nextSpinAvailable": midnight(), "alertTime": midnight(),
    }


def wheel_prizes(name):
    return [v * 5 for v in WHEEL_PRIZES] if name == "superwheel" else WHEEL_PRIZES


def reward(details):
    """A reward to show on screen; the game skips any without the REWARD type."""
    return {"type": "REWARD", "createTime": int(time.time()), "details": details}


def spin(state, name):
    wheel = wheel_today(state)
    if wheel["spins"]:
        return {}
    index = random.randrange(len(WHEEL_PRIZES))
    won = wheel_prizes(name)[index]
    wheel["spins"] = 1
    state["coins"] += won
    advance_quest(state, "spin")
    details = {"gold": [{"goldAmount": won, "reason": "DAILY SPIN"}]}
    reward_id = str(uuid.uuid4())
    return {
        "prizeType": 0, "prizeIndex": index, "prizeDetails": details,
        "currentRewardId": reward_id, "unopenedRewards": {reward_id: reward(details)},
    }


# The store's packs: item id -> (price in coins, cards inside). Prices are ours.
PACKS = {"battlepack1": (300, 10), "battlepack2": (300, 10), "boosterpack": (100, 5),
         "10_battle_pack_1": (300, 10), "10_battle_pack_2": (300, 10)}
FEATURED_COUNT = 3          # card slots on the store's first page; the game rejects any other number
FEATURED_PRICE = 75


def shop_cards():
    """Cards the store can hand out: collectable ones, without mission rewards and training."""
    return sorted(i for i, c in CARDS.items() if c.get("IsCollectable")
                  and not re.search("reward|training", c.get("CardName", "")))


def card_instance(def_id):
    return {"defId": def_id, "playerId": "local", "cardVariant": "None", "level": 1,
            "heroicLevel": 0, "maxXp": 100, "earnedXp": 0, "levelUpPrice": 0}


def featured_today():
    return random.Random(date.today().isoformat()).sample(shop_cards(), FEATURED_COUNT)


def bought_today(state):
    bought = state.get("featured", {})
    today = date.today().isoformat()
    if bought.get("date") != today:
        bought = state["featured"] = {"date": today, "cards": []}
    return bought["cards"]


def purchase(state, price, cards, details):
    """Take the coins, add the cards, and describe the reward to show."""
    state["coins"] -= price
    advance_quest(state, "shop")
    extra = state.setdefault("extra", {})
    for card in cards:
        if card_copies(state, card) == 0:
            mark_new(state, card)
        extra[card] = extra.get(card, 0) + 1
    reward_id = str(uuid.uuid4())
    return {"currentRewardId": reward_id, "unopenedRewards": {reward_id: reward(details)}}


def buy_pack(state, item):
    price, count = PACKS[item]
    if state["coins"] < price:
        return {}
    cards = random.sample(shop_cards(), count)
    # Shown one card at a time: the game's own pack-opening animation never finishes here.
    return purchase(state, price, cards, {"cards": [{"card": card_instance(c)} for c in cards]})


def buy_featured(state, card):
    if card not in featured_today() or card in bought_today(state) or state["coins"] < FEATURED_PRICE:
        return {}
    bought_today(state).append(card)
    details = {"cards": [{"card": card_instance(card)}]}
    reply = purchase(state, FEATURED_PRICE, [card], details)
    return {**reply, "prizeType": 1, "prizeIndex": 0, "prizeDetails": details}


def quests_today(state):
    quests = state.get("quests", {})
    today = date.today().isoformat()
    if quests.get("date") != today:
        quests = state["quests"] = {"date": today, "done": {}}
    return quests["done"]


def advance_quest(state, quest):
    """Count one step; on reaching the goal pay the coins and leave a reward notice."""
    done = quests_today(state)
    goal, coins = QUESTS[quest][:2]
    if done.get(quest, 0) >= goal:
        return
    done[quest] = done.get(quest, 0) + 1
    # The game only reloads quest progress from a notice like this.
    state.setdefault("locker", {})[str(uuid.uuid4())] = {
        "type": "QUEST", "createTime": int(time.time()),
        "quests": [q for q in quest_list(state) if q["questProgression"]["questType"] == quest],
    }
    if done[quest] == goal:
        state["coins"] += coins
        state.setdefault("locker", {})[str(uuid.uuid4())] = {
            "type": "REWARD", "createTime": int(time.time()),
            "details": {"gold": [{"goldAmount": coins, "reason": "QUEST COMPLETE"}]},
        }


def quest_list(state):
    done = quests_today(state)
    valid = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(midnight()))
    return [{
        "questProgression": {
            "id": f"{quest}-{date.today().isoformat()}", "questType": quest,
            "targetValue": goal, "targetProgress": done.get(quest, 0),
            "finished": done.get(quest, 0) >= goal, "valid": valid, "gemCost": 0,
        },
        "questUIDetails": {
            "titleLocsKey": f"quest_{quest}_title", "descLocsKey": f"quest_{quest}_desc",
            "rewardParams": ["GOLD", str(coins)], "locsParams": [],
        },
    } for quest, (goal, coins, _, _) in QUESTS.items()]


def redeem_ticket(state, rest, body):
    """Spend a magic ticket to unlock a card or level it up (the game's RedeemTicketPostRequest).
    Only the request's path ("goldenticket/purchase/...") and field names (defId, ticketType,
    unlockOrLevelUp) are known from the game's code, not their exact layout, so the card is
    looked for in both the path and the body. Unverified in game."""
    body = body if isinstance(body, dict) else {}
    parts = [p for p in rest.split("/")[2:] if p]
    def_id = body.get("defId") or next((p for p in parts if p in CARDS or p in CHARACTERS), None)
    kind = body.get("ticketType") or next((p.lower() for p in parts if p.lower() in RARITIES), None)
    if def_id not in CARDS and def_id not in CHARACTERS:
        return {}
    if not owns(state, def_id):
        if spend_ticket(state, def_id, kind):
            unlock(state, def_id)
    elif state.get("levels", {}).get(def_id, 1) < MAX_LEVEL and spend_ticket(state, def_id, kind):
        level_up(state, def_id)
    return xp_info(def_id, 1, state)


# Finishing all three Advanced Training missions (GEAR, RELICS, RANKING) gives a card pack, once
# (a video showed the "Complete Advanced Training" quest card and a pack that drops 8 cards).
ADVANCED_TRAINING = ["3abb042e-bd28-4756-ac80-68f1927305c5", "b19a1f04-c4fe-4297-a593-f99b88651072",
                     "26975df4-baad-46c5-9bd3-1c53f077e71f"]
ADVANCED_PACK_CARDS = 8     # from the video; which cards it holds is a guess (random, like store packs)


def advanced_training_pack(state):
    """Give the one-time pack once every Advanced Training mission has a star. Unverified in game:
    the quest card's layout is a guess, shown like the store's packs (one card at a time)."""
    if state.get("advanced_pack") or any(state["missions"].get(m, 0) < 1 for m in ADVANCED_TRAINING):
        return
    state["advanced_pack"] = True
    cards = random.sample(shop_cards(), ADVANCED_PACK_CARDS)
    extra = state.setdefault("extra", {})
    for card in cards:
        if card_copies(state, card) == 0:
            mark_new(state, card)
        extra[card] = extra.get(card, 0) + 1
    state.setdefault("locker", {})[str(uuid.uuid4())] = reward(
        {"cards": [{"card": card_instance(c)} for c in cards]})


def route(method, key, rest, body, state):
    """Return the reply for one request, or None when it is not handled yet."""
    if key == "playercards" and rest in ("card/check", "card/register"):
        return scan_card(state, rest.rpartition("/")[2], body)
    if key in ("playerdata", "playercards") and re.search("markasread|seen", rest, re.I):
        # A guess at how the game says the player has seen their new cards (no such request is
        # known); if it exists under a name like this, the "New!" flags go.
        state["new"] = {}
        return {}
    if key == "playerdata":
        if rest == "wheelspin":
            return wheel_status(state)
        if rest == "goldentickets/inventory":
            return ticket_inventory(state)
        if rest == "dailycards":        # the free card pack: every card is already owned
            later = midnight()
            return {"available": False, "nextPayout": later, "alertTime": later,
                    "reminderTime": later}
        if rest == "status":
            return {"checkRequired": False}
        if rest == "" and method == "GET":
            return {
                "playerName": state["name"], "customNameSet": True, "coins": state["coins"],
                "cards": owned_cards(state), "characters": owned_characters(state),
                "cardCount": len(owned_cards(state)), "characterCount": len(owned_characters(state)),
                "characterScore": 0, "playerMatchRecord": {"wins": 0, "losses": 0},
                "goldenTicketsInventory": ticket_inventory(state),
            }
        if rest == "name":
            state["name"] = body.get("name", state["name"]) if isinstance(body, dict) else state["name"]
            return {}
        if rest == "tutorials":
            if method == "PUT":
                state["tutorials"][body["name"]] = body["progress"]
                return body
            return {"tutorials": [{"name": n, "progress": p} for n, p in state["tutorials"].items()]}
    if key == "playerdecks_v2":
        if method == "GET":
            return {"decks": list(state["decks"].values())}
        if rest == "autofill":
            return mission_deck(state, {"characters": body.get("characterIds")})
        deck_id = rest.partition("/")[2] or str(uuid.uuid4())
        if method == "DELETE":
            state["decks"].pop(deck_id, None)
            return {"id": deck_id}
        return save_deck(state, deck_id, body)
    if key in ("missions", "singleplayer"):
        if rest == "deck":
            return mission_deck(state, body)
        if method == "POST":
            mission = body.get("missionId")
            if mission:
                before = state["missions"].get(mission, 0)
                if body.get("progress", 0) > before:
                    advance_quest(state, "story")
                    bonus = star_coins(mission, before, body["progress"])
                    state["coins"] += bonus
                    if bonus:
                        # The real game shows a REWARD card "+10 MISSION BONUS" after the win. This
                        # reuses the quest reward notice with that reason; unverified in game.
                        state.setdefault("locker", {})[str(uuid.uuid4())] = {
                            "type": "REWARD", "createTime": int(time.time()),
                            "details": {"gold": [{"goldAmount": bonus, "reason": "MISSION BONUS"}]},
                        }
                state["missions"][mission] = max(body.get("progress", 0), state["missions"].get(mission, 0))
                advanced_training_pack(state)
        return mission_list(state)
    if key == "commerce" and rest.startswith(("cardlevel/", "characterlevel/")):
        # Pay coins to raise a card or Skylander one level (up to 10). The game then asks for the
        # player data again, so the new level and price come back from there.
        def_id = rest.split("/")[1]
        level = state.setdefault("levels", {}).get(def_id, 1)
        price = level_price(def_id, level)
        if level < MAX_LEVEL and state["coins"] >= price:
            state["coins"] -= price
            level_up(state, def_id)
        return xp_info(def_id, 1, state)
    if key == "commerce" and rest.startswith("goldenticket/purchase"):
        return redeem_ticket(state, rest, body)
    if key == "commerce" and rest == "sku":
        # Real-money coin bundles are left out: there is nothing to pay with.
        return {"skus": [{"skuId": i, "price": price} for i, (price, _) in PACKS.items()]}
    if key == "commerce" and rest == "sku/featuredcards":
        sold = bought_today(state)
        return {"expiryTime": midnight(), "featuredCards": [
            {"defId": c, "cardVariant": "None", "price": FEATURED_PRICE,
             "purchaseAllowed": c not in sold} for c in featured_today()]}
    if key == "commerce" and method != "GET" and rest.startswith("sku/featuredcards/"):
        return buy_featured(state, rest.rpartition("/")[2])
    if key == "commerce" and method != "GET" and rest.partition("/")[2] in PACKS:
        return buy_pack(state, rest.partition("/")[2])
    if key == "commerce" and rest in ("sku/wheel", "sku/superwheel"):
        name = rest.partition("/")[2]
        if method != "GET":
            return spin(state, name)
        return {"price": 0, "rewards": [{"prizeType": 0, "value": v} for v in wheel_prizes(name)]}
    if key == "quests":
        return {"questlist": quest_list(state)}
    if key == "locker":
        locker = state.setdefault("locker", {})
        if method != "GET" and rest.startswith("pop"):     # the game has shown these
            for item in next(iter(body.values()), []) if isinstance(body, dict) else body:
                locker.pop(item, None)
            return {"locker": []}       # this reply wants a list
        return {"locker": locker}       # the game crashes if this is missing
    if key == "audioAssets":
        # The sound banks are already in the game data, so there is nothing to download.
        return {"version": "1", "baseCDNPath": "", "bundlesToDownload": {}}
    if key == "localization":
        return STRINGS
    if key == "friends":
        # The game crashes if these lists are missing.
        return {"friends": [], "invites": [], "presence": []}
    if key == "stats":
        if rest.startswith("status"):
            # After a battle the game asks this every few seconds until the match record counts as
            # processed, and sits on the victory screen until then. The reply's field names are
            # not known (the game's code only shows it reads a "status" response), so give the
            # likely ones; fields the game does not read are ignored.
            return {"id": "local", "matchid": "local", "matchId": "local", "status": "Complete",
                    "state": "Complete", "complete": True, "completed": True, "isDone": True,
                    "done": True}
        return {"id": "local"}
    return None


def scan_request(method, path, body, state):
    """The webcam card scanner's own page. Returns (content type, bytes)."""
    names = scan.catalogue(CARDS, STRINGS)
    # Skylander cards are recognised too; scanning one unlocks that Skylander.
    skylanders = {i: STRINGS.get(c.get("characterlockey", ""), "")
                  for i, c in CHARACTERS.items() if c.get("IsPlayable")}
    names.update({i: n for i, n in skylanders.items() if n})

    def cards(ids):
        return [{"id": i, "name": names[i] + (" (Skylander)" if i in skylanders else "")} for i in ids]

    if path == "scan":
        return "text/html; charset=utf-8", (HERE / "scan.html").read_bytes()
    reply = {"error": "Unknown request."}
    if path == "scan/cards":
        reply = {"cards": cards(sorted(names, key=names.get))}
    elif path == "scan/read" and method == "POST":
        try:
            reply = {"cards": cards(scan.match(scan.read_text(body["image"]), names))}
        except Exception as error:      # shown on the page
            reply = {"error": str(error)}
    elif path == "scan/add" and method == "POST" and body.get("id") in names:
        # No serial number here, so every press counts as another printed copy.
        outcome = scan_card(state, "register", {"targetName": next(
            (n for n, d in GAME.get("artargets", {}).items() if d == body["id"]), None),
            "serial": str(uuid.uuid4())})
        write_save(state)
        reply = {"owned": outcome["cardLevel"]}
    return "application/json", json.dumps(reply).encode()


class Handler(BaseHTTPRequestHandler):
    def send_scan(self, path, body, state):
        # Only the scan page itself may post, not other websites open in the browser.
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{self.headers.get('Host')}":
            self.send_error(403)
            return
        kind, data = scan_request(self.command, path, body, state)
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_request(self):
        parts = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", "replace")
        try:
            body = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            body = {}

        path = parts.path.strip("/")
        reply = None
        state = load_save()
        if path == "scan" or path.startswith("scan/"):
            self.send_scan(path, body, state)
            return
        if path.endswith("config"):
            reply = config(f"http://{self.headers.get('Host')}")
        elif path.startswith("api/"):
            key, _, rest = path[4:].partition("/")
            try:
                reply = route(self.command, key, rest.strip("/"), body, state)
            except (AttributeError, KeyError, TypeError) as error:
                print("Bad request body:", error)
            if reply is not None and self.command != "GET":
                write_save(state)

        handled = reply is not None
        with LOG.open("a", encoding="utf-8") as log:
            log.write(f"{time.strftime('%F %T')} {self.command} {self.path} "
                      f"{'ok' if handled else 'UNHANDLED'} {raw[:2000]}\n")

        data = json.dumps(reply if handled else {}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("bh-config-valid", "True")   # the game compares case-sensitively
        self.send_header("bh-config-version", "1")
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_DELETE = handle_request


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--host", default="127.0.0.1")
    args.add_argument("--port", type=int, default=8080)
    options = args.parse_args()
    print(f"Serving on http://{options.host}:{options.port} "
          f"({len(CARDS)} cards, {len(CHARACTERS)} characters)")
    ThreadingHTTPServer((options.host, options.port), Handler).serve_forever()
