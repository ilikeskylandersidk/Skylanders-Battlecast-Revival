# Skylanders Battlecast single-player revival

Read `revival\README.md` for the file list. Run on this laptop with BlueStacks 5.

## Rules from the user
- Only use BlueStacks and its ADB connection. No screen control of the computer.
- The user may be playing. Say so before restarting the game.

## Running
- `revival\Play Battlecast.bat` starts the server, BlueStacks and the game with no window (`launcher.log`)
  (add `%LOCALAPPDATA%\Programs\Python\Launcher` to PATH when starting it from a tool shell).
- Python launcher: `%LOCALAPPDATA%\Programs\Python\Launcher\py.exe` (use `-I`).
- ADB: `C:\Program Files\BlueStacks_nxt\HD-Adb.exe`, device `emulator-5554`.
- Screenshot: `HD-Adb shell screencap -p /sdcard/s.png`, then `HD-Adb pull`. Tap: `shell input tap X Y`
  (screen is 1600x900).
- The server reads text at startup: restart it after changing `server.py` or the JSON files.
- Logs: `revival\requests.log` (unknown calls say UNHANDLED), `revival\server.log`, `HD-Adb logcat -s Unity`.

## Where things stand (2026-12-16)
Working: install, main menu, tutorial battle, dialogue and most labels.

Done and loaded by the last restart, not yet checked in game:
- Killswitches in `server.py`: True means ON. They were all False, which caused the
  `error_type_scanunavailable` / `questsunavailable` popups that stuck the game.
- `/api/commerce/sku` now answers (the store and collection crashed without it).
- `game_strings()` uses `card_text.json` (from `fetch_card_text.py`, 300 pages, source
  chosen by the user) for card, Skylander ability and buff text.
- `extract_data.py` also extracts `buffs` into `gamedata.json`.
- `error_type_*` messages are in `ui_text.json`.

To do:
1. The Daily Spin popup now opens at the main menu. It shows raw keys `label_day_1`..`label_day_5`
   and `daily_spin_popup_free_spin_available` (add to `ui_text.json`). Check that it can be spun
   or closed; its server calls may be missing.
2. Check in game: quests, store, scan, collection, card and ability text. Switching features on may
   expose more missing replies or labels (versus is left off).
3. Update the text section of `revival\README.md`.
4. Tell the user what still lacks text: 78 of 304 collectable cards have none (mostly `*_reward`
   cards and ones the website lacks or spells differently), and 21 loc_en entries still have `$`
   placeholders that the game data could not fill. Five cards' website text disagrees with the game
   numbers (Boo!, Portal Blast, Paralyzing Ink, Bat Attack, Training Heal Teamswap). Current list:
   `py -I -B -X utf8 <report script> revival`, or load `server.py` and check `STRINGS`.
