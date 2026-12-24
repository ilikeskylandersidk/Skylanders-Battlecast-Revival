> **This project was made by Claude AI and play tested by me.**

<p align="center">
  <img src="images/slideshow.webp" width="800" alt="Gameplay, island map and store">
  <br><b>Gameplay · Island map · Store</b>
</p>

# Battlecast single-player revival

A stand-in server and patcher that lets Skylanders Battlecast (version 1.4.1187) run
single-player in BlueStacks 5 or on some [Android phones](#android-phones-set-up), after its official servers
were shut down.

This is a fan project, not affiliated with or endorsed by Activision. Skylanders and Battlecast
belong to their owners. You need your own copy of the game.

## What you need

- Windows with BlueStacks 5 in its default folder. A 32-bit Android 7 (Nougat) instance is
  preferred.
- Python 3 from python.org, including the "py launcher" option.
- A Java JDK (used once, to sign the patched APK).
- The game's APK and its OBB file.

## BlueStacks set up

1. Put your files like this, next to the `revival` folder:

       Skylanders-Battlecast-v1-4-1187.apk
       com.activision.skylanders.battlecast.sl\main.1187.com.activision.skylanders.battlecast.sl.obb
       revival\

2. In this folder, make the patched APK and read the game data:

       py -I revival\patch_apk.py Skylanders-Battlecast-v1-4-1187.apk
       py -I revival\extract_data.py Skylanders-Battlecast-v1-4-1187.apk com.activision.skylanders.battlecast.sl\main.1187.com.activision.skylanders.battlecast.sl.obb

3. In BlueStacks, switch on Settings > Advanced > Android Debug Bridge, then close BlueStacks.
4. Double-click `revival\Play Battlecast.bat`. The first run installs the game and takes a few
   minutes.
5. Optional: double-click `revival\Make desktop shortcut.bat` once to get a Battlecast shortcut on
   your desktop. Run it again if you move the folder.
6. Optional: to switch off the music or the sound effects, double-click `revival\Options.bat`.
7. Optional: to scan cards, follow [Scanning real cards](#scanning-real-cards) below.

## Android phones set up

The patched game also runs on an Android phone by itself. The server runs on the phone in
[Termux](https://github.com/termux/termux-app), so the PC is only needed to set it up and to update it.
Tested on a Pixel 4a (5G) with Android 11: the game reaches the main menu and scans a printed card.

The game is 32-bit (`armeabi-v7a`), so the phone must still run 32-bit apps. Many newer phones, such
as the Pixel 7 and later, cannot.

On the PC you need steps 1 and 2 of [BlueStacks set up](#bluestacks-set-up) (and, if you want Cards to Life,
step 1 of [Scanning on an Android phone](#scanning-on-an-android-phone)), plus `adb` from Google's
[Platform Tools](https://developer.android.com/tools/releases/platform-tools). BlueStacks is not needed.

1. On the phone, switch on **Developer options > USB debugging**, plug it into the PC and allow the
   connection. `adb devices` shows the phone's serial number.
2. Install the game and its data. This copies about 850 MB:

       py -I revival\phone\install_phone.py adb <serial>

   Give the full path to `adb.exe` in place of `adb` if it is not on your PATH.
3. Install Termux from its GitHub releases: the `github-debug` `arm64-v8a` APK (tested with v0.118.3).
   The next step needs this debug build. Play Protect may warn about it. Open Termux once and run:

       pkg install python

4. Copy the server to the phone, from the folder that holds `revival`:

       adb shell mkdir -p /data/local/tmp/bc
       adb push revival\server.py revival\scan.py revival\set_vuforia_key.py revival\gamedata.json revival\ui_text.json revival\card_text.json revival\card_names.json revival\effect_text.json revival\foil.html revival\scan.html /data/local/tmp/bc/
       adb shell chmod -R a+rX /data/local/tmp/bc
       adb shell run-as com.termux mkdir -p files/home/battlecast
       adb shell run-as com.termux cp -r /data/local/tmp/bc/. files/home/battlecast/
       adb shell rm -r /data/local/tmp/bc

5. To play, start the server in Termux, then open Battlecast:

       cd ~/battlecast && nohup python $HOME/battlecast/server.py --port 8080 > server.log 2>&1 &

**One-tap start (optional).** Install [Termux:Widget](https://github.com/termux/termux-widget/releases)
(the `github.debug` APK, tested with v0.15.0), then make a file `~/.shortcuts/Battlecast` in Termux with
these lines and run `chmod 700 ~/.shortcuts/Battlecast`:

    #!/data/data/com.termux/files/usr/bin/bash
    pgrep -f battlecast/server.py >/dev/null || (cd ~/battlecast && nohup python $HOME/battlecast/server.py --port 8080 > server.log 2>&1 &)
    am start -n com.activision.skylanders.battlecast.sl/com.unity3d.player.UnityPlayerNativeActivity >/dev/null 2>&1

Add the Termux:Widget shortcut to the home screen and pick **Battlecast**. If tapping it does not open
the game, allow Termux to display over other apps.

Good to know:

- The phone keeps its own progress (`battlecast/save.json` in Termux), separate from the PC's.
- To update, repeat step 4 (it leaves your progress alone), then restart the phone or stop the server
  with `pkill -f battlecast/server.py` in Termux and start it again. Close the game too.

## Scanning real cards

The game's own Cards to Life screen works if you bring your own Vuforia licence key (the built-in one was
canceled). You start with a small starter set of Skylanders and cards; scanning a Skylander card
unlocks that Skylander, and each new printed spell or item card adds one copy (up to ten).

Repeat scans: `ALLOW_REPEAT_SCANS` in `revival\server.py` is `True` here, so any scan counts: the
same printed card again, or a card whose edge the camera could not read, unlocks it or raises its
level. Set it to `False` if you want each real printed card to count only once.
Playing the new-Skylander tunnel animation needs the server's `device_quality` to be `hq` (it is), and
the **Quick Mode** switch on the scan screen set to off; Quick Mode skips the tunnel.

### Getting a Vuforia key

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
   file on your PC and into the game on BlueStacks or your phone.

The portal's menus change from time to time, so the names above may differ a little. Whether every
newly issued development key works with the (old) Vuforia version inside the game has not been
tested here.

### Scanning on BlueStacks

1. Save your Vuforia licence key as `revival\vuforia_key.txt`. It never leaves your PC.
2. Build the scan version: `py -I revival\patch_apk.py Skylanders-Battlecast-v1-4-1187.apk --scan`
   (writes `Battlecast-scan.apk`).
3. Start with `Play Battlecast.bat`. When both files exist, it installs that version and puts your
   key into the Cards to Life screen. Otherwise Cards to Life stays off.
4. BlueStacks mirrors its camera picture by default, and no card matches then. Close BlueStacks and
   in `C:\ProgramData\BlueStacks_nxt\bluestacks.conf` set `camera_backend="ffmpeg"` and
   `camera_device="<your camera's name>"` for your instance.

The camera can take about 10 seconds to start after you press Cards to Life. Without a key,
`http://127.0.0.1:8080/scan` (while the game runs) reads a card's printed name from a webcam
instead and adds a copy.

### Scanning on an Android phone

1. Before you run the phone install script, save your key as `revival\vuforia_key.txt` and build the scan
   version: `py -I revival\patch_apk.py Skylanders-Battlecast-v1-4-1187.apk --scan`.
2. Follow [Android phones set up](#android-phones-set-up). The install script then installs the scan version
   and puts your key into the Cards to Life screen. If you set the phone up without a key, run the script
   (step 2 there) again.
3. In the game, press **Cards to Life**, allow the camera if asked, and point the phone at the card.

The BlueStacks camera settings above do not apply to a phone. If Cards to Life shows no picture, allow the
camera for Battlecast in the phone's app settings. The `/scan` webcam page needs Windows, so it does not
work on a phone.

## What works

- Story missions
- Quests and the daily spin
- Store
- Card scanning (needs your own Vuforia key, see below)
- Magic tickets
- Levelling up cards, with silver and gold looks

Real-money purchases are blocked. Versus, friends and achievements do not work.

### Levelling up

LEVEL UP in the Collection costs coins or a magic ticket, levels 1 to 20. A card turns silver at
level 10 and gold at level 20. The prices (100 coins for a common, 150 for a rare, 600 for an
ultimate, from gameplay videos; 200 for an epic is a guess) are flat per level: edit `LEVEL_PRICE`
and `MAX_LEVEL` in `revival\server.py` to change them.

`effect_text.json` holds names and descriptions for villain cards and effects, worded by this
project from what each one does. They are not the game's original text.

### How the single-player game behaves

Most numbers come from gameplay videos of the original game on YouTube (from when its servers were still online); anything marked "guess" is invented.

- **Start:** 0 coins, 30 element-less cards, and 3 Skylanders: Trigger Happy, Spitfire and a random
  third one (YouTube gameplay videos showed Jet-Vac and Pop Fizz; the pool is a guess). Finishing the last tutorial
  battle gives 500 coins and the Advanced Training pack of 8 cards, which ends with a fourth Skylander.
- **Daily spin:** 10 slots (50 or 20 coins, single cards, three packs of 8). The order was read from a
  screenshot. One free spin, then the next one 12 hours later (a guess). Until then you can spin
  again for 50 coins a spin. The 5th day in a row is a super spin with cards of every rarity and a pack.
- **Free pack:** 3 cards, one rare (an epic 8% of the time, a guess) and two commons (either can be a Skylander), then 4 hours until the next one (as a
  YouTube gameplay video showed right after claiming; the reply format of this request is unconfirmed).
- **Store (coins):** three featured cards a day, always a common for 5 coins, a common for 25 and a
  rare for 200, new ones at local midnight (the real reset time is unknown). On about 1 day in 20
  the third card is an epic for 750 coins (the price is from a screenshot, the chance is a guess).
  A card you already own at level 10 cannot be bought (it shows "unavailable"). Booster packs of 8
  cards cost 500 coins and battle packs of 22 cost 1400 (the real battle pack price, seen in a YouTube gameplay video).
  Battle Pack 1 always has Spyro, Snap Shot and Stormblade, Battle Pack 2 Smash Hit, Trigger Happy and Hex, plus
  2 epic or ultimate, 4 rare, 3 fixed spell and 10 random cards, as the real store page lists. Battle Pack 2's
  fixed spells (Concussion, Jackpot!, Impending Doom) are from a YouTube video; Battle Pack 1's are a guess.
- **Duplicates:** a duplicate card or Skylander from a pack, the store or a scan levels it up (to 10).
  From level 10 on, a duplicate from a pack or the wheel gives 60 coins instead (120 for a gold card).
- **Quests:** three a day, drawn from a list: the first-day "Complete Advanced Training" (it appears
  once basic training is done and its reward is the pack above), spin the wheel (50 coins), buy in
  the store (50) and, from the second day on, "win a story mission" (150, a guess). The real game's
  kinds are in too: Get 3 wins (50), Get 4 wins with a Skylander element (80), Get 5 wins with one
  Skylander you own (100), Play 7 relics (70), Play 50 spells (60) and Play 10 gear cards (70).
  We added KO 5 enemies (40), Do 3000 damage (50), Heal 1000 health (50) and Play 5 cards that cost
  5 Energy (40); those four rewards are guesses. After each battle the server reads the game's match
  record: wins count only when you win, and card plays, KOs, damage and healing count win or lose.
  Checked in real Fire Realm battles on 2026-12-18. A finished quest shows once, as QUEST COMPLETE,
  and then leaves the quest screen. Details are in `revival\README.md`.
- **Auto Fill:** with only the 30 starter cards it lists them all, one copy each, by cost and name. With
  element cards the rule is a guess (10 element-less cards, 20 of the team's elements, in a fixed order).
- **Card opening animations are not accurate:** the original shows a pack's cards in a row; here the cards appear one at a time as you tap (the free pack in the store shows nothing there and the cards show up on the main menu after you leave the store; the Advanced Training pack is also shown one card at a time). The animations differ, but every card and Skylander is still added to your collection and its levels and coins are right. The new-Skylander animation after a scan does play.

## If it gets stuck

Look at `launcher.log`, `server.log` and `requests.log` (lines marked `UNHANDLED` are requests
the server does not answer yet) in the `revival` folder.
