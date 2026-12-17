"""Read card, character and deck definitions from the game's own APK + OBB.

Usage: py -I extract_data.py <apk> <obb>   ->  writes gamedata.json next to this script.
"""
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

PATH_RE = re.compile(rb"jsonfiles/definitions/(cards|characters|decks|missions|buffs)/([a-z0-9_\-]+)")
DIALOG_RE = re.compile(
    rb'"dialogLocsKey"\s*:\s*"([^"\r\n]+)"\s*,\s*"dialog(?:Text)?"\s*:\s*"((?:[^"\\\r\n]|\\.)*)"')


def text_asset(data, brace):
    """Unity TextAsset layout: [len][name][pad to 4][len][text]. `brace` is near the text start."""
    for start in range(brace, max(brace - 8, 3), -1):
        size = struct.unpack_from("<i", data, start - 4)[0]
        if not 0 < size <= len(data) - start:
            continue
        for name_len in range(1, 100):
            name_at = start - 4 - (name_len + 3) // 4 * 4
            if name_at < 4:
                break
            if struct.unpack_from("<i", data, name_at - 4)[0] != name_len:
                continue
            name = data[name_at:name_at + name_len]
            if re.fullmatch(rb"[A-Za-z0-9_\-' ]+", name):
                return name.decode(), data[start:start + size]
    return None


def main(apk, obb):
    paths = {}   # lower-case asset name -> definition kind
    blobs = []
    for archive in (apk, obb):
        with zipfile.ZipFile(archive) as z:
            for entry in z.namelist():
                if not entry.startswith("assets/bin/Data/") or "/Managed/" in entry:
                    continue
                data = z.read(entry)
                for match in PATH_RE.finditer(data):
                    # The path's length is stored in front of it. Without it, a path that ends on
                    # a 4-byte boundary picks up the first byte of whatever follows.
                    size = struct.unpack_from("<i", data, match.start() - 4)[0]
                    full = PATH_RE.fullmatch(data, match.start(), match.start() + size)
                    kind, name = (full or match).groups()
                    paths[name.decode()] = kind.decode()
                blobs.append(data)

    found = {"cards": {}, "characters": {}, "decks": {}, "missions": {}, "buffs": {}}
    for data in blobs:
        for match in re.finditer(rb"\{\s*\"", data):
            asset = text_asset(data, match.start())
            if not asset:
                continue
            name, raw = asset
            kind = paths.get(name.lower())
            # Relic effects have no path, so they are recognised by their contents.
            if not kind and b'"BuffFlags"' in raw and b'"BuffName"' in raw:
                kind = "buffs"
            if not kind or name.startswith("_"):
                continue
            text = raw.decode("utf-8-sig", "replace")
            # The game's parser tolerates comments and trailing commas.
            text = re.sub(r"(?m)^\s*//.*$", "", text)
            text = re.sub(r",(\s*[}\]])", r"\1", text)
            try:
                found[kind][name] = json.loads(text)
            except json.JSONDecodeError:
                found[kind][name] = None  # id is still usable

    # The only English text shipped with the game: a partial file left in for debugging.
    for data in blobs:
        at = data.find(struct.pack("<i", 6) + b"loc_en")
        if at >= 0:
            size = struct.unpack_from("<i", data, at + 12)[0]
            text = data[at + 16:at + 16 + size].decode("utf-8-sig", "replace")
            found["strings"] = json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
            break

    # Tutorial and dialogue scripts carry the English next to each text key.
    strings = found.setdefault("strings", {})
    for data in blobs:
        for key, line in DIALOG_RE.findall(data):
            try:
                text = json.loads(b'"' + line + b'"', strict=False)
            except ValueError:
                continue
            if text:
                strings.setdefault(key.decode(), text)

    # Which card or Skylander each AR card picture is (the SCAN screen).
    targets = {}
    for data in blobs:
        for match in re.finditer(rb"NameGUIDMap", data):
            asset = text_asset(data, data.rfind(b"{", 0, match.start()))
            if asset and asset[0] == "archaractertable":
                text = asset[1].decode("utf-8-sig", "replace")
                targets = json.loads(re.sub(r",(\s*[}\]])", r"\1", text))["NameGUIDMap"]
    found["artargets"] = {name: item["DefID"] for name, item in targets.items()}

    out = Path(__file__).with_name("gamedata.json")
    out.write_text(json.dumps(found), encoding="utf-8")
    print(f"strings: {len(found.get('strings', {}))} read")
    print(f"artargets: {len(found['artargets'])} read")
    for kind, items in found.items():
        if kind in ("strings", "artargets"):
            continue
        expected = sum(1 for n, k in paths.items() if k == kind and not n.startswith("_"))
        broken = sum(1 for v in items.values() if v is None)
        print(f"{kind}: {len(items)} of {expected} read, {broken} with unreadable JSON")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
