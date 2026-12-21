# Skylanders Battlecast single-player revival

## Set up on the laptop

1. Copy the whole `Android Apps` folder across (about 600 MB), keeping its layout.
2. Install Python 3 from python.org, including the "py launcher" option.
3. In BlueStacks 5, go to Settings > Advanced and turn on Android Debug Bridge, then close BlueStacks.
4. Double-click `revival\Play Battlecast.bat`. No window stays open: it runs in the background and stops
   when you close BlueStacks.
5. Optional: double-click `revival\Make desktop shortcut.bat` once. It puts a Battlecast shortcut
   (to `Play Battlecast.bat`) on your desktop. Run it again if you move the folder.
6. Optional: `Options.bat` opens a small window with Music and Sound effects switches. The game has no
   sound settings of its own, so `options.py` renames the game's sound files in BlueStacks' storage to
   `*.off` (and back) over ADB: the 17 streamed music tracks, or every other sound bank, including the
   `English(US)` folder with the menu buttons, spells and voices (not `Init.bnk`). The game reads them as
   it starts, so a change shows after a restart; missing banks only log warnings. Checked in BlueStacks
   on 2026-12-21: each switch silences its sounds and leaves the other; with effects off, battles play
   silently (voices too, such as Buzz's) and without errors. The choice is kept in
   `options.json`, and `Play Battlecast.bat` applies it each time it starts the game.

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
`ui_text.json`, final names (and, for 60 cards, the printed description) in `card_names.json` (the game files still
hold early names such as "TRAINING DAMAGE 1"; the real names come from the cards on battlecastcards.netlify.app), card and Skylander ability text from `card_text.json` (taken from a fan website by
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

Daily spin: one free spin, then the next one 12 hours later (`COOLDOWN_SECONDS`, a guess: videos showed the wheel and the free pack both at "11h 30min"). While that timer runs the wheel can still be spun for 50 coins a spin (`PAID_SPIN_PRICE`, from a screenshot; whether the real price rose after each paid spin is unknown); paid spins use the normal wheel and do not reset the timer, and a spin is refused without enough coins. The day streak below still counts calendar days. The wheel has the real 10 slots in the order of a full-wheel screenshot (`WHEEL_SLOTS`, clockwise from the 50-coin slot): 2 coin slots (50 and 20), 5 grey single-card slots (confirmed: one card each) and 3 blue pack slots (packs of 8; a pack's cards are shown one per tap, since the game's row-of-cards animation never finishes here). An earlier video gave a different order, so the order is a best reading. The "10" badge slot is a silver prize: the badge is the wheel's silver-foil label (`CARD_COMMON_SILVER` in the game's code), and a video showed it give Root as a silver card with LEVEL UP to 10, so it gives a random common card in silver, raised to level 10 (`SILVER_PRIZE_LEVEL`). Which cards and the packs' contents are guesses; the card types' names are the game's own, the slot icons depend on them. Won cards are flagged New. The fifth day in a row is a super spin with its own 10 slots (`SUPER_WHEEL_SLOTS`: cards of each rarity and a pack, from a screenshot); its four slots with the "10" crest are silver prizes too (three common, one rare).

Store (coins): three featured cards a day, always a common at 5 coins, a common at 25 and a rare at 200 (the price follows the slot, not the energy cost: two videos with six cards gave the same 5 / 25 / 200; whether it is the same on every day is unknown). The same three all day, new ones at local midnight; the real reset time is unknown (the timers in the videos read 7h 59min and 15h 32min, so under 24 hours either way), a booster pack of 8 cards for 500 (one epic or ultimate, two rares and five commons, as a 2016 forum post says of printed boosters; a Skylander can take a common's place; a battle pack's 16 random cards follow the same split twice; the store page has the real wording: "8-CARD", "One Epic or Ultimate in every pack!", "2 Rare Cards!", "Chance for Silver and Gold versions", which keys show which line is a guess), and
battle packs of 22 cards for 1400 coins (the real price, from a video; it also showed $9.99) (the real sizes are 8 and 22; the battle packs' contents are below). A card in a pack, or in a pack slot on the wheel, is a Skylander with a 12% chance (`SKYLANDER_CHANCE`, a guess from one video pack of 8 that held Rip Tide): a new Skylander is unlocked at level 1, one you own gains a level. Skylanders are sent as `character` entries in the reward, a layout that is unverified. Bought cards are shown one at a time, because the game's own
pack-opening animation never finishes here. The store needs the game's golden tickets switched
on to load; tickets can be earned by scanning (see below).
On about 1 day in 20 the third featured card is an epic (750 coins for one you do not own, from a screenshot: Duplicator Mark II; the chance itself is a guess, an epic has now been seen in three videos) instead of a rare, as one video showed (`EPIC_SLOT_CHANCE`, `EPIC_SLOT_PRICE`); when it happens in the real game is unknown.

**Known difference from the original: the free pack does not behave like the real game.** In the original the 3 cards fan out in a row right in the store; here the claim works, but the cards only appear after you leave the store, one per tap, and the row animation never shows (the missing request or reply field is unknown, see below). The countdown ("FREE PACK IN 3H 58M") works. Free daily pack: the store shows "FREE PACK AVAILABLE!" and a free pack gives 3 cards: one rare, which is an epic 8% of the time (`FREE_PACK_EPIC_CHANCE`), and two commons, either of which can be a Skylander instead (`SKYLANDER_CHANCE`; one video's pack happened to hold only spells; `FREE_PACK_CARDS`, `claim_free_pack()`). The split and the epic chance are guesses (since 2026-12-20; before, all 3 cards were of any rarity, so about one card in five was an epic). Until then a claim that drew a Skylander failed with an error. The next pack comes 4 hours after claiming (`FREE_PACK_COOLDOWN`; the claim time is `free_pack_at` in the save): a video showed "FREE PACK IN: 4h 0min" right after the player claimed it. Earlier videos read 11h 30min, probably not right after claiming, so until 2026-12-19 this was 12 hours; the wheel keeps its 12 hours (`COOLDOWN_SECONDS`). `playerdata/dailycards` reports `available` and `nextPayout`, and `playerdata/dailycards/cards` (GET or POST alike) hands out the cards, a second claim before the cooldown ends gives `{}`. **The reply layout of `/cards` is a guess.** The game sends `POST playerdata/dailycards/cards` (`CallReceiveFreePackCards`, followed by `OnFreePackLockerFinished` in its code). A first reply like a pack purchase showed nothing and left the button on "UNAVAILABLE", so the reply now also carries the next status (`available`, `nextPayout`, ...) and the cards are put in the locker as a reward notice too. In game (2026-12-17) the claim works and the 3 cards arrive through the locker, one per tap, after leaving the store; the store's own row-of-3 animation (`CardFanAnimateFreePack`) never appeared with either reply layout tried (cards wrapped as `{"card": ...}` and plain card instances); the game asked only for the status and the locker after the claim, so the missing piece (a request or a reply field) is unknown. Right after claiming the button reads "UNAVAILABLE" until the status is asked again. Also unconfirmed: the game also asks for `playerdata/dailycoins` (not answered, no video of it). Check the real request and what the game does with the reply in `requests.log` after the first in-game claim. Not checked in game.

Auto Fill in the deck builder (`autofill_deck()`): with only the 30 starter cards it lists them all, as a video showed. Once you own element cards the rule is a guess (the story decks' mix of 10 element-less cards and 20 of the team's elements, one copy each, in a fixed order, not random).

Quests: the first-day quest "Complete Advanced Training" (0 / 1, a card back as its reward; `advanced_training_quest()`), which appears once basic training (tutorial battles 1 and 2) is done and finishes when the pack is given, plus daily ones of ours: spin the wheel 50 coins and buy in the store 50, and from the second day on (the save's `first_day` field is the day it was made) win a new story mission 150 coins, which is a guess: every video shows the first tutorial paying only its 50-coin mission bonus, and tutorial battles never count for it. The real "Get 3 wins" (50 coins) quest of the videos is not in yet. A finished quest is shown once, in the QUEST COMPLETE popup, and then left off the quest screen (since 2026-12-20; before, it stayed at 1 / 1 until midnight): the game's own `AddOrUpdateQuest` drops a quest from its list when a notice says it is finished. Whether the original then showed a new quest in its place or left the place empty until the next day is unknown; here the place stays empty.

Scanning real cards in the game (AR): the game's own SCAN button works with your own Vuforia
licence key, because the built-in one is canceled. The character appears on the card, using the
card pictures and 3D models that ship with the game. You start as in the real game, from a video: 0 coins, 30 element-less cards (one copy each) and 3 Skylanders (Trigger Happy and Spitfire, plus a random third for each new save, kept in the save as `starter_third`: two videos showed Jet-Vac and Pop Fizz, so which Skylanders can be drawn and why it differs are guesses; a save made before this keeps Jet-Vac), all flagged "New!", so the collection counter reads 33 / 300 (`REAL_START`, `REAL_STARTER_CARDS` in `server.py`; set `REAL_START = False` for the old set of 5 Skylanders and 80 cards x3 taken from the tutorial decks). Whether the game's tutorial screens still work without owning Spyro, Stealth Elf and Hex outside the tutorial is not checked. Scanning any other Skylander card unlocks that Skylander. Each new printed spell or item card
raises that card's level by one (the first copy unlocks it at level 1; up to level 10 by scanning, `SCAN_LEVEL_CAP`, then "You already have ten of this card"; coins, tickets and packs go on to 20), and a second printed copy of a Skylander card does the same for the Skylander. Printed cards are told apart by the serial notches on their edge; with `ALLOW_REPEAT_SCANS = True` (the default in this fork, `server.py`) every scan counts: the same card again, or one whose serial the camera could not read (sleeved cards, a phone screen), unlocks or levels up. Set it to `False` to keep the original rule that each printed card (serial) counts once. In game: Whirlwind and Stormblade scans unlocked and showed as new in the collection, but the new-Skylander animation did not play and the game said "you have this Skylander"; the 3D Skylander and the ADD TO COLLECTION button did appear first, so the failure is in the reply to `card/register` (status 2 gave that message). the register reply's status is read from the JSON key `checkCardStatus` (the check reply uses `status`), found by decoding the game's code; with the wrong key every scan showed "You have already added this card". CheckCardStatus is OWNED 0, CLAIMED 1, AVAILABLE 2, OWNEDTENCOPIES 3, and register must answer AVAILABLE; `SCAN_STATUS_AS_TEXT` sends the names; the scan screen also only plays the new-Skylander tunnel animation when the config's `device_quality` is `hq` (the server sent `high`, which the game treats as a low-end phone: no animation, no Quick Mode switch) for the success status (a video shows the vortex, spiral logo and fade to the collection with "New" after that button); if it does not work, try other values there. The level-up-by-scan rule comes from a gameplay video (the LEVEL UP banner after a scan); that the level in the register reply (`cardLevel`) is what makes the game show the banner is a guess. To set it up:

1. Save your Vuforia licence key as `revival\vuforia_key.txt`. It stays on this PC (git-ignored).
2. Build the version with SCAN switched on: `py -I patch_apk.py <original.apk> --scan`, which
   writes `Battlecast-scan.apk`. Without a Java JDK it signs with Git's `openssl` and the existing
   `signing.keystore`.
3. Start the game with `Play Battlecast.bat`. When both files exist, it installs that version and
   puts your key into the scan screen. Otherwise SCAN stays off.

The camera is the one BlueStacks is set to use, and its picture must not be mirrored. By default
BlueStacks mirrored the webcam, and no card could match. What fixed it here: close BlueStacks,
then in `C:\ProgramData\BlueStacks_nxt\bluestacks.conf` set, for your instance,
`camera_backend="ffmpeg"` (it was `"qt"`) and `camera_device="HORI USB camera standard"` (use your
camera's name; avoid "Integrated IR Camera", which is black and white). The setting is only read
when BlueStacks starts. BlueStacks sometimes puts the mirroring "qt" setting back, so `Play Battlecast.bat` now sets this itself every time it starts BlueStacks (`fix_camera()` in `launcher.py`): `ffmpeg` and a plugged-in USB camera if there is one, otherwise the built-in camera, never the IR camera. Plug the USB camera in before starting. If BlueStacks is already open, the setting only applies after you close it and start again with `Play Battlecast.bat`.

Confirmed 2026-12-17: with the USB camera, the game recognised Stealth Elf (a card shown on a phone
screen) and she appeared, and the scan reached `card/check`. A printed card has not been tried yet.
Hold the card flat, large in the frame, well lit; tilt the top of the card away from the camera to
see the character from the front. The camera takes a while to work after you press SCAN: the picture can freeze for about 10
seconds while the camera starts, so wait before holding up a card. The game pauses its music on the scan screen and restores it on leaving.
The scan screen's meter panel (green ticket button, blue "i" button) shows the magic ticket meter; see "Magic tickets" below.

Levelling up (Collection, LEVEL UP button): costs coins and runs from level 1 to 20 (`MAX_LEVEL`; a 2016 forum post speaks of cards "at level 20 already", and the game's collection shows a winged level badge from level 10 on, numbered within each ten: level 11 shows 1, level 20 shows 10. It always shows a gold card at level 20 with a full bar, as a video of a gold Jet-Vac showed, so the server keeps gold cards at 20). Copies raise a card only to level 10: a scanned copy, or a duplicate from a pack or the wheel, adds a level below 10; from level 10 on, a duplicate from a pack or the wheel gives 60 coins instead (`DUPLICATE_COINS`), 120 if the card is gold (`GOLD_DUPLICATE_COINS`, a guess), and a scan says "You already have ten of this card" (`SCAN_LEVEL_CAP`, the game's "ten copies" status). Coins and magic tickets take a card on to 20. From 2016 forum posts: "if you have a card level 10 or more, you get coins back when you get them virtually in a pack or spin or what not. You get even more back if gold", and 60 coins for a Pop Fizz at level 20. The coins arrive without a notice. The same posts say levels unlock more story realms and that higher levels show animated card art; neither is checked here. The price is
flat per rarity, not multiplied by the level: 100 coins for common and 150 for rare, as seen in gameplay videos
(Spit Fire 100 at levels 1, 2 and 3; Jet-Vac 150 at level 1). Epic 200 is a guess; ultimate 600 comes from a video (Flashwing at level 2)
(Skylanders use their own rarity from the game data). The stats shown on a card do not change with
level in the videos. The experience bar is always shown full. Story battles never give cards experience: only coins, magic tickets and copies (scans, packs, the wheel) raise a card's level (confirmed by the user). VS battles did: 2016 forum posts speak of 10 to 30 card experience per VS battle (later as little as 5), and a video of VS play showed cards gaining levels. VS is not available here, so that is not built. In videos the bar is often part full and the coin price is then lower, about one coin per missing percent for a common (Portal Rupture level 2: 40, Potion of Power: 45, Rawhide Buckler: 80); what fills the bar is unknown, so that is not copied. To change prices, edit `LEVEL_PRICE` and
`MAX_LEVEL` near the top of `server.py`, then restart the server. Levels are saved in `save.json`
under `levels` and are shared between coin level-ups, ticket level-ups and scans. Whether a higher
level changes how a card plays in battle has not been checked.

"New!" flag: a card or Skylander that was just unlocked (by scan, store or ticket) is sent with
`isNew: true`, which the game should show as "New!" with a red count on the Skylanders tab (not yet
checked in game). The list is saved in `save.json` under `new`. No request that tells the server the
player has seen it is known from the game's code (only the locker's `pop` call), so the flag lapses by itself after
`NEW_EXPIRY_SECONDS` (30 minutes, a guess); a request whose path contains `markasread` or `seen`
under `playerdata` or `playercards` would also clear it (a guess at a name).

Magic tickets (gameplay videos and the game's own text): the meter fills by scanning new physical epic or
ultimate cards (and, in the real game, by buying coins, which is blocked here). A full meter gives
one ticket of common, rare, epic or ultimate rarity; a ticket unlocks or levels a card of that
rarity or lower. The four counts are in `save.json` under `tickets`, the meter under `ticket_points`
and `next_ticket`, sent by `goldentickets/inventory` (and in the player data). Redeeming goes through
`commerce/goldenticket/purchase/...` (the game's `RedeemTicketPostRequest`; the path holds the card's id and the body is `{"rarity": "ultimate"}`, the ticket spent; confirmed in game on 2026-12-19, an ultimate ticket unlocked the rare card Stoke the Flame). The TICKET INFO popup uses the real text. **Guesses:** the meter size `TICKET_METER` (100), points per
scan `SCAN_POINTS` (epic 10, ultimate 25; only that ultimate gives more was seen), the order
tickets are earned in (common, rare, epic, ultimate in turn, starting with ultimate), and that no
reward notice is sent (the game's notice layout is unknown). Their constants are near the top of `server.py`.

Getting a Vuforia key

Vuforia is the augmented-reality library the game uses to recognise the card pictures. You need a
free licence key of your own:

1. Make a free account on the Vuforia developer portal (search for "Vuforia Developer Portal").
2. In the portal open **Develop → License Manager** and choose **Get Development Key**. Give it any
   name and accept the terms. It costs nothing.
3. Open the key you made and copy its **License Key**: one very long line of letters and digits
   that starts with `A`. Paste it, on one line and with nothing else, into `revival\vuforia_key.txt`.
   `set_vuforia_key.py` refuses anything shorter than 300 characters or not starting with `A`, so
   a half-copied key is caught before the game starts.
4. Do not post the key or commit it. `.gitignore` lists `revival/vuforia_key.txt` and the key only goes into a
   file on your PC and BlueStacks.

The portal's menus change from time to time, so the names above may differ a little. Whether every
newly issued development key works with the (old) Vuforia version inside the game has not been
tested here.

Scanning without a key: while the game is running, open http://127.0.0.1:8080/scan in a browser on
this PC. It reads the card's printed name from the webcam with the text reader built into Windows
(`scan.html`, `scan.py`, `ocr.ps1`) and registers it like a new printed card (each press counts as another copy, so it raises the level). Restart the game to see it.
Tested with cards cropped from game screenshots, and on 2026-12-19 with the webcam: it read a printed Anvilite the game's own scanner would not recognise.
Some cards the game's own scanner never recognises although they have a scan target: Anvilite (`flick_en_standard`, the card's old name) would not scan as a printed card or as a bright picture on a phone (2026-12-19), while other cards scanned at once. Add such a card with this page (type its name and press Add).

Switched off or not working:
- The game's own SCAN button, unless you set up your own key (see above): the built-in Vuforia
  licence key is canceled, so the button does nothing.
- Friends, versus and achievements (they need Google sign-in).

If the game shows a message whose OK button does nothing, close the game and open it again. That
happens with the game's "not available" messages, so do not switch features off in `server.py`
without testing.

| File | Purpose |
|---|---|
| `Battlecast-patched.apk` | Points at `http://127.0.0.1:8080`; Google sign-in skipped; SCAN and real-money buttons do nothing |
| `Battlecast-scan.apk` | The same with SCAN working (made by `patch_apk.py --scan`) |
| `set_vuforia_key.py` | Puts your Vuforia key into the scan screen; the launcher uses it |
| `server.py` | Stand-in server; progress in `save.json` (reads and writes retry for a few seconds, because OneDrive can lock the file briefly) |
| `ui_text.json`, `card_text.json`, `effect_text.json` | Menu labels, card text, villain and effect text |
| `gamedata.json` | Card, character, deck and mission data read from the game files |
| `launcher.py` | Starts the server and BlueStacks, installs, connects and opens the game |
| `patch_apk.py` | Rebuilds the patched APK from the original (needs a Java JDK, or Git's openssl once `signing.keystore` exists) |
| `signing.keystore` | Keep it, so rebuilt APKs install over the old one |

## Silver and gold cards

The game can draw every card, Skylanders included, in three looks: standard, silver and gold (`BattleMode.CardVariant` None / Silver / Gold in the game's code; the silver and gold frames for each card type and element ship with the game). The server sends each card's look as `cardVariant` (`card_variant()`), and the look follows the card's level: standard below 10, silver from level 10 (`SILVER_LEVEL`), gold at level 20 (`GOLD_LEVEL`). 2016 forum posts say so ("Levelling up does nothing until you reach 10, then you get a Silver animated card. I think 20 just changes the border to gold"), and players spoke of levelling cards to silver and gold; the silver frame takes the element's colour, the gold one is plain gold. A silver or gold card from a pack, the wheel or a scan is the card raised to level 10 or 20 (never lowered). The `variants` list older saves kept was turned into levels on 2026-12-19. Confirmed in game on 2026-12-19: Stoke the Flame set to Gold showed the gold frame in the collection.

How the original handed them out: the game's wheel prize types include silver and gold cards of each rarity (`CARD_COMMON_SILVER` ... `CARD_ULTIMATE_GOLD`, with silver and gold labels on the wheel slot), so the wheel had them; whether packs or the store did is unknown. A gameplay video shows a newly unlocked Skylander arriving gold (Roller Brawl, marked New!, collection 57 / 300), so Skylanders could be gold too; the player says it came from a booster pack, which fits gold cards in store packs. The real Booster Pack screen promised a "Chance for Silver and Gold versions". Here, each card in a bought store pack (booster or battle pack), the free pack and a wheel prize (single card or pack) has a 2% chance to be gold and a 4% chance to be silver (`FOIL_CHANCES`, `roll_foil()`; both chances and the use in packs are our choice). A better look replaces a worse one, never the reverse. The wheel's "10" badge slots are silver prizes: a silver card at level 10 (see Daily spin), as a video showed. Foils from packs keep the card's level: the gold Roller Brawl from a booster was level 1 in its video, so only the wheel's badge slot levels the card. Scanning a printed foil card gives the standard look: the scan sends only the target name (always `*_en_standard`) and the serial read from the edge notches, and the scan replies have no field for the look. A 2016 forum post says printed silver and gold cards "just have max level when you scan them", so the original server must have told foils apart by their serial; how is unknown, so that is not copied. So the scan cannot recognise holo, silver or gold printed cards as such: it should still recognise the card from its artwork (every scan target is the standard printing; a foil's frame differs, so matching may be harder), and it counts as a normal copy. Not tested with a foil card; a holo Ride the Wave with neither a silver nor a gold frame exists too.

Silver and gold scans: the scanner may not recognise holo, silver or gold printed cards at all, because its scan targets are the standard printings and foil glare hides the picture (a silver Pop Fizz shown on a phone and a holo Ride the Wave were never found, while a regular Ride the Wave scanned at once, 2026-12-19). Instead, open http://127.0.0.1:8080/scan/foil on this PC and pick Normal, Silver or Gold, then scan the card's normal printing (or its picture) in the game: it is added silver (level 10 or more) or gold (level 20). After one scan the switch goes back to Normal (`scan_look` in `save.json`, `scanned_look()`). Like everything the server offers, the page is only reachable from this PC: the server listens on 127.0.0.1 (this computer only, not the home network or the internet), the game reaches it through ADB, the page loads nothing from the web, and the server refuses requests to its scan pages from other websites.

## Magic ticket meter (scanning)

Scanning a new epic card fills a quarter of the ticket meter and an ultimate card a half (`SCAN_POINTS`, `TICKET_METER` in `server.py`; both are guesses, the meter is sent to the game as a fraction from 0 to 1). A full meter earns a ticket. The first ticket is an ultimate one; after each, the next kind is drawn at random (`NEXT_TICKET_WEIGHTS`: common 40, rare 30, epic 20, ultimate 10, a guess), as a forum post said it "rolls" and a video went from an ultimate ticket to a rare one. In that video the original animated the earned ticket: the tube filled, "ULTIMATE TICKET" appeared with the ticket, then the tube emptied and the claw on top held the next (rare, blue) ticket.

**Known difference from the original: the meter's fill animation is missing.** The progress does count and the tube shows it correctly after you leave and re-enter the scan screen (or open the store), but the tube does not animate while the card is being added. The server sends the game a `goldenpoints` reward in the locker (previous and new progress, ticket earned, next ticket); the game removes it without playing the animation, so the layout it expects is unknown. Redeeming a ticket for a card works (checked in game on 2026-12-19).

**You do not need physical cards to scan.** The scanner recognises a card's artwork, so a picture of the card works just as well as the real card: hold up a phone or screen showing it, or a printout (a screen's serial notches cannot be read, which `ALLOW_REPEAT_SCANS = True` allows for). This also means cards that were never printed still work, as long as the game has a scan target for them (`artargets` in `gamedata.json`: 247 of the 309 collectable cards have one). The game's data does not say which cards were really printed; for example Atlas of Ages (ultimate) has a target although we do not know that it was ever printed.

## If it gets stuck

Stuck on the VICTORY screen with `GET /api/stats/status/local` repeating in `requests.log` every few seconds: the game wants the field `result` in that reply (GetMatchRecordStatusResponse, read from the game's code): 0 means "not ready yet, ask again", 1 or 2 lets it go on. The server answers `{"result": 1, ...}`. Before, the field was missing, which counts as 0. Restart the game to leave a screen that is stuck this way; the win itself was already saved.

- `requests.log` lists what the game asked the server; `UNHANDLED` lines still need replies.
- `launcher.log` shows what the launcher did.
- `server.log` shows server errors.
- Game errors: `HD-Adb.exe logcat -s Unity` (HD-Adb.exe is in the BlueStacks folder).

Not yet checked: 20 cards, 3 characters and 2 missions that `extract_data.py` did not read;
rewards for finishing missions; deleting and saving a deck.
**Missions are not exact copies of the original game.** The game files do not say which cards a mission deck gets, which cards are drawn, or the order, so the deck rules here (see the next paragraph) are guesses worked out by hand from gameplay videos, one mission at a time. Mission names, briefings and battle rules are also only filled in where a video showed them. Expect differences from the original.

Mission battles that only ask for Skylanders get 30 cards drawn at random from the cards you own that are element-less or match the three Skylanders' elements (about a third neutral: `NEUTRAL_SHARE`, a guess) (up to three copies of each, shuffled because the game draws in the order given); if fewer than 30 qualify, your other cards and then the three Skylanders' starter decks fill the rest (`story_deck()` in `server.py`, `DECK_SIZE`). This is a guess from gameplay videos where some teams drew only neutral cards and one drew cards of its Skylanders' elements; the real rule is not known. Tutorial and forced decks are unchanged. Until 2026-12-17 the first Skylander's starter deck was used.
The six card-type tooltips (gear, relic, snare, mute, subdue, bottle) are our own wording, since the game files hold none; the real wording is unknown.
Scan screen labels from videos: "PLACE CARD IN CROSSHAIRS" (`crosshairsmsgkey`), "QUICK MODE" / "ON", the main menu's SHOP, SPIN AVAILABLE and CARDS TO LIFE. The scan messages are "You have already added this card to your collection" (`ownedtip`, a good match for the game's own "owned by self" name) and "This card has been successfully added to your collection" (`purchasedtip`: the key exists in the game's scan scene; a gameplay video confirms the wording, read out after scanning Ob's Wand and other cards; that this key is the one shown is still a guess). The plural versions are made up by analogy.
Story missions pay the coins listed for each newly reached star (`star_coins()`); not yet checked in game.
Battle packs follow the real store page: Battle Pack 1 holds Spyro, Snap Shot and Stormblade, Battle Pack 2 Smash Hit, Trigger Happy and Hex (new ones unlocked, owned ones levelled up), plus 2 epic or ultimate cards, 4 rare cards, 3 fixed spell cards and 10 random cards, 22 in all (`BATTLE_PACK_HEROES`, `BATTLE_PACK_SPELLS`, `open_battle_pack()`). Battle Pack 2's fixed spells come from a YouTube video of one being opened (an early build): Concussion, Jackpot! and Impending Doom, each Skylander's more expensive common spell. Battle Pack 1's are a guess by the same rule: Dragon Dive, Trick Shot and Lightning Claw Stance. The store page shows the real wording too.

Advanced Training missions seen in a video: mission 3 is named GEAR with the briefing "You can equip your characters with gear that make them stronger. Let's try it!"; mission 4 is named RELICS ("Some cards create magical objects that help your Skylanders win battles. Let's see how!"); mission 5 is RANKING ("Your characters can attack, gain XP, and grow in power. I'll show you how!", 500 coins for one star, as in the game data); Basic Training mission 1 is CARDS & ATTACKING (briefing still unknown) and mission 2 is SWAPPING ("Your characters have signature cards that only they can play. Let's use them!"). The video showed 10 coins for one star and 0 for two and three, which matches the game data.
Finishing all three Advanced Training missions gives a one-time pack of 8 cards (`advanced_training_pack()`); the video showed the quest card "Complete Advanced Training" and a pack of 8, it always ends with one Skylander you do not own yet (two videos, Rip Tide and Countdown, so a start of 4 Skylanders and a Skylanders level of 4, as a later screenshot shows), and the 7 cards before it are random (like store packs, which cards is a guess) and three videos show it as a "QUEST COMPLETE" card ("Complete Advanced Training", 1 / 1, a card back, "ADVANCED TRAINING") after the last tutorial battle. The server now leaves a `QUEST` notice for it, like the daily quests' one, followed by the cards as a reward notice. The notice's `rewardParams` are `["BOOSTER", "1"]`: the quest card reads the first word as a QuestRewardUnit (GOLD, BOOSTER or CARD, found in the game's code) and uses the sprite of that name, so the earlier guess "PACK" left the pack icon black (the black icon was seen in game; `BOOSTER` not yet). At the end of any battle every notice with cards in it (this pack, or a free pack or wheel pack not yet shown) is held back in the save (`waiting_rewards`, `hold_back_card_rewards()`) and put back into the locker when the game next asks for the mission list with no other notice waiting, i.e. on the island map, as in the original (`release_waiting_rewards()`). Left in the locker, the post-battle screen could not draw the cards: it showed the +500 bonus once per card and then threw a NullReferenceException in `PostMatchSummaryManager.ShowCardReward` on every frame, leaving the VICTORY screen stuck. When the map actually asks for the list is a guess.
Mission names come from the quoted or "MISSION n:" part of the developer note in the game files. The Fire Realm briefing for mission 1, the Fire Realm battle rules and the briefing and extra battle rule of mission 2, and the names of missions 1 and 2 are written from a gameplay video in `ui_text.json`. Since 2026-12-18 every story mission of every realm has a name, a briefing and its battle rules in `ui_text.json` (only the first tutorial mission's briefing and the test and versus stages have none).

## Daily quests (win and card counting)

Each day three quests are drawn (seeded by the date, so the same all day) from: our own "win a new story mission", "spin the wheel" and "buy in the store", and the real game's kinds read from videos and screenshots: "Get 3 wins" (50 coins), "Get 4 wins with any Skylander of <element>" (80), "Get 5 wins with <Skylander>" (100, a Skylander you own), "Play 7 relics" (70), "Play 50 spells" (60) and "Play 10 gear cards" (70). We added four more (their rewards are our guess): "KO 5 enemies" (40), "Do 3000 damage" (50; later seen in a video exactly so: "Do 3000 damage", 50 coins, label DAMAGE), "Heal 1000 health" (50) and "Play 5 cards that cost 5 Energy" (40). Which quests appear and how often is a guess.

A finished battle's match record (`PUT /api/stats`, saved as `last_match.json`) is read by `record_match()`. A win is `Summary.WinningPlayerType == "PlayerA"` (a loss counts card plays but no win); the team is the player's `CharacterList`. `count_plays()` reads `EventList`: `DropCard` by PlayerA (card type from `CARDS`: Relic, OffensiveSpell/DefensiveSpell, OffensiveEquipment, GemCost 5), `CharKnockedOut` of PlayerB, and `CharHPChange` (damage to PlayerB, healing of PlayerA after round 0). Each counted battle prints a `match:` line to stdout. Checked in game on 2026-12-18 with real Fire Realm battles: counts matched the battles, a loss gave no win, and "Get 3 wins" rose to 2 / 3 after two wins. The relic, spell, KO, damage and healing counts were confirmed only through the printed counts, because those quests were not in that day's set.
