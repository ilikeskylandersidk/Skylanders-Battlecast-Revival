"""Put your own Vuforia licence key into the game's card scanning scene (experimental).

Usage: py -I set_vuforia_key.py            build from vuforia_key.txt and send it to BlueStacks
       py -I set_vuforia_key.py --check    build and verify only, send nothing
       py -I set_vuforia_key.py --restore  send the original scene back

The key is a field in the "scenes/ar" asset bundle, which the game reads from its unpacked
folder, so the APK and the game data stay as they are. Only the Python standard library is used.
You do not normally need to run this: when vuforia_key.txt and Battlecast-scan.apk exist,
launcher.py installs that build and sends the scene itself.
"""
import lzma
import re
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
PACKAGE = "com.activision.skylanders.battlecast.sl"
OBB = HERE.parent / PACKAGE / f"main.1187.{PACKAGE}.obb"
ENTRY = "assets/AssetBundles/scenes/ar"
TARGET = f"/sdcard/Android/data/{PACKAGE}/files/{ENTRY}"
ADB = r"C:\Program Files\BlueStacks_nxt\HD-Adb.exe"
KEY_FILE = HERE / "vuforia_key.txt"
OUT = HERE / "ar_bundle.tmp"
SCAN_APK = HERE / "Battlecast-scan.apk"     # patch_apk.py --scan


def enabled():
    """SCAN is on when there is a key to put in and a game build with the button working.

    On a phone (the server runs in Termux) the build is already installed, so there is no APK to find.
    """
    on_phone = "/com.termux/" in HERE.as_posix()
    return KEY_FILE.exists() and (on_phone or SCAN_APK.exists())


def read_key():
    key = "".join(KEY_FILE.read_text(encoding="utf-8-sig").split()).encode()
    if len(key) < 300 or not re.fullmatch(rb"A[A-Za-z0-9+/=]+", key):
        raise SystemExit("vuforia_key.txt does not look like a whole Vuforia licence key.")
    return key


def scene(with_key):
    """The scan screen's bundle, with your key or as the game shipped it."""
    if with_key:
        return build(read_key())
    with zipfile.ZipFile(OBB) as game:
        return game.read(ENTRY)


def lz4(src, size):
    out, i = bytearray(), 0

    def length(n):
        nonlocal i
        if n == 15:
            while True:
                i += 1
                n += src[i - 1]
                if src[i - 1] != 255:
                    break
        return n

    while i < len(src):
        token = src[i]
        i += 1
        n = length(token >> 4)
        out += src[i:i + n]
        i += n
        if i >= len(src):
            break
        offset = src[i] | src[i + 1] << 8
        i += 2
        for _ in range(length(token & 15) + 4):
            out.append(out[-offset])
    assert len(out) == size
    return bytes(out)


