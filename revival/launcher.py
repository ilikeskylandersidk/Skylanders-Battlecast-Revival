"""Start the server, BlueStacks and Battlecast, installing the game first if needed.

Run through "Play Battlecast.bat", which uses pyw so that no window shows; messages then go to
launcher.log and problems pop up in a message box. Needs Android Debug Bridge switched on in BlueStacks.
"""
import ctypes
import hashlib
import re
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
PACKAGE = "com.activision.skylanders.battlecast.sl"
OBB_NAME = f"main.1187.{PACKAGE}.obb"
OBB = HERE.parent / PACKAGE / OBB_NAME
APK = HERE / "Battlecast-patched.apk"
BLUESTACKS = Path(r"C:\Program Files\BlueStacks_nxt")
CONFIG = Path(r"C:\ProgramData\BlueStacks_nxt\bluestacks.conf")
PREFERRED = "Nougat32"   # 32-bit Android 7; other instances are a fallback
PORT = 8080
BUNDLE_VERSION = "1.4.1187[1.0.0]"   # what the game expects in localVersion.txt
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # stops helper programs flashing windows

sys.path.insert(0, str(HERE))   # -I leaves this folder out
import set_vuforia_key


def setting(name):
    match = re.search(rf'^{re.escape(name)}="(.*)"', CONFIG.read_text(errors="replace"), re.M)
    return match.group(1) if match else None


def pick_instance():
    names = re.findall(r'^bst\.instance\.([^.]+)\.adb_port=', CONFIG.read_text(errors="replace"), re.M)
    if not names:
        raise SystemExit("No BlueStacks instance found. Open BlueStacks once, then close it.")
    return PREFERRED if PREFERRED in names else names[0]


def cameras():
    """Names of the cameras plugged in now, as Windows (and BlueStacks' ffmpeg) call them."""
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-PnpDevice -Class Camera,Image -PresentOnly -Status OK "
                          "| ForEach-Object FriendlyName"],
                         capture_output=True, text=True, creationflags=QUIET).stdout
    return [line.strip() for line in out.splitlines() if line.strip()]


def fix_camera(instance):
    """Stop the scan camera being mirrored, before BlueStacks starts (it reads this only then).

    BlueStacks' default "qt" camera mirrors the picture, so no card matches. It sometimes puts
    that setting back, so it is set again on every start: the "ffmpeg" backend and a real
    camera, a plugged-in USB camera first, never the black-and-white IR camera.
    """
    found = [name for name in cameras() if " IR " not in f" {name} "]
    if not found:
        print("No camera found; the BlueStacks camera setting is left as it is.")
        return
    device = next((n for n in found if not n.lower().startswith("integrated")), found[0])
    want = {"camera_backend": "ffmpeg", "camera_device": device}
    text = CONFIG.read_bytes().decode("utf-8", errors="surrogateescape")
    end = "\r\n" if "\r\n" in text else "\n"   # keep the file's own line endings
    new = text
    for key, value in want.items():
        line = f'bst.instance.{instance}.{key}="{value}"'
        new, count = re.subn(rf'^bst\.instance\.{re.escape(instance)}\.{key}=".*?"(?=\r?$)',
                             lambda _: line, new, flags=re.M)
        if not count:
            new = new.rstrip("\r\n") + end + line + end
    if new != text:
        try:
            CONFIG.write_bytes(new.encode("utf-8", errors="surrogateescape"))
            print(f"BlueStacks camera set to {device} (ffmpeg, not mirrored).")
        except OSError as problem:
            print(f"Could not set the BlueStacks camera: {problem}")


def virtualization_off():
    # With Hyper-V running, Windows reports the firmware flag as False, so check both.
    check = ("-not (Get-CimInstance Win32_ComputerSystem).HypervisorPresent -and "
             "-not (Get-CimInstance Win32_Processor).VirtualizationFirmwareEnabled")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", check],
                         capture_output=True, text=True, creationflags=QUIET).stdout
    return out.strip() == "True"


def player_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq HD-Player.exe"],
                         capture_output=True, text=True, creationflags=QUIET).stdout
    return "HD-Player.exe" in out


