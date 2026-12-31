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
import threading
sys.path.insert(0, str(Path(__file__).parent))   # -I leaves this folder out
import scan
import set_vuforia_key

HERE = Path(__file__).parent
SAVE = HERE / "save.json"
LOG = HERE / "requests.log"
SAVE_LOCK = threading.Lock()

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
    # Not offered on the first day (see first_day()): every video shows the first tutorial paying only
    # its 50-coin mission bonus. From the second day on it is ours (150 coins is a guess).
    "story": (1, 150, "STORY TIME", "Win a story mission you have not beaten yet."),
    "spin": (1, 50, "SPIN TO WIN", "Spin the daily wheel."),
    "shop": (1, 50, "NEW CARDS", "Get a card or pack from the store."),
    # The next ones are the real game's quests, read from videos and screenshots ("Get 3 wins" 500 coins,
    # "Get 4 wins with any Skylander of AIR element" 80, "Get 5 wins with STORMBLADE" 100, "Play 7 relics" 70,
    # "Play 50 spells": the coins of the last one are a guess). Which quests are drawn each day is a guess.
    "wins": (3, 50, "WINS", "Get 3 wins"),     # 50 coins in a later screenshot (earlier notes said 500)
    "relics": (7, 70, "PLAY RELICS", "Play 7 relics"),
    "spells": (50, 60, "PLAY SPELLS", "Play 50 spells"),     # 60 coins in a screenshot
    "gear": (10, 70, "PLAY GEAR", "Play 10 gear cards"),     # seen in a screenshot, 70 coins
    "kos": (5, 40, "KNOCKOUT", "KO 5 enemies"),
    "damage": (3000, 50, "DAMAGE", "Do 3000 damage"),
    "healing": (1000, 50, "HEALING", "Heal 1000 health"),
    "cost5": (5, 40, "CARD COST", "Play 5 cards that cost 5 Energy"),
}
QUEST_ELEMENTS = ("AIR", "EARTH", "FIRE", "LIFE", "MAGIC", "TECH", "UNDEAD", "WATER")
for _element in QUEST_ELEMENTS:
    QUESTS[f"wins_{_element}"] = (4, 80, "WINS", f"Get 4 wins with any Skylander of {_element} element")
# "Get 5 wins with <Skylander>": one per Skylander, the text is filled in by game_strings().
for _id, _character in CHARACTERS.items():
    if str(_character.get("element", "")).upper() in QUEST_ELEMENTS:
        QUESTS[f"charwins_{_id}"] = (5, 100, "CHARACTER WINS", "")
# Kinds drawn from for the three daily quests (one variant is picked for the element and Skylander kinds).
QUEST_KINDS = ["story", "spin", "shop", "wins", "relics", "spells", "gear", "kos", "damage", "healing", "cost5", "wins_element", "charwins"]


