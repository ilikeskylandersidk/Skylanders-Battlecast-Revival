# Skylanders Battlecast single-player revival

## Set up on the laptop

1. Copy the whole `Android Apps` folder across (about 600 MB), keeping its layout.
2. Install Python 3 from python.org, including the "py launcher" option.
3. In BlueStacks 5, go to Settings > Advanced and turn on Android Debug Bridge, then close BlueStacks.
4. Double-click `revival\Play Battlecast.bat`. No window stays open: it runs in the background and stops
   when you close BlueStacks.

The first run installs the game and copies the game data, so it takes a few minutes.
The launcher expects BlueStacks in its default folder. A 32-bit Android 7 (Nougat) instance
is preferred; you can add one in the BlueStacks Multi-Instance Manager.

## Where things stand

Checked in BlueStacks on 2026-12-16: main menu, gear menu, quests, store, collection, new deck,
story map, mission and Skylander selection.

Real-money purchases are blocked in the patched game. The store still shows QAR prices on the coin
packs and battle packs pages, but pressing them does nothing. This applies to the patched game
only, so do not buy from an unpatched copy.

Text: the full English file is not in the game files. `server.py` sends what survives (the
partial `loc_en` file and tutorial lines), names rebuilt from internal names, the labels in
`ui_text.json`, card and Skylander ability text from `card_text.json` (taken from a fan website by
`fetch_card_text.py`), and `effect_text.json`, which holds names and descriptions for villain
cards, effects and the cards the website lacks. Those were worded from what each card does in the
game data, not taken from the original game. If a raw key such as `some_label` shows up, add it
to `ui_text.json` and restart the server and the game.

As of 2026-12-16 every card and effect in `gamedata.json` (541 cards, 389 effects) has a name and
a description. Spot-checked in BlueStacks (collection, villain cards, effects, store).
Still weak:
- Jawbreaker Reward and Dr Krankcase's second card (Krankcase Plan) have no rules in the game
  files, and their text says so.
- A few effects only have a vague line: some mission rules ("A special rule of this battle") and
  decorative effects.
- Spell Punk Tech's "Tech Lesson" card is worded like the other Spell Punk lessons; its data is empty.
- Five cards' website text disagrees with the game's numbers: Boo!, Portal Blast, Paralyzing
  Ink, Bat Attack, Training Heal Teamswap.
- Mission briefings are blank.

Daily spin: one free spin a day, then nothing until midnight. The fifth day in a row is a super
spin. Prizes are coins.

Store (coins): three featured cards a day at 75 each, a booster pack of 5 cards for 100, and
battle packs of 10 cards for 300. Bought cards are shown one at a time, because the game's own
pack-opening animation never finishes here. The store needs the game's golden tickets switched
on to load; tickets are shown but cannot be earned.

Quests: three a day (win a new story mission 150 coins, spin the wheel 50, buy in the store 50).

Switched off or not working:
- SCAN: the camera library's licence key has been cancelled. The button does nothing.
- LEVEL UP on a card: does nothing.
- Friends and versus, the free card pack, and achievements (they need Google sign-in).

If the game shows a message whose OK button does nothing, close the game and open it again. That
happens with the game's "not available" messages, so do not switch features off in `server.py`
without testing.

| File | Purpose |
|---|---|
| `Battlecast-patched.apk` | Points at `http://127.0.0.1:8080`; Google sign-in skipped; SCAN and real-money buttons do nothing |
| `server.py` | Stand-in server; progress in `save.json` |
| `ui_text.json`, `card_text.json`, `effect_text.json` | Menu labels, card text, villain and effect text |
| `gamedata.json` | Card, character, deck and mission data read from the game files |
| `launcher.py` | Starts the server and BlueStacks, installs, connects and opens the game |
| `patch_apk.py` | Rebuilds the patched APK from the original (needs a Java JDK) |
| `signing.keystore` | Keep it, so rebuilt APKs install over the old one |

## If it gets stuck

- `requests.log` lists what the game asked the server; `UNHANDLED` lines still need replies.
- `launcher.log` shows what the launcher did.
- `server.log` shows server errors.
- Game errors: `HD-Adb.exe logcat -s Unity` (HD-Adb.exe is in the BlueStacks folder).

Not yet checked: 20 cards, 3 characters and 2 missions that `extract_data.py` did not read;
rewards for finishing missions; deleting and saving a deck.