class Device:
    def __init__(self, port):
        self.address = f"127.0.0.1:{port}"
        self.alias = f"emulator-{int(port) - 1}"   # ADB's other name for the same instance
        self.serial = self.address

    def adb(self, *args):
        return subprocess.run([str(BLUESTACKS / "HD-Adb.exe"), *args],
                              capture_output=True, text=True, errors="replace", creationflags=QUIET)

    def run(self, *args):
        return self.adb("-s", self.serial, *args)

    def drop_duplicate(self):
        """Keep one ADB entry: with two, HD-Adb refuses "reverse" even when given -s."""
        if f"{self.alias}\tdevice" in self.adb("devices").stdout:
            self.adb("disconnect", self.address)
            self.serial = self.alias
        else:
            self.adb("connect", self.address)
            self.serial = self.address

    def link_server(self, attempts=10):
        """Let the game reach this PC's server at 127.0.0.1, restoring the link if lost."""
        link = f"tcp:{PORT}"
        for _ in range(attempts):
            self.drop_duplicate()
            if link in self.run("reverse", "--list").stdout:
                return True
            self.run("reverse", link, link)
            time.sleep(1)
        return False

    def wait_until_ready(self, seconds=240):
        end = time.time() + seconds
        while time.time() < end:
            subprocess.run([str(BLUESTACKS / "HD-Adb.exe"), "connect", self.address],
                           capture_output=True, creationflags=QUIET)
            if self.run("shell", "getprop", "sys.boot_completed").stdout.strip() == "1":
                return
            time.sleep(3)
        raise SystemExit("BlueStacks did not finish starting. Is Android Debug Bridge on?")


def install(device):
    stamp = HERE / "installed.txt"
    apk = set_vuforia_key.SCAN_APK if set_vuforia_key.enabled() else APK
    version = str(apk.stat().st_mtime_ns)
    present = PACKAGE in device.run("shell", "pm", "list", "packages", PACKAGE).stdout
    if not present or not stamp.exists() or stamp.read_text() != version:
        print("Installing the game...")
        result = device.run("install", "-r", str(apk))
        # BlueStacks' HD-Adb can report "Success" on stderr rather than stdout.
        if "Success" not in (result.stdout + result.stderr).split():
            raise SystemExit("Install failed. If an unpatched copy of the game is installed, "
                             "remove it first.\n" + result.stdout + result.stderr)
        stamp.write_text(version)

    target = f"/sdcard/Android/obb/{PACKAGE}/{OBB_NAME}"
    if str(OBB.stat().st_size) not in device.run("shell", "ls", "-l", target).stdout.split():
        print("Copying the game data (about 500 MB, first time only)...")
        device.run("shell", "mkdir", "-p", target.rsplit("/", 1)[0])
        result = device.run("push", str(OBB), target)
        if result.returncode:
            raise SystemExit("Copying the game data failed:\n" + result.stderr)


def unpack_bundles(device):
    """Copy the game's asset bundles out of the game data, if any are missing.

    The game's own unpacker can skip files and still mark itself finished.
    """
    target = f"/sdcard/Android/data/{PACKAGE}/files/assets/AssetBundles"
    with zipfile.ZipFile(OBB) as data:
        wanted = [e for e in data.infolist()
                  if e.filename.startswith("assets/AssetBundles/") and not e.is_dir()]
        checked = [e for e in wanted if e.filename != set_vuforia_key.ENTRY]   # see set_scan_scene
        listing = device.run("shell", f"find {target} -type f -exec ls -ln {{}} +").stdout
        present = {}
        for line in listing.splitlines():
            fields = line.split()
            if len(fields) > 4 and "/AssetBundles/" in line:
                present[line.split("/files/", 1)[-1]] = fields
        if all(str(e.file_size) in present.get(e.filename, []) for e in checked):
            return
        print("Unpacking the game's asset bundles (about 350 MB, first time only)...")
        device.run("shell", "am", "force-stop", PACKAGE)
        with tempfile.TemporaryDirectory() as temp:
            data.extractall(temp, wanted)
            local = Path(temp) / "assets" / "AssetBundles"
            (local / "localVersion.txt").write_text(BUNDLE_VERSION)
            device.run("shell", "rm", "-rf", target)
            device.run("shell", "mkdir", "-p", target)
            # Pushing a whole folder failed here ("secure_mkdirs failed: Operation not permitted",
            # on stdout), so make the folders, then push the files one by one.
            files = sorted(p for p in local.rglob("*") if p.is_file())
            folders = sorted({p.parent.relative_to(local).as_posix() for p in files} - {"."})
            device.run("shell", "mkdir -p " + " ".join(f"{target}/{f}" for f in folders))
            for path in files:
                result = device.run("push", str(path), f"{target}/{path.relative_to(local).as_posix()}")
                if result.returncode:
                    raise SystemExit("Unpacking the asset bundles failed:\n" + result.stdout + result.stderr)