# Menu labels missing from the game's partial English file.
MENU_TEXT = {
    "mainmenu_play": "PLAY", "mainmenu_play_mode_text": "PLAY", "mainmenu_story": "STORY",
    "mainmenu_vs": "VS", "mainmenu_scan": "SCAN OFF", "mainmenu_store": "SHOP",
    "mainmenu_collection": "COLLECTION", "mainmenu_quest": "QUESTS",
    "mainmenu_tutorial": "TUTORIAL", "mainmenu_daily_spin": "DAILY SPIN",
    # Advanced Training mission 5, from a video. Here, not in ui_text.json: the game files hold a placeholder.
    "tutorial_mission_5_new": "RANKING",
    "tutorial_mission_5_desc_new": "Your characters can attack, gain XP, and grow in power. I'll show you how!",
    "spin_available": "FREE SPIN AVAILABLE",     # main menu wheel button, as in a gameplay video
    **{f"tutorial_mission_{n}{suffix}": f"TUTORIAL {n}" for n in (1, 2, 3, 4) for suffix in ("", "_new")
       if not (suffix and n in (1, 2, 3, 4))},    # named in ui_text.json (CARDS & ATTACKING, SWAPPING, GEAR, RELICS)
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
        if quest.startswith("charwins_"):
            who = CHARACTERS[quest[len("charwins_"):]].get("characterlockey", "")
            task = "Get 5 wins with " + str(merged.get(who) or title(who.removesuffix("_name"))).upper()
        merged[f"quest_{quest}_title"], merged[f"quest_{quest}_desc"] = name, task
    # Skylander names in capitals everywhere, as the real store page printed them (SPYRO, SNAP SHOT, STORMBLADE).
    # The game files' own English has some in mixed case ("Trigger Happy", "Hex"), our stand-ins are capitals.
    for character in GAME["characters"].values():
        key = (character or {}).get("characterlockey", "")
        if isinstance(merged.get(key), str):
            merged[key] = merged[key].upper().replace("SPIT FIRE", "SPITFIRE")
    merged["quest_advanced_training_title"] = "ADVANCED TRAINING"
    merged["quest_advanced_training_desc"] = "Complete Advanced Training"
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
        if stem.endswith(("hothead_obsidian", "hothead_venting", "triggerhappy_highnoon")):
            return None    # their power differs from the original's, so the website text is wrong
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

# What a new player owns after the tutorial, from a gameplay video: the collection counter read
# 33 / 300, which was these 30 element-less cards (one copy each, a full 30-card deck) and three
# Skylanders. Set REAL_START to False to give the old, larger set that the forced tutorial decks use.
REAL_START = True
REAL_STARTER_CARDS = [
    "INTIMIDATE", "VACCINATE", "BAIT", "ENTANGLE", "HEARTY MEAL", "JAB", "RAWHIDE BUCKLER", "SMASH",
    "SUDDEN SWARM", "TRAINING SWORD", "ARKEYAN ICE CHEST", "MEDIVAC", "PORTAL RUPTURE", "SCRY", "SHUSH",
    "EXER-SIZE", "HIT THE BOOKS", "MINING 101", "SHAMAN'S SALVE", "STUMBLE", "ARCHER'S VOLLEY", "CHARGE",
    "POTION OF POWER", "WALLOP", "DUSTY MEGAPHONE", "SNACK ATTACK", "SNIPE", "RESTORING RAY", "STOMP",
    "EON'S JUDGEMENT"]
# Two videos gave Trigger Happy and Spitfire plus a different third (Jet-Vac, Pop Fizz), so the third is
# drawn at random for each new save (any other playable Skylander; why it differs is unknown) and kept in
# the save as "starter_third". A save made before this has no such field and keeps Jet-Vac.
REAL_STARTER_CHARACTERS = ["TRIGGER HAPPY", "SPITFIRE"]
DEFAULT_THIRD = "JET-VAC"
if REAL_START:
    _cards = {STRINGS.get(c.get("CardName", "")): i for i, c in CARDS.items()
              if c.get("IsCollectable") and c.get("Element") == "NONE"}
    _chars = {STRINGS.get(c.get("characterlockey", ""), "").upper(): i for i, c in CHARACTERS.items() if c.get("IsPlayable")}
    STARTER_CARDS = {_cards[n] for n in REAL_STARTER_CARDS}
    STARTER_CHARACTERS = {_chars[n] for n in REAL_STARTER_CHARACTERS}
    OLD_THIRD = _chars[DEFAULT_THIRD]
    THIRD_CHOICES = sorted(set(_chars.values()) - STARTER_CHARACTERS)
else:
    OLD_THIRD, THIRD_CHOICES = None, []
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
    # A new player starts with no coins (a video showed 590 after the first missions: 50 + 10 + 10 + 500
    # from their rewards, and a little more) and with their starter cards flagged "New!".
    state = {"name": "Portal Master", "coins": 0, "decks": {}, "missions": {}, "tutorials": {}}
    if not SAVE.exists():
        if REAL_START:
            state["starter_third"] = random.choice(THIRD_CHOICES)
            state["new"] = {i: int(time.time())
                            for i in STARTER_CARDS | STARTER_CHARACTERS | {state["starter_third"]}}
        else:
            state["new"] = {}
    if SAVE.exists():
        state.update(json.loads(retry_file(lambda: SAVE.read_text(encoding="utf-8"))))
    return state


def write_save(state):
    tmp = SAVE.with_suffix(".tmp")
    retry_file(lambda: tmp.write_text(json.dumps(state, indent=1), encoding="utf-8"))
    retry_file(lambda: os.replace(tmp, SAVE))


# Levels run to 20: a forum post (2016) says a duplicate of a card "at level 20 already" gave 60 coins, and the
# game's collection shows a special "prestige" level badge above level 10 (level / 10 > 1 in its code).
MAX_LEVEL = 20
# Copies (scanned or from packs and the wheel) raise a card only to level 10; coins and tickets take it on to 20.
# The game's own scan status for that is OWNEDTENCOPIES ("ten of this card"), and a forum post (2016) says that
# "if you have a card level 10 or more, you get coins back when you get them virtually in a pack or spin".
SCAN_LEVEL_CAP = 10
# Coins for such a copy: 60 (another post, about Pop Fizz at level 20; whether it depends on rarity is unknown).
# "You get even more back if gold": a gold card gives GOLD_DUPLICATE_COINS (the amount is a guess).
# Added to the coins without a notice of its own.
DUPLICATE_COINS = 60
GOLD_DUPLICATE_COINS = 120
DECK_SIZE = 30
NEUTRAL_SHARE = 10      # of those, how many are element-less cards (a guess)
# Coins to level up once, the same at every level (gameplay videos: Spit Fire, common, 100 at
# levels 1, 2 and 3; Jet-Vac, rare, 150 at level 1). Epic and ultimate are guesses.
LEVEL_PRICE = {"common": 100, "rare": 150, "epic": 200, "ultimate": 600}   # ultimate 600 seen in a video (Flashwing, level 2); the rest are guesses

# Magic tickets. The meter fills from scanning physical epic or ultimate cards and from buying
# coins; each full meter gives one ticket. A ticket unlocks or levels any card of its rarity or
# lower. ALL NUMBERS BELOW ARE GUESSES: the videos only showed that ultimate gives more than epic.
RARITIES = ["common", "rare", "epic", "ultimate"]
METER_AS_FRACTION = True            # False: send raw points (the tube showed full at 10)
TICKET_METER = 300                  # points for one ticket (the game may show this as a percentage)
# True: any scan counts, even the same printed card again or one whose serial the camera could not
# read: a new card unlocks, one you own gains a level. False: each printed card (serial) counts once.
ALLOW_REPEAT_SCANS = True
# The game's CheckCardStatus enum (read from its code): OWNED 0, CLAIMED 1, AVAILABLE 2, OWNEDTENCOPIES 3.
# card/register must answer AVAILABLE (2) for the game to run the new-card animation; any other
# status shows "You have already added this card". Answering with the number 2 (and 1, 0) still gave
# that message because the key was wrong (see scan_card), so SCAN_STATUS_AS_TEXT sends the enum's name ("AVAILABLE") instead, as the wheel
# prize names are sent. Set it to False to go back to numbers.
SCAN_REGISTERED_STATUS = 2
SCAN_STATUS_AS_TEXT = True
SCAN_STATUS_NAMES = {0: "OWNED", 1: "CLAIMED", 2: "AVAILABLE", 3: "OWNEDTENCOPIES"}
SCAN_POINTS = {"epic": 75, "ultimate": 150}    # points for scanning a new physical card: an epic fills a little, an ultimate the whole meter (a user's guess)
# The game's GoldenPointReward (read from its code): previousProgress, newProgress, ticketEarned, ticketReward,
# nextTicket. It is sent as a locker reward, under details "goldenpoints", to animate the meter filling.
# Its exact layout (a list like "gold" or one object) is unverified: flip GOLDEN_POINTS_AS_LIST if it fails.
GOLDEN_POINTS_AS_LIST = True
COIN_PURCHASE_POINTS = 10           # per coin purchase; unused, since real-money purchases are blocked
FIRST_NEXT_TICKET = "ultimate"      # the scan screen's meter was headed ULTIMATE in a video
NEW_EXPIRY_SECONDS = 3 * 3600       # see mark_new()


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


def meter_fraction(points):
    """The meter as the game seems to read it: 0 to 1 (sent as 10 points it showed the tube completely full)."""
    return round(points / TICKET_METER, 3) if METER_AS_FRACTION else points


def ticket_inventory(state):
    return {"playerId": "local", "nextTicket": state.get("next_ticket", FIRST_NEXT_TICKET),
            "goldenPointsProgress": meter_fraction(state.get("ticket_points", 0)),
            **{f"{r}Tickets": n for r, n in tickets(state).items()}}


# The kind of the next ticket is drawn at random each time one is earned: a forum post (2016) says "when you get
# it the next one rolls", and a video went from an ultimate ticket to a rare one. "You can get ultimates but you
# need to fill it up quite a few times", so the rarer kinds come less often (the weights are a guess).
NEXT_TICKET_WEIGHTS = {"common": 40, "rare": 30, "epic": 20, "ultimate": 10}


def add_ticket_points(state, points):
    """Fill the meter; each time it is full, the next ticket in the cycle is earned."""
    state["ticket_points"] = state.get("ticket_points", 0) + points
    while state["ticket_points"] >= TICKET_METER:
        state["ticket_points"] -= TICKET_METER
        kind = state.get("next_ticket", FIRST_NEXT_TICKET)
        tickets(state)[kind] = tickets(state).get(kind, 0) + 1
        state["next_ticket"] = random.choices(RARITIES, [NEXT_TICKET_WEIGHTS[r] for r in RARITIES])[0]


def spend_ticket(state, def_id, wanted=None):
    """Use the lowest ticket that covers the card's rarity. Returns the kind, or None."""
    need = RARITIES.index(rarity_of(def_id)) if rarity_of(def_id) in RARITIES else 1
    kinds = [wanted] if wanted in RARITIES else RARITIES[need:]
    for kind in kinds:
        if RARITIES.index(kind) >= need and tickets(state).get(kind, 0) > 0:
            tickets(state)[kind] -= 1
            return kind
    return None


# A card's look follows its level: silver from level 10, gold at level 20. 2016 forum posts: "Levelling up does
# nothing until you reach 10, then you get a Silver animated card. I think 20 just changes the border to gold",
# and players spoke of "leveling our cards to silver/gold". It fits the game: the wheel's level-10 prize gave a
# silver card, and the collection always shows a gold card at level 20 with a full bar.
SILVER_LEVEL = 10
GOLD_LEVEL = 20


def card_variant(state, def_id):
    """The frame the game draws: "None" (standard), "Silver" or "Gold" (BattleMode.CardVariant in the
    game's code; the silver and gold frames ship with the game), from the card's level."""
    level = (state or {}).get("levels", {}).get(def_id, 1)
    return "Gold" if level >= GOLD_LEVEL else "Silver" if level >= SILVER_LEVEL else "None"


def xp_info(def_id, count=1, state=None):
    level = (state or {}).get("levels", {}).get(def_id, 1)
    return {
        "defId": def_id, "playerId": "local", "level": level, "earnedXp": 100, "maxXp": 100,
        "heroicLevel": 0, "levelUpPrice": level_price(def_id, level), "cardVariant": card_variant(state, def_id),
        "isNew": is_new(state or {}, def_id),
        "purchaseDate": "0", "ownership": {"owned": {"digitalCount": count, "physicalCount": 0}},
    }


def skylanders_level(state):
    """The "SKYLANDERS LEVEL" badge on the realm and mission screens. A guess: the sum of the levels of
    the Skylanders you own (the videos showed 3 with three level-1 Skylanders, later 8). It is sent as
    "characterScore", the only player-data field that fits; whether the game shows that field is unverified."""
    return sum(state.get("levels", {}).get(c["defId"], 1) for c in owned_characters(state))


def card_copies(state, def_id):
    """One (before REAL_START: three) of each starter card, plus a copy for every unlock or store purchase."""
    base = (1 if REAL_START else 3) if def_id in STARTER_CARDS else 0
    return base + state.get("extra", {}).get(def_id, 0)


def owned_cards(state):
    owned = [(i, card_copies(state, i)) for i, c in CARDS.items() if c.get("IsCollectable")]
    return [xp_info(i, n, state) for i, n in owned if n > 0]


def owns_character(state, def_id):
    third = state.get("starter_third", OLD_THIRD)
    return def_id in STARTER_CHARACTERS or def_id == third or def_id in state.get("unlocked", [])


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


# ---- Silver and gold printed cards ---------------------------------------------------------------
# The scan tells the server only which card it saw, never its look, and the game does not recognise a silver or
# gold printing at all (its scan targets are the standard printings; a silver Pop Fizz on a phone screen was
# never found). So the player picks the look on the page /scan/foil before scanning: the next card registered
# comes silver (level 10 or more) or gold (level 20), then the switch goes back to normal. Kept in the save as
# `scan_look`. A 2016 forum post: printed foils "just have max level when you scan them".
SCAN_LOOKS = ("None", "Silver", "Gold")


def scanned_look(state):
    """The look picked for the next scan ('None', 'Silver' or 'Gold'); used up by this scan."""
    return state.pop("scan_look", "None")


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
    seen = serial in scanned and not ALLOW_REPEAT_SCANS
    if not known or seen:
        status = status_owned          # not a card we know, or this very card was scanned before
    elif owns(state, def_id) and state.get("levels", {}).get(def_id, 1) >= SCAN_LEVEL_CAP:
        status = status_ten_copies
    else:
        status = status_available
    level = state.get("levels", {}).get(def_id, 1)
    def shown(code):
        return SCAN_STATUS_NAMES[code] if SCAN_STATUS_AS_TEXT else code
    if action == "check":
        return {"status": shown(status)}
    registered = False
    if status == status_available:
        registered = True
        if serial not in scanned:
            scanned.append(serial)
        if owns(state, def_id):
            level_up(state, def_id)
        else:
            unlock(state, def_id)
        set_variant(state, def_id, scanned_look(state))
        level = state.get("levels", {}).get(def_id, 1)
        points = SCAN_POINTS.get(rarity_of(def_id), 0)
        if points:
            before, owned_before = state.get("ticket_points", 0), dict(tickets(state))
            add_ticket_points(state, points)
            earned = [r for r, n in tickets(state).items() if n > owned_before.get(r, 0)]
            fill = {"previousProgress": meter_fraction(before), "newProgress": meter_fraction(state.get("ticket_points", 0)),
                    "ticketEarned": bool(earned), "ticketReward": earned[0] if earned else "",
                    "nextTicket": state.get("next_ticket", FIRST_NEXT_TICKET)}
            state.setdefault("locker", {})[str(uuid.uuid4())] = reward(
                {"goldenpoints": [fill] if GOLDEN_POINTS_AS_LIST else fill})
    if registered:
        status = SCAN_REGISTERED_STATUS
    # RegisterCardResponse reads its status from the JSON key "checkCardStatus" (found in the game's
    # code); CheckCardResponse uses "status". Sending "status" here left it at OWNED every time.
    return {"checkCardStatus": shown(status), "cardDefId": def_id or "", "cardLevel": level}


def config(base):
    return {
        "version": "1", "force_upgrade": False, "use_remote_assets": False,
        # The scan screen compares this with "hq" (read from the game's code): anything else counts as
        # a low-end phone, which hides the Quick Mode switch and skips the new-Skylander tunnel animation.
        "device_quality": "hq", "definition_version": 1,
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


def team_can_use(card, wanted):
    """A character card (LimitedToCharacter, e.g. Scorncrow for Stealth Elf) only fits a deck whose team
    has that Skylander; the game will not let anyone else play it."""
    limited = CARDS.get(card, {}).get("LimitedToCharacter") or []
    return not limited or any(who in limited for who in wanted)


def story_deck(state, wanted):
    """The deck for a battle where the player has only picked Skylanders: 30 cards at random from
    the cards they own (up to three copies of each), shuffled because the game draws in the order
    it is given. Only element-less cards and cards of the three Skylanders' own elements, as in
    gameplay videos: a team of Undead, Air and Earth Skylanders drew only element-less cards
    (their owner probably had no cards of those elements), while a team of Life, Undead and
    Earth Skylanders drew cards of those elements. The real rule is not known. If fewer than 30
    cards qualify, their other cards fill the rest, then the Skylanders' starter decks."""
    elements = {"NONE"} | {str(CHARACTERS.get(who, {}).get("element", "")).upper() for who in wanted}
    owned = [i for i, c in CARDS.items() if c.get("IsCollectable") and card_copies(state, i) > 0
             and team_can_use(i, wanted)]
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


# Mission ids of the tutorial battles (basic and advanced training). They give their mission bonus
# but never count for the daily "win a story mission" quest.
TUTORIAL_MISSIONS = {m["id"] for k, m in GAME["missions"].items() if m and k.startswith("tutorial_mission")}


def first_day(state):
    """True on the day the save was made (the first playthrough). A save from before this field takes
    the day it is first looked at."""
    return state.setdefault("first_day", date.today().isoformat()) == date.today().isoformat()


def basic_training_done(state):
    """Both basic training battles (tutorial missions 1 and 2) have been won."""
    ids = [m["id"] for k, m in GAME["missions"].items() if m and k in ("tutorial_mission_1", "tutorial_mission_2")]
    return bool(ids) and all(state["missions"].get(i, 0) >= 1 for i in ids)


def day_quests(state):
    """The three daily quests, drawn once per day (seeded by the date): a random three of the kinds in
    QUEST_KINDS, with a random element or an owned Skylander for the kinds that need one. The story quest is
    not offered on the first day (see first_day()). A set drawn before a day roll-over is kept all day."""
    quests = state.setdefault("quests", {})
    today = date.today().isoformat()
    if quests.get("date") != today:
        quests.clear()
        quests.update({"date": today, "done": {}})
    if "set" not in quests:
        rng = random.Random(today + str(state.get("first_day", "")))
        kinds = [k for k in QUEST_KINDS if not (k == "story" and first_day(state))]
        owned = sorted(i for i in CHARACTERS if f"charwins_{i}" in QUESTS and owns_character(state, i))
        if not owned:
            kinds = [k for k in kinds if k != "charwins"]
        chosen = []
        for kind in rng.sample(kinds, min(3, len(kinds))):
            if kind == "wins_element":
                kind = "wins_" + rng.choice(QUEST_ELEMENTS)
            elif kind == "charwins":
                kind = "charwins_" + rng.choice(owned)
            chosen.append(kind)
        quests["set"] = chosen
    return {q: QUESTS[q] for q in quests["set"] if q in QUESTS}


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


def autofill_deck(state, wanted):
    """The deck-builder's AUTO FILL. Only one case is known: with just the 30 starter cards (all
    element-less) it listed them all, one copy each, by energy cost and then name. Beyond that the real
    rule is unknown; the guess keeps the story decks' mix (NEUTRAL_SHARE element-less cards, the rest
    cards of the team's elements), one copy each, always in the same order, topped up from the other lists."""
    elements = {str(CHARACTERS.get(who, {}).get("element", "")).upper() for who in wanted}
    owned = [i for i, c in CARDS.items() if c.get("IsCollectable") and card_copies(state, i) > 0
             and team_can_use(i, wanted)]
    def ordered(ids):
        return sorted(ids, key=lambda i: (CARDS[i].get("GemCost", 0), STRINGS.get(CARDS[i].get("CardName", ""), "")))
    neutral = ordered(i for i in owned if CARDS[i].get("Element") == "NONE")
    matching = ordered(i for i in owned if CARDS[i].get("Element") in elements)
    other = ordered(i for i in owned if CARDS[i].get("Element") not in elements | {"NONE"})
    deck = matching[:DECK_SIZE - NEUTRAL_SHARE] + neutral[:NEUTRAL_SHARE]
    deck += (matching[DECK_SIZE - NEUTRAL_SHARE:] + neutral[NEUTRAL_SHARE:] + other)[:DECK_SIZE - len(deck)]
    return ordered(deck)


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
            card_ids = autofill_deck(state, wanted) if body.get("autofill") else story_deck(state, wanted)
            counts = {}
            for i in card_ids:
                element = str(CARDS.get(i, {}).get("Element"))
                counts[element] = counts.get(element, 0) + 1
            with LOG.open("a", encoding="utf-8") as log:
                log.write(f"{time.strftime('%F %T')} DECK built for the team, cards by element: {counts}\n")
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


# The daily wheel's 10 slots, clockwise from the 50-coin slot, as seen in a full-wheel screenshot:
# coins 50, blue pack, four grey cards, the blue pack with the Battlecast logo, blue pack, a grey card with a
# small gold "10" badge, coins 20. Grey slots give ONE card each (confirmed in a video); the three blue slots
# are packs (so a pack holds BOOSTER_CARDS random cards here; the plain blue ones may hold fewer). Which card or
# pack each one gives is not known. The "10" badge is the wheel's silver-foil label, which the game's code shows on
# CARD_*_SILVER prizes; a video (2026-12-19) showed that slot give Root as a silver card with LEVEL UP to 10, so it is
# a silver common card raised to level 10 (`SILVER_PRIZE_LEVEL`). An earlier video gave a different order; this one
# shows every slot. The prize type names are the game's own.
WHEEL_SLOTS = [("COIN", 50), ("PACK", 0), ("CARD_COMMON", 0), ("CARD_COMMON", 0), ("CARD_COMMON", 0),
               ("CARD_COMMON", 0), ("PACK", 0), ("PACK", 0), ("CARD_COMMON_SILVER", 0), ("COIN", 20)]
# The super spin (day 5) has 10 slots, seen in a video: four grey cards (three with the "10" level crest), three
# blue cards (one with the crest), one purple card, one gold card and one pack with the Battlecast logo. The colours
# are the ticket colours: grey common, blue rare, purple epic, gold ultimate. The game has these prize types
# (CARD_COMMON, CARD_RARE, CARD_EPIC, CARD_ULTIMATE, also _SILVER and _GOLD). The "10" crest is the silver-foil label
# (see WHEEL_SLOTS): those slots give a silver card raised to level 10, the others one card of that rarity. Order is a guess.
# Order as in a clearer screenshot (2026-12-18), clockwise from the gold card (the wheel draws its slots in this order; which
# slot the game puts first is a guess): gold, grey, grey "10", blue, Battlecast pack, grey "10", grey "10", blue, blue "10",
# purple. In an earlier video the pack slot gave a fan of cards with a Skylander card among them.
SUPER_WHEEL_SLOTS = [("CARD_ULTIMATE", 0), ("CARD_COMMON", 0), ("CARD_COMMON_SILVER", 0), ("CARD_RARE", 0), ("PACK", 0),
                     ("CARD_COMMON_SILVER", 0), ("CARD_COMMON_SILVER", 0), ("CARD_RARE", 0), ("CARD_RARE_SILVER", 0),
                     ("CARD_EPIC", 0)]
# A silver or gold wheel prize: the card in that look, raised to this level if it is lower (silver: a video;
# gold prizes are not on our wheels, and would get the same level, a guess).
SILVER_PRIZE_LEVEL = 10


def midnight():
    """Tonight's midnight as seconds since 1970."""
    today = date.today() + timedelta(days=1)
    return int(time.mktime(today.timetuple()))


# The daily wheel comes back COOLDOWN_SECONDS after the free spin (the free pack: FREE_PACK_COOLDOWN). Videos showed both
# timers at the same 11h 30min (the pack after claiming it, the wheel with its spin still waiting), so
# the 12 hours are a guess from that; the featured cards, quests and the wheel's day streak stay on local days.
COOLDOWN_SECONDS = 12 * 3600
# The free pack has its own, shorter timer: a video showed "FREE PACK IN: 4h 0min" right after the player
# claimed it (2026-12-19). The earlier 11h 30min readings were probably not taken right after claiming.
FREE_PACK_COOLDOWN = 4 * 3600
# While the free spin is waiting for its timer, the wheel can still be spun for coins (seen in a screenshot
# of the real game: 50 coins; the user also played it). Only the timer brings the free spin back. Whether the
# real price went up after each paid spin is unknown; here it stays 50.
PAID_SPIN_PRICE = 50


def wheel_today(state):
    """Today's spin record. "day" counts 0-4 over consecutive days; 4 is the super spin."""
    wheel = state.get("wheel", {})
    today = date.today()
    if wheel.get("date") != today.isoformat():
        in_a_row = wheel.get("date") == (today - timedelta(days=1)).isoformat() and wheel.get("spins")
        day = (wheel.get("day", 0) + 1) % 5 if in_a_row else 0
        wheel = state["wheel"] = {"date": today.isoformat(), "day": day, "spins": 0, "next": wheel.get("next", 0)}
    return wheel


def wheel_status(state):
    wheel = wheel_today(state)
    used = time.time() < wheel.get("next", 0)       # one free spin, then paid spins until COOLDOWN_SECONDS pass
    later = int(wheel.get("next", 0)) if used else int(time.time()) + COOLDOWN_SECONDS
    return {
        "canSpinWheel": True, "freeSpinTaken": used,
        "hasSuperSpin": wheel["day"] == 4 and not used,
        "consecutiveSpin": wheel["day"] + used, "nextSpinPrice": spin_price(state),
        "nextSpinAvailable": later, "alertTime": later,
    }


def spin_price(state):
    """0 while the free spin is waiting, else PAID_SPIN_PRICE coins."""
    return PAID_SPIN_PRICE if time.time() < wheel_today(state).get("next", 0) else 0


def wheel_prizes(name):
    """The slots shown on the wheel: (prize type, coins) pairs."""
    if name == "superwheel":
        return SUPER_WHEEL_SLOTS
    return WHEEL_SLOTS


def reward(details):
    """A reward to show on screen; the game skips any without the REWARD type."""
    return {"type": "REWARD", "createTime": int(time.time()), "details": details}


def duplicate(state, def_id):
    """Another copy of a card or Skylander you own: one level up below level 10 (SCAN_LEVEL_CAP), coins from then on."""
    if state.get("levels", {}).get(def_id, 1) >= SCAN_LEVEL_CAP:
        state["coins"] += GOLD_DUPLICATE_COINS if card_variant(state, def_id) == "Gold" else DUPLICATE_COINS
    else:
        level_up(state, def_id)


def grant_cards(state, cards):
    """Add one copy of each card, flagging those that are new. A card you already own also gains a
    level (a video showed a pack card with a LEVEL UP banner and level 10, like a duplicate scan; that it
    is one level per duplicate is a guess)."""
    extra = state.setdefault("extra", {})
    for card in cards:
        if card_copies(state, card) == 0:
            mark_new(state, card)
        else:
            duplicate(state, card)
        extra[card] = extra.get(card, 0) + 1


# A pack can hold a Skylander card too (a video's Advanced Training pack of 8 had one, Rip Tide).
# A new Skylander is unlocked at level 1; one you own gains a level, like a duplicate scan. One sample
# only: the chance per card is a guess.
SKYLANDER_CHANCE = 0.12
# Silver and gold cards (the game draws them with silver or gold frames, `card_variant()`). The game's code
# has silver and gold card prizes on the wheel; that store packs could hold them too is our choice, and both
# chances per card are guesses (the real Booster Pack screen promised a "Chance for Silver and Gold versions").
# Each card of a bought pack (booster or battle pack), the free pack and the wheel, Skylanders included, rolls
# once: gold first, then silver. As the look follows the level, a silver card arrives at level 10 or more and a
# gold one at level 20; a card already higher keeps its level.
FOIL_CHANCES = (("Gold", 0.02), ("Silver", 0.04))


def set_variant(state, def_id, variant):
    """Give the player this card in this look, by raising it to the look's level (never lowering it)."""
    floor = {"Silver": SILVER_LEVEL, "Gold": GOLD_LEVEL}.get(variant)
    if floor:
        levels = state.setdefault("levels", {})
        levels[def_id] = max(levels.get(def_id, 1), min(floor, MAX_LEVEL))


def roll_foil(state, def_id):
    """Maybe make this card silver or gold for the player; returns the look rolled ("None" if neither)."""
    roll, edge = random.random(), 0.0
    for variant, chance in FOIL_CHANCES:
        edge += chance
        if roll < edge:
            set_variant(state, def_id, variant)
            return variant
    return "None"


def open_pack(state, count, skylanders=True, one_new_skylander=False, slots=None, foils=False, fill=None):
    """Draw `count` different cards (some may be Skylanders), give them to the player and return the
    reward details to show. Skylanders are shown as "character" entries (the layout is unverified).
    one_new_skylander: the last card is a Skylander the player does not own yet (the Advanced Training pack).
    slots: guaranteed cards, each a tuple of allowed rarities (the Booster Pack: one epic or ultimate, two
    rare); they come first, the remaining slots are random.
    foils: each card may come silver or gold (`roll_foil()`).
    fill: rarities allowed for the cards after the guaranteed slots (store packs: commons only)."""
    pool = shop_cards()
    heroes = [i for i, c in CHARACTERS.items() if c.get("IsPlayable")]
    entries, cards = [], []
    if one_new_skylander:
        skylanders, count = False, count - 1
    for number in range(count):
        if slots and number < len(slots):
            allowed = [c for c in pool if rarity_of(c) in slots[number] and c not in cards]
            card = random.choice(allowed or [c for c in pool if c not in cards])
            cards.append(card)
            entries.append({"card": card_instance(card)})
        elif skylanders and random.random() < SKYLANDER_CHANCE:
            hero = random.choice(heroes)
            if owns_character(state, hero):
                duplicate(state, hero)
            else:
                unlock(state, hero)
            if foils:
                roll_foil(state, hero)
            entries.append({"character": card_instance(hero, state)})
        else:
            free = [c for c in pool if c not in cards]
            card = random.choice([c for c in free if not fill or rarity_of(c) in fill] or free)
            cards.append(card)
            entries.append({"card": card_instance(card)})
    if one_new_skylander:
        hero = random.choice([i for i in heroes if not owns_character(state, i)] or heroes)
        if owns_character(state, hero):
            level_up(state, hero)
        else:
            unlock(state, hero)
        entries.append({"character": card_instance(hero)})
    grant_cards(state, cards)
    if foils:
        for card in cards:
            roll_foil(state, card)
    for entry in entries:
        if "card" in entry:
            entry["card"] = card_instance(entry["card"]["defId"], state)
    return {"cards": entries}


def spin(state, name):
    wheel = wheel_today(state)
    price = spin_price(state)
    if price:      # a paid spin: the normal wheel, the free spin's timer is left alone
        if state["coins"] < price:
            return {}
        state["coins"] -= price
        name = "wheel"
    else:
        wheel["next"] = int(time.time()) + COOLDOWN_SECONDS
    slots = wheel_prizes(name)
    index = random.randrange(len(slots))
    kind, coins = slots[index]
    wheel["spins"] = 1
    advance_quest(state, "spin")
    if kind == "COIN":
        state["coins"] += coins
        details = {"gold": [{"goldAmount": coins, "reason": "DAILY SPIN"}]}
    else:
        if kind == "PACK":
            details = open_pack(state, BOOSTER_CARDS, True, foils=True)
        else:      # CARD_<RARITY>, or CARD_<RARITY>_SILVER / _GOLD: one card of that rarity
            rarity, _, look = kind.partition("_")[2].partition("_")
            details = open_pack(state, 1, False, slots=[(rarity.lower(),)], foils=not look)
            if look:
                entry = details["cards"][0]
                def_id = entry["card"]["defId"]
                set_variant(state, def_id, look.title())
                entry["card"] = card_instance(def_id, state)
    reward_id = str(uuid.uuid4())
    return {
        "prizeType": kind, "prizeIndex": index, "prizeDetails": details,
        "currentRewardId": reward_id, "unopenedRewards": {reward_id: reward(details)},
    }


BOOSTER_CARDS, BATTLE_PACK_CARDS = 8, 22   # the real pack sizes (two interviews and the store screen)
# The Booster Pack's guaranteed cards, from the store screen of the real game: "One Epic or Ultimate in
# every pack", "2 Rare Cards", 8 cards in all, 500 coins, "Chance for Silver and Gold versions" (`roll_foil()`).
BOOSTER_SLOTS = [("epic", "ultimate"), ("rare",), ("rare",)]
# The other 5 are commons ("each Booster Pack contains 5 Commons, 2 Rares, and 1 Epic/Ultimate", a 2016 forum post;
# a battle pack's 16 random cards are two boosters' worth). A Skylander can still take one of those places.
FREE_PACK_CARDS = 3         # the free daily pack: one rare and two commons; a common can be a Skylander instead
# The rare is an epic now and then (FREE_PACK_EPIC_CHANCE). Both the split and the chance are guesses (2026-12-20):
# with three cards of any rarity about one card in five was an epic, too generous for a free pack.
FREE_PACK_EPIC_CHANCE = 0.08
# The store's packs: item id -> (price in coins, cards inside). Prices are ours (the real ones were in dollars).
PACKS = {"battlepack1": (1400, BATTLE_PACK_CARDS), "battlepack2": (1400, BATTLE_PACK_CARDS), "boosterpack": (500, BOOSTER_CARDS),
         "10_battle_pack_1": (1400, BATTLE_PACK_CARDS), "10_battle_pack_2": (1400, BATTLE_PACK_CARDS)}
FEATURED_COUNT = 3          # card slots on the store's first page; the game rejects any other number
# The three featured slots, left to right: (rarity, price in coins). Two videos showed the same pattern:
# common 5, common 25, rare 200 (Shield of Elements / Grape Shot / Prophetic Pick, then Anvilanche /
# Sucks to Be You / Splish Splash). The price follows the slot, not the energy cost (Anvilanche costs 8
# and Shield of Elements 1, both 5). Whether the slots ever change (e.g. on other days) is unknown.
FEATURED_SLOTS = [("common", 5), ("common", 25), ("rare", 200)]
assert len(FEATURED_SLOTS) == FEATURED_COUNT
# A video showed the third slot as an epic card (Krankcase's Cage) instead of a rare one, with all three
# cards owned (so the prices shown were level-up prices: 50, 40 and 150). When it happens is unknown (maybe
# when the collection reaches some size); here it is a date-seeded chance per day. The epic's price for a
# card you do not own is not known either: EPIC_SLOT_PRICE is a guess.
EPIC_SLOT_CHANCE = 0.05
EPIC_SLOT_PRICE = 750


def featured_slots_today():
    slots = list(FEATURED_SLOTS)
    if random.Random(date.today().isoformat() + "-epic-slot").random() < EPIC_SLOT_CHANCE:
        slots[2] = ("epic", EPIC_SLOT_PRICE)
    return slots


def featured_price(card):
    cards = featured_today()
    return featured_slots_today()[cards.index(card)][1] if card in cards else 0


def shop_cards():
    """Cards the store can hand out: collectable ones, without mission rewards and training."""
    return sorted(i for i, c in CARDS.items() if c.get("IsCollectable")
                  and not re.search("reward|training", c.get("CardName", "")))


def card_instance(def_id, state=None):
    level = state.get("levels", {}).get(def_id, 1) if state else 1
    return {"defId": def_id, "playerId": "local", "cardVariant": card_variant(state, def_id), "level": level,
            "heroicLevel": 0, "maxXp": 100, "earnedXp": 0, "levelUpPrice": 0}


def featured_today():
    """Today's featured cards in slot order, drawn by the slot's rarity (same three all day)."""
    rng, picked = random.Random(date.today().isoformat()), []
    for rarity, _ in featured_slots_today():
        picked.append(rng.choice([c for c in shop_cards() if rarity_of(c) == rarity and c not in picked]))
    return picked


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
    grant_cards(state, cards)
    reward_id = str(uuid.uuid4())
    return {"currentRewardId": reward_id, "unopenedRewards": {reward_id: reward(details)}}


# The two Battle Packs, from a store screenshot of the real game ("22-CARD BATTLE PACKS. INCLUDED INSIDE: SPYRO,
# SNAP SHOT, AND STORMBLADE CHARACTER CARDS, +2 EPIC OR ULTIMATE CARDS, +4 RARE CARDS, +3 FIXED SPELL CARDS"); the
# second pack's three Skylanders are on its own page. The rest of the 22 (10 cards) is random.
# The fixed spells of Battle Pack 2 come from a YouTube video of one being opened (an early build): Jackpot! (Trigger
# Happy), Impending Doom (Hex) and Concussion (Smash Hit) came out side by side, each Skylander's more expensive common
# spell. Battle Pack 1's are not known; the same rule gives Dragon Dive, Trick Shot and Lightning Claw Stance.
BATTLE_PACK_HEROES = {
    "1": ["34bbc5b7-d8f5-4083-a483-2b17c18fe42f", "676b2e66-aded-4232-8919-deb8ec0ad8fb",
          "91562cde-4fb1-4573-8577-7138a61f5c5c"],      # Spyro, Snap Shot, Stormblade
    "2": ["253bbb34-e9f7-4aeb-ba75-b799f67cb382", "69ce4f93-3e4e-4018-9773-0c2873fda0ff",
          "70b05500-b389-4928-a214-fe77693e1818"],      # Smash Hit, Trigger Happy, Hex
}
BATTLE_PACK_SPELLS = {
    "1": ["a00cd192-a492-4dc2-9413-0d126607fabe", "1ca550b3-4c05-4e37-aeb6-7fe1cc3881aa",
          "4de8babd-3b9e-438e-ad1c-5e4c31d4a082"],      # Dragon Dive, Trick Shot, Lightning Claw Stance (guess)
    "2": ["bd0d506f-a3b3-4a3e-9213-8fddafa4736e", "b9f6db82-7a1d-432f-92f9-fe19d1c118ca",
          "667c9a06-58bd-4e05-b948-63d8e4985ca5"],      # Concussion, Jackpot!, Impending Doom (video)
}
BATTLE_PACK_SLOTS = [("epic", "ultimate")] * 2 + [("rare",)] * 4


def open_battle_pack(state, pack):
    """The pack's three Skylanders (new ones unlocked, owned ones levelled up), its fixed spells, then
    2 epic or ultimate, 4 rare and random cards up to BATTLE_PACK_CARDS."""
    heroes = BATTLE_PACK_HEROES[pack]
    entries = []
    for hero in heroes:
        if not owns_character(state, hero):
            unlock(state, hero)
        else:
            duplicate(state, hero)
        roll_foil(state, hero)
        entries.append({"character": card_instance(hero, state)})
    spells = [c for c in BATTLE_PACK_SPELLS[pack] if c in CARDS]
    grant_cards(state, spells)
    for card in spells:
        roll_foil(state, card)
    entries += [{"card": card_instance(c, state)} for c in spells]
    rest = open_pack(state, BATTLE_PACK_CARDS - len(entries), skylanders=False, slots=BATTLE_PACK_SLOTS, foils=True, fill=("common",))
    return {"cards": entries + rest["cards"]}


def buy_pack(state, item):
    price, count = PACKS[item]
    if state["coins"] < price:
        return {}
    # Shown one card at a time: the game's own pack-opening animation never finishes here.
    if "battle" in item:
        return purchase(state, price, [], open_battle_pack(state, item[-1]))
    slots = BOOSTER_SLOTS if item == "boosterpack" else None
    return purchase(state, price, [], open_pack(state, count, slots=slots, foils=True, fill=("common",)))


def free_pack_available(state):
    if "free_pack" in state and "free_pack_at" not in state:    # an earlier save: a date, not a time
        state["free_pack_at"] = time.time() if state["free_pack"] == date.today().isoformat() else 0
    return time.time() >= state.get("free_pack_at", 0) + FREE_PACK_COOLDOWN


def free_pack_status(state):
    """The game sets its free pack notifications from alertTime (PlayerDataManager::
    ScheduleLocalFreePackNotifications): with the pack waiting and alertTime still ahead, at alertTime;
    otherwise at alertTime + 1 day. Each comes again 1, 2, 7, 14 and 30 days later.
    So while the pack is on its timer, alertTime is the time it is ready less a day: the first
    notification then comes when the pack is ready. (Sending the ready time itself put it a day late.)
    While it waits, alertTime is in the past and the next ones come a day later."""
    now = int(time.time())
    ready = int(state.get("free_pack_at", 0) + FREE_PACK_COOLDOWN)
    if free_pack_available(state):
        return {"available": True, "nextPayout": now + FREE_PACK_COOLDOWN,
                "alertTime": max(ready, now - 3600), "reminderTime": now + 2 * 3600}
    return {"available": False, "nextPayout": ready, "alertTime": ready - 86400, "reminderTime": ready}


def claim_free_pack(state):
    """One free pack of FREE_PACK_CARDS cards every FREE_PACK_COOLDOWN. The reply layout is a guess (like a purchase)."""
    if not free_pack_available(state):
        return {}
    state["free_pack_at"] = time.time()
    top = ("epic",) if random.random() < FREE_PACK_EPIC_CHANCE else ("rare",)
    details = open_pack(state, FREE_PACK_CARDS, True, slots=[top], foils=True, fill=("common",))
    reward_id = str(uuid.uuid4())
    # The game's code has CallReceiveFreePackCards, then OnFreePackLockerFinished: the cards probably reach
    # the screen through the locker, and the reply probably carries the next free-pack status (the first
    # guess, a purchase-like reply alone, showed nothing and left the button on "UNAVAILABLE").
    # Both are guesses; the locker notice is the same one the Advanced Training pack uses.
    state.setdefault("locker", {})[reward_id] = reward(details)
    return {**free_pack_status(state), "currentRewardId": reward_id,
            "unopenedRewards": {reward_id: reward(details)},
            # The store's own 3-card row did not appear with the wrapped entries ({"card": ...}) of the
            # first try, so the cards are now plain card instances, the layout playerdata uses (a guess).
            # A Skylander comes as a "character" entry; reading only "card" crashed the claim when one was drawn.
            "cards": [e.get("card") or e.get("character") for e in details["cards"]]}


def buy_featured(state, card):
    price = featured_price(card)
    if card not in featured_today() or card in bought_today(state) or state["coins"] < price \
            or state.get("levels", {}).get(card, 1) >= MAX_LEVEL and card_copies(state, card) > 0:
        return {}       # a level 10 card cannot be bought again (the store shows "UNAVAILABLE")
    bought_today(state).append(card)
    details = {"cards": []}
    reply = purchase(state, price, [card], details)
    details["cards"].append({"card": card_instance(card, state)})
    return {**reply, "prizeType": 1, "prizeIndex": 0, "prizeDetails": details}


def quests_today(state):
    quests = state.get("quests", {})
    today = date.today().isoformat()
    if quests.get("date") != today:
        quests = state["quests"] = {"date": today, "done": {}}
    return quests["done"]


def advance_quest(state, quest, amount=1):
    """Count steps; on reaching the goal pay the coins and leave a reward notice."""
    if quest not in day_quests(state):
        return
    done = quests_today(state)
    goal, coins = QUESTS[quest][:2]
    if amount < 1 or done.get(quest, 0) >= goal:
        return
    done[quest] = min(goal, done.get(quest, 0) + amount)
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


def count_plays(match):
    """What the human player (PlayerA) did in a match record, read from its EventList (seen in a real
    record, 2026-12-18): DropCard = a card played (basic attacks too, told apart by the card's type),
    CharKnockedOut with PlayerType PlayerB = an enemy KO, CharHPChange on PlayerB's characters below zero =
    damage done, above zero on PlayerA's characters after round 0 = health healed (round 0 is the
    start-of-match bonus)."""
    n = {"relics": 0, "spells": 0, "gear": 0, "cost5": 0, "kos": 0, "damage": 0, "healing": 0}
    for event in match.get("EventList", []):
        what, player = event.get("EventString"), event.get("PlayerType")
        if what == "DropCard" and player == "PlayerA":
            card = CARDS.get(event.get("CardDefId"), {})
            kind = card.get("CardType")
            n["relics"] += kind == "Relic"
            n["spells"] += kind in ("OffensiveSpell", "DefensiveSpell")
            n["gear"] += kind == "OffensiveEquipment"
            n["cost5"] += kind != "BasicAttack" and card.get("GemCost") == 5
        elif what == "CharKnockedOut" and player == "PlayerB":
            n["kos"] += 1
        elif what == "CharHPChange":
            change = event.get("HPChange", 0)
            if player == "PlayerB" and change < 0:
                n["damage"] -= change
            elif player == "PlayerA" and change > 0 and event.get("GlobalRoundNumber", 0) > 0:
                n["healing"] += change
    return n


def record_match(state, blob):
    """A finished battle (the PUT stats record): count the wins, plays, KOs, damage and healing for the daily quests."""
    try:
        match = json.loads(blob)
        summary = match.get("Summary", {})
        won = summary.get("WinningPlayerType") == "PlayerA"
        team = [c.get("CharDefId") for p in match.get("PlayerList", []) if p.get("PlayerType") == "PlayerA"
                for c in p.get("CharacterList", [])]
    except (ValueError, AttributeError, TypeError):
        return
    n = count_plays(match)
    print(f"match: won={won} team={team} {n}")
    if won:
        advance_quest(state, "wins")
        for element in {str(CHARACTERS.get(c, {}).get("element", "")).upper() for c in team}:
            advance_quest(state, f"wins_{element}")
        for character in set(team):
            advance_quest(state, f"charwins_{character}")
    for quest, amount in n.items():
        advance_quest(state, quest, amount)


def advanced_training_quest(state):
    """The first-day quest "Complete Advanced Training" (0 / 1, a card back as its reward), shown first
    in the list until the last tutorial battle gives the pack. The reward word is "BOOSTER" (QuestRewardUnit in the game: GOLD, BOOSTER, CARD)."""
    done = 1 if state.get("advanced_pack") else 0
    return {
        "questProgression": {
            "id": "advanced_training", "questType": "advanced_training", "targetValue": 1,
            "targetProgress": done, "finished": bool(done),
            "valid": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(midnight())), "gemCost": 0,
        },
        "questUIDetails": {
            "titleLocsKey": "quest_advanced_training_title", "descLocsKey": "quest_advanced_training_desc",
            "rewardParams": ["BOOSTER", "1"], "locsParams": [],
        },
    }


def quest_list(state):
    done = quests_today(state)
    valid = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(midnight()))
    # The Advanced Training quest is listed once basic training is done; the quest screen leaves it out once it
    # is finished, like every finished quest (see the "quests" reply).
    first = [advanced_training_quest(state)] if basic_training_done(state) else []
    return first + [{
        "questProgression": {
            "id": f"{quest}-{date.today().isoformat()}", "questType": quest,
            "targetValue": goal, "targetProgress": done.get(quest, 0),
            "finished": done.get(quest, 0) >= goal, "valid": valid, "gemCost": 0,
        },
        "questUIDetails": {
            "titleLocsKey": f"quest_{quest}_title", "descLocsKey": f"quest_{quest}_desc",
            "rewardParams": ["GOLD", str(coins)], "locsParams": [],
        },
    } for quest, (goal, coins, _, _) in day_quests(state).items()]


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
ADVANCED_PACK_CARDS = BOOSTER_CARDS     # from the video; which cards it holds is a guess (random, like store packs)


