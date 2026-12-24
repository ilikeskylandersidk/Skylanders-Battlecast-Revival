"""Install the patched Battlecast (scan version when the Vuforia key is set) and its game data on a
phone over USB, using the same steps as launcher.py does for BlueStacks.
Usage: py -I install_phone.py <adb.exe> <serial> [adb server port]"""
import subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import launcher

class Phone:
    def __init__(self, adb, serial, port):
        self.base = [adb] + (["-P", port] if port else []) + ["-s", serial]
    def run(self, *args):
        if args[0] == "push":
            # Android 11 refuses a direct push into Android/obb and Android/data ("remote fchown
            # failed"), so push to /data/local/tmp and copy it into place from there.
            first = self.adb("push", args[1], "/data/local/tmp/phone_push")
            if first.returncode:
                return first
            # The copy belongs to adb's shell user, and Android 11 shows apps Android/obb as it is on
            # disk, so the game could not read its own data (it then loads again and again):
            # let every app read the file and its folder.
            folder = args[2].rsplit("/", 1)[0]
            return self.adb("shell", f"cp /data/local/tmp/phone_push '{args[2]}' && rm /data/local/tmp/phone_push"
                                     f" && chmod 664 '{args[2]}' && chmod 775 '{folder}'")
        return self.adb(*args)

    def adb(self, *args):
        for attempt in range(5):   # the adb server is shared and can be briefly busy
            result = subprocess.run(self.base + list(args), capture_output=True, text=True, errors="replace")
            if "cannot connect to daemon" not in result.stderr + result.stdout:
                return result
            time.sleep(3)
        return result

phone = Phone(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
# install() keeps its "installed.txt" stamp next to launcher.py; point it here for the phone.
real_here, launcher.HERE = launcher.HERE, Path(__file__).resolve().parent
launcher.install(phone)
launcher.HERE = real_here
launcher.unpack_bundles(phone)
launcher.set_scan_scene(phone)
print("done")