def set_scan_scene(device):
    """Give the SCAN screen your Vuforia key, or the original scene when SCAN is off."""
    scene = set_vuforia_key.scene(set_vuforia_key.enabled())
    target = set_vuforia_key.TARGET
    if hashlib.md5(scene).hexdigest() in device.run("shell", "md5sum", target).stdout.split():
        return
    device.run("shell", "am", "force-stop", PACKAGE)
    with tempfile.TemporaryDirectory() as temp:
        local = Path(temp) / "ar"
        local.write_bytes(scene)
        result = device.run("push", str(local), target)
        if result.returncode:
            raise SystemExit("Copying the scan screen failed:\n" + result.stderr)


def main():
    for needed in (APK, OBB, HERE / "gamedata.json", BLUESTACKS / "HD-Player.exe", CONFIG):
        if not needed.exists():
            raise SystemExit(f"Missing: {needed}")
    if virtualization_off():
        raise SystemExit("BlueStacks cannot start: virtualization (AMD: SVM Mode) is off "
                         "in this PC's BIOS. Switch it on once, then run this again.")
    if setting("bst.enable_adb_access") != "1":
        raise SystemExit("Switch this on once: BlueStacks > Settings > Advanced > "
                         "Android Debug Bridge.\nThen close BlueStacks and run this again.")
    instance = pick_instance()
    port = setting(f"bst.instance.{instance}.status.adb_port") or "5555"

    log = (HERE / "server.log").open("w")
    server = subprocess.Popen([sys.executable, "-I", str(HERE / "server.py"), "--port", str(PORT)],
                              stdout=log, stderr=subprocess.STDOUT,
                              creationflags=QUIET)
    try:
        time.sleep(1)
        if server.poll() is not None:
            raise SystemExit(f"The server did not start - see {HERE / 'server.log'}")
        print("Starting BlueStacks...")
        if not player_running():
            fix_camera(instance)
            subprocess.Popen([str(BLUESTACKS / "HD-Player.exe"), "--instance", instance])
        device = Device(port)
        device.wait_until_ready()
        install(device)
        unpack_bundles(device)
        set_scan_scene(device)
        if not device.link_server():
            raise SystemExit("The game cannot reach the server. Close other BlueStacks "
                             "windows and Android devices, then run this again.")
        import options      # the Music and Sound effects switches from Options.bat
        options.apply_sound(device)
        device.run("shell", "monkey", "-p", PACKAGE,
                   "-c", "android.intent.category.LAUNCHER", "1")
        print("Game started. The server stays on until BlueStacks is closed.")
        while player_running():
            time.sleep(3)
            device.link_server()   # BlueStacks can drop the link while it settles
    finally:
        server.terminate()


def report(problem):
    """Show why the game did not start."""
    print(problem, flush=True)
    if windowless:
        ctypes.windll.user32.MessageBoxW(None, str(problem), "Battlecast", 0x10)
    else:
        input("Press Enter to close.")


if __name__ == "__main__":
    windowless = sys.stdout is None   # started with pyw
    if windowless:
        sys.stdout = sys.stderr = (HERE / "launcher.log").open("w", buffering=1)
    try:
        main()
    except SystemExit as problem:
        report(problem)
    except Exception as problem:
        traceback.print_exc()
        report(problem)