def advanced_training_pack(state):
    """Give the one-time pack once every Advanced Training mission has a star. Unverified in game:
    the quest card's layout is a guess, shown like the store's packs (one card at a time)."""
    if state.get("advanced_pack") or any(state["missions"].get(m, 0) < 1 for m in ADVANCED_TRAINING):
        return
    state["advanced_pack"] = True
    state["advanced_pack_date"] = date.today().isoformat()
    details = open_pack(state, ADVANCED_PACK_CARDS, one_new_skylander=True)
    locker = state.setdefault("locker", {})
    # Three videos show a "QUEST COMPLETE" card ("Complete Advanced Training", 1 / 1, a Battlecast card
    # back, "ADVANCED TRAINING") after the last tutorial battle. It is sent like the daily quests' notice;
    # the reward parameter is QuestRewardUnit "BOOSTER" (read from the game's code: GOLD, BOOSTER, CARD;
    # the quest card's icon is the sprite of that name, so "PACK" left it black).
    locker[str(uuid.uuid4())] = {
        "type": "QUEST", "createTime": int(time.time()),
        "quests": [{
            "questProgression": {"id": "advanced_training", "questType": "advanced_training",
                                 "targetValue": 1, "targetProgress": 1, "finished": True,
                                 "valid": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(midnight())),
                                 "gemCost": 0},
            "questUIDetails": {"titleLocsKey": "quest_advanced_training_title",
                               "descLocsKey": "quest_advanced_training_desc",
                               "rewardParams": ["BOOSTER", "1"], "locsParams": []},
        }],
    }
    locker[str(uuid.uuid4())] = reward(details)     # held back by hold_back_card_rewards() until the map