def unpack(data, size, kind):
    if kind == 0:
        return data
    if kind == 1:
        props, dictionary = data[0], struct.unpack("<I", data[1:5])[0]
        filters = [{"id": lzma.FILTER_LZMA1, "dict_size": dictionary, "lc": props % 9,
                    "lp": props // 9 % 5, "pb": props // 45}]
        return lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=filters).decompress(data[5:], size)
    return lz4(data, size)


def read_bundle(raw):
    """Return (header up to the sizes, [(name, status, content)])."""
    pos = raw.index(b"\0") + 1 + 4
    for _ in range(2):
        pos = raw.index(b"\0", pos) + 1
    header = raw[:pos]
    _, packed, size, flags = struct.unpack(">qIII", raw[pos:pos + 20])
    pos += 20 + raw.startswith(b"UnityWeb")   # the Web variant has one extra byte
    if flags & 0x80:
        info = raw[-packed:]
    else:
        info, pos = raw[pos:pos + packed], pos + packed
    info = unpack(info, size, flags & 0x3F)
    count = struct.unpack(">I", info[16:20])[0]
    at, blocks = 20, []
    for _ in range(count):
        size, packed, block_flags = struct.unpack(">IIH", info[at:at + 10])
        blocks.append(unpack(raw[pos:pos + packed], size, block_flags & 0x3F))
        pos += packed
        at += 10
    data = b"".join(blocks)
    nodes, count, at = [], struct.unpack(">I", info[at:at + 4])[0], at + 4
    for _ in range(count):
        offset, size, status = struct.unpack(">qqI", info[at:at + 20])
        end = info.index(b"\0", at + 20)
        nodes.append((info[at + 20:end], status, data[offset:offset + size]))
        at = end + 1
    return header, nodes


def write_bundle(header, nodes):
    """Write the bundle back uncompressed."""
    data = b"".join(content for _, _, content in nodes)
    info = bytes(16) + struct.pack(">IIIH", 1, len(data), len(data), 0) + struct.pack(">I", len(nodes))
    offset = 0
    for name, status, content in nodes:
        info += struct.pack(">qqI", offset, len(content), status) + name + b"\0"
        offset += len(content)
    extra = b"\0" if header.startswith(b"UnityWeb") else b""
    total = len(header) + 20 + len(extra) + len(info) + len(data)
    return header + struct.pack(">qIII", total, len(info), len(info), 0x140) + extra + info + data


def objects(asset):
    """Object table of a Unity 5.3 serialized file: (position of the entry, start, size)."""
    _, file_size, version, data_offset = struct.unpack(">4I", asset[:16])
    assert version == 15 and asset[16] == 0 and file_size == len(asset), "unexpected asset format"
    at = asset.index(b"\0", 20) + 1 + 4
    type_tree = asset[at]
    count = struct.unpack_from("<i", asset, at + 1)[0]
    at += 5
    for _ in range(count):
        class_id = struct.unpack_from("<i", asset, at)[0]
        at += 4 + (32 if class_id < 0 else 16)
        if type_tree:   # 24 bytes a node, then their names
            nodes, names = struct.unpack_from("<ii", asset, at)
            at += 8 + 24 * nodes + names
    count = struct.unpack_from("<i", asset, at)[0]
    at += 4
    table = []
    for _ in range(count):
        at += -at % 4
        start, size = struct.unpack_from("<II", asset, at + 8)
        assert data_offset + start + size <= len(asset), "object table does not fit the file"
        table.append((at, start, size))
        at += 8 + 4 + 4 + 4 + 2 + 2 + 1
    return data_offset, table


def find_key(asset):
    """Position and length of the key: the one long string starting with "A"."""
    found = []
    for match in re.finditer(rb"A[A-Za-z0-9+/=]{299,}", asset):
        length = struct.unpack_from("<i", asset, match.start() - 4)[0]
        if 300 <= length <= len(match.group()):
            found.append((match.start(), length))
    assert len(found) == 1, f"expected one key, found {len(found)}"
    return found[0]


def replace_key(asset, key):
    data_offset, table = objects(asset)
    at, old_length = find_key(asset)
    entry, start, size = next(o for o in table if data_offset + o[1] <= at < data_offset + o[1] + o[2])
    old_end = at + old_length + -old_length % 4
    new = key + bytes(-len(key) % 4)
    delta = len(new) - (old_end - at)
    shift = delta + -delta % 8   # keeps every later object on its 8 byte boundary
    end = data_offset + start + size
    out = bytearray(asset[:at - 4] + struct.pack("<i", len(key)) + new + asset[old_end:end]
                    + bytes(shift - delta) + asset[end:])
    struct.pack_into("<I", out, entry + 12, size + delta)
    for other, other_start, _ in table:
        if other_start > start:
            struct.pack_into("<I", out, other + 8, other_start + shift)
    struct.pack_into(">I", out, 4, len(out))
    return bytes(out)


def build(key):
    with zipfile.ZipFile(OBB) as game:
        header, nodes = read_bundle(game.read(ENTRY))
    changed = [(name, status, replace_key(content, key) if name == b"BuildPlayer-AR" else content)
               for name, status, content in nodes]
    bundle = write_bundle(header, changed)

    # Read the result back: the new key is there and every other object is byte for byte the same.
    assert read_bundle(bundle) == (header, changed), "the rebuilt bundle does not read back"
    before, after = (dict((n, c) for n, _, c in part)[b"BuildPlayer-AR"] for part in (nodes, changed))
    at, length = find_key(after)
    assert after[at:at + length] == key
    (old_base, old), (new_base, new) = objects(before), objects(after)
    different = sum(before[old_base + a:old_base + a + n] != after[new_base + b:new_base + b + m]
                    for (_, a, n), (_, b, m) in zip(old, new))
    assert len(old) == len(new) and different <= 1, "other objects changed"
    return bundle


def push(path):
    subprocess.run([ADB, "-s", "emulator-5554", "shell", "am", "force-stop", PACKAGE], check=True)
    subprocess.run([ADB, "-s", "emulator-5554", "push", str(path), TARGET], check=True)


def main():
    option = sys.argv[1] if len(sys.argv) > 1 else ""
    if option not in ("", "--check", "--restore"):
        raise SystemExit(__doc__)
    if option != "--restore" and not KEY_FILE.exists():
        raise SystemExit(f"Save your Vuforia licence key as {KEY_FILE} first.")
    OUT.write_bytes(scene(option != "--restore"))
    if option == "--check":
            OUT.unlink()
            print("The key fits: the scene was rebuilt and reads back correctly. Nothing was sent.")
            return
    push(OUT)
    OUT.unlink()
    print("Sent. Start the game again.")


if __name__ == "__main__":
    main()
