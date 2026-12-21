"""A small window with mod options. Run through "Options.bat".

Music and Sound effects switches. The game has no sound settings of its own, but it keeps its sound
files (Wwise banks and streamed .wem files) in BlueStacks' storage. Switching one off renames its
files to *.off so the game finds nothing to play; switching it back renames them back.
  music:          the streamed tracks listed in the *_music.txt bank notes
  sound effects:  every other bank and streamed file (effects and voices), except Init.bnk
The game reads these files as it starts, so a change shows after the game restarts. The choice is
saved in options.json, and "Play Battlecast.bat" applies it each time it starts the game.
"""
import json
import re
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))   # -I leaves this folder out
import launcher

OPTIONS = HERE / "options.json"
AUDIO = f"/sdcard/Android/data/{launcher.PACKAGE}/files/assets/Audio/GeneratedSoundBanks/Android"
LANGUAGE = "English(US)"       # sub-folder with the voices and most effects (menu buttons, spells)
KEEP = {"Init.bnk"}            # the sound engine's settings bank: never renamed


def load():
    try:
        return json.loads(OPTIONS.read_text())
    except (OSError, ValueError):
        return {}


def save(options):
    OPTIONS.write_text(json.dumps(options, indent=2))


def connected_device():
    """The BlueStacks instance the launcher uses, if it is running with ADB on; else None."""
    if not launcher.player_running():
        return None
    instance = launcher.pick_instance()
    device = launcher.Device(launcher.setting(f"bst.instance.{instance}.status.adb_port") or "5555")
    device.drop_duplicate()
    if device.run("shell", "getprop", "sys.boot_completed").stdout.strip() != "1":
        return None
    return device


def sound_files(device):
    """(music files, effect files) by their normal names, or None if the game has not unpacked them."""
    names = device.run("shell", f"ls {AUDIO}").stdout.split()
    names += [f"{LANGUAGE}/{n}" for n in device.run("shell", f"ls '{AUDIO}/{LANGUAGE}'").stdout.split()]
    names = [n[:-4] if n.endswith(".off") else n for n in names]
    if not any(n.endswith(".bnk") for n in names):
        return None
    notes = device.run("shell", f"cat {AUDIO}/*_music.txt").stdout
    music = set(re.findall(r"\t(\d+\.wem)\t\\Actor-Mixer Hierarchy\\Music\\", notes))
    effects = {n for n in names if n.endswith((".bnk", ".wem")) and n not in music | KEEP
               and not n.endswith("_music.bnk")}
    return sorted(music), sorted(effects)


def switch(device, files, on):
    """Rename files to name.off (off) or back (on). Does nothing to files already that way."""
    old, new = ('"$f.off"', '"$f"') if on else ('"$f"', '"$f.off"')
    for start in range(0, len(files), 40):      # a few at a time: ADB cuts off long commands
        names = " ".join(f"'{name}'" for name in files[start:start + 40])  # quoted: English(US)
        device.run("shell", f"cd {AUDIO} && for f in {names}; do "
                            f"[ -e {old} ] && mv {old} {new}; done; true")


def apply_sound(device, options=None):
    """Make the sound files match the saved switches. Returns True if it could."""
    options = load() if options is None else options
    found = sound_files(device)
    if not found:
        return False
    music, effects = found
    switch(device, music, options.get("music", True))
    switch(device, effects, options.get("effects", True))
    return True


def game_running(device):
    return bool(device.run("shell", "pidof", launcher.PACKAGE).stdout.strip())


def main():
    options = load()
    window = tk.Tk()
    window.title("Battlecast options")
    window.resizable(False, False)
    frame = ttk.Frame(window, padding=16)
    frame.pack()

    music = tk.BooleanVar(value=options.get("music", True))
    effects = tk.BooleanVar(value=options.get("effects", True))
    status = tk.StringVar()

    def changed():
        options["music"], options["effects"] = music.get(), effects.get()
        save(options)
        try:
            device = connected_device()
        except SystemExit:
            device = None
        if device and apply_sound(device, options):
            status.set("Saved. Restart the game to hear the change." if game_running(device)
                       else "Saved.")
        else:
            status.set("Saved. It takes effect when you start the game.")

    ttk.Checkbutton(frame, text="Music", variable=music, command=changed).pack(anchor="w")
    ttk.Checkbutton(frame, text="Sound effects (and voices)", variable=effects,
                    command=changed).pack(anchor="w", pady=(4, 0))
    ttk.Label(frame, text="Changes show the next time the game starts.",
              foreground="gray").pack(anchor="w", pady=(8, 0))
    ttk.Label(frame, textvariable=status).pack(anchor="w", pady=(6, 0))
    ttk.Button(frame, text="Close", command=window.destroy).pack(anchor="e", pady=(10, 0))
    window.mainloop()


if __name__ == "__main__":
    main()