def hold_back_card_rewards(state):
    """Take notices that contain cards or Skylanders out of the locker and keep them in the save
    until the island map. The post-battle screen cannot draw cards: with one in the locker it showed
    the coin notice once per card, then raised a NullReferenceException every frame (a stuck VICTORY
    screen). In the real game these packs (Advanced Training) show on the island map."""
    locker = state.setdefault("locker", {})
    for notice_id, notice in list(locker.items()):
        details = notice.get("details") or {}
        if notice.get("type") == "REWARD" and (details.get("cards") or details.get("characters")):
            state.setdefault("waiting_rewards", {})[notice_id] = locker.pop(notice_id)


def release_waiting_rewards(state):
    """Give the held-back notices back once no other notice is left in the locker. The game asks for
    the mission list on the island map; a guess that the post-battle screen has finished by then."""
    waiting = state.get("waiting_rewards")
    locker = state.setdefault("locker", {})
    if waiting and not locker:
        locker.update(waiting)
        state["waiting_rewards"] = {}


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
        if rest == "dailycards":
            return free_pack_status(state)
        if rest == "dailycards/cards":      # GET or POST: claim the day's free pack
            return claim_free_pack(state)
        if rest == "status":
            return {"checkRequired": False}
        if rest == "" and method == "GET":
            return {
                "playerName": state["name"], "customNameSet": True, "coins": state["coins"],
                "cards": owned_cards(state), "characters": owned_characters(state),
                "cardCount": len(owned_cards(state)), "characterCount": len(owned_characters(state)),
                "characterScore": skylanders_level(state), "playerMatchRecord": {"wins": 0, "losses": 0},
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
            return mission_deck(state, {"characters": body.get("characterIds"), "autofill": True})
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
                    if mission not in TUTORIAL_MISSIONS:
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
            hold_back_card_rewards(state)
        else:
            release_waiting_rewards(state)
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
            {"defId": c, "cardVariant": "None", "price": featured_price(c),
             "purchaseAllowed": c not in sold and not (card_copies(state, c) > 0
                                                       and state.get("levels", {}).get(c, 1) >= MAX_LEVEL)}
            for c in featured_today()]}
    if key == "commerce" and method != "GET" and rest.startswith("sku/featuredcards/"):
        return buy_featured(state, rest.rpartition("/")[2])
    if key == "commerce" and method != "GET" and rest.partition("/")[2] in PACKS:
        return buy_pack(state, rest.partition("/")[2])
    if key == "commerce" and rest in ("sku/wheel", "sku/superwheel"):
        name = rest.partition("/")[2]
        if method != "GET":
            return spin(state, name)
        return {"price": spin_price(state), "rewards": [{"prizeType": kind, "coinValue": coins, "value": coins}
                                        for kind, coins in wheel_prizes(name)]}
    if key == "quests":
        # Finished quests are left off the quest screen: the game's own AddOrUpdateQuest drops a quest from
        # its list when a notice says it is finished (it is shown once, in the QUEST COMPLETE popup), so the
        # original most likely did not list it again. Kept until midnight, it took a place for the rest of the day.
        return {"questlist": [q for q in quest_list(state) if not q["questProgression"]["finished"]]}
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
            # After a battle the game asks this every few seconds and sits on the victory screen until
            # the answer says the match record is ready. Read from the game's code
            # (GetMatchRecordStatusResponse): one field, "result"; 0 means "not ready yet" (ask again,
            # which is what the missing field gave: the game polled forever), 1 and 2 let it go on to
            # the rewards. The other names are old guesses and are ignored.
            return {"result": 1, "id": "local", "matchid": "local", "status": "Complete"}
        if method == "PUT" and isinstance(body, dict) and body.get("matchblob"):
            # Kept only to see what a match record holds (to count spells and relics for quests).
            (HERE / "last_match.json").write_text(str(body["matchblob"]), encoding="utf-8")
            record_match(state, body["matchblob"])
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
    if path == "scan/foil":
        return "text/html; charset=utf-8", (HERE / "foil.html").read_bytes()
    reply = {"error": "Unknown request."}
    if path == "scan/look":
        if method == "POST" and body.get("look") in SCAN_LOOKS:
            if body["look"] == "None":
                state.pop("scan_look", None)
            else:
                state["scan_look"] = body["look"]
            write_save(state)
        reply = {"look": state.get("scan_look", "None")}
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
        # The game sends several requests at once (the end of a battle does). One at a time, or two of them
        # write save.tmp together and leave a broken save.json that makes every later request fail.
        with SAVE_LOCK:
            self.answer(parts, raw, body)

    def answer(self, parts, raw, body):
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
            before = json.dumps(state, sort_keys=True)
            try:
                reply = route(self.command, key, rest.strip("/"), body, state)
            except (AttributeError, KeyError, TypeError) as error:
                print("Bad request body:", error)
            # A GET can change the save too: the mission list hands back the held-back pack notices
            # (release_waiting_rewards). Saving only after POSTs lost that, and the Advanced Training
            # pack never showed: its cards went straight into the collection.
            if reply is not None and (self.command != "GET" or json.dumps(state, sort_keys=True) != before):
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
