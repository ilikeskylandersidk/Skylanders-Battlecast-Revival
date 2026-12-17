"""Make a patched, re-signed copy of the Battlecast APK. The original is only read.

Usage: py -I patch_apk.py <original.apk> [--server http://127.0.0.1:8080] [--scan]

Changes, all inside Assembly-CSharp.dll:
  * the dead server address is replaced with --server
  * Google Play sign-in is replaced with a fixed local player
  * the SCAN button on the main menu does nothing, unless --scan is given; that build is written
    to Battlecast-scan.apk and needs your own Vuforia key (see set_vuforia_key.py)
  * real-money purchases are blocked
"""
import argparse
import base64
import hashlib
import shutil
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
DLL = "assets/bin/Data/Managed/Assembly-CSharp.dll"
OLD_URL = "https://orca-gate.prod.beachheadstudio.com"
KEYSTORE = HERE / "signing.keystore"
KEY_PASS = "battlecast-local"   # only protects a throwaway key made on this PC

RET, LDNULL, FALSE, TRUE, LDSTR = b"\x2a", b"\x14", b"\x16", b"\x17", b"\x72"


class Assembly:
    """Just enough of the .NET file format to overwrite method bodies in place."""

    def __init__(self, data):
        self.data = bytearray(data)
        u16, u32 = self.u16, self.u32
        pe = u32(0x3C)
        optional = pe + 24
        first_section = optional + u16(pe + 20)
        self.sections = [
            (u32(s + 12), u32(s + 8), u32(s + 20))
            for s in range(first_section, first_section + 40 * u16(pe + 6), 40)
        ]
        directory = optional + (96 if u16(optional) == 0x10B else 112) + 14 * 8
        root = self.offset(u32(self.offset(u32(directory)) + 8))
        cursor = root + 16 + u32(root + 12)
        streams = {}
        count = u16(cursor + 2)
        cursor += 4
        for _ in range(count):
            start, size = u32(cursor), u32(cursor + 4)
            end = self.data.index(0, cursor + 8)
            name = self.data[cursor + 8:end].decode()
            streams[name] = (root + start, size)
            cursor += 8 + (end - cursor - 8 + 4) // 4 * 4
        self.strings = streams["#Strings"][0]
        self.user_strings = streams["#US"]
        self._read_tables(streams["#~"][0])

    def u16(self, at):
        return struct.unpack_from("<H", self.data, at)[0]

    def u32(self, at):
        return struct.unpack_from("<I", self.data, at)[0]

    def offset(self, rva):
        for virtual, size, raw in self.sections:
            if virtual <= rva < virtual + size:
                return rva - virtual + raw
        raise ValueError(f"RVA {rva:#x} is outside every section")

    def name(self, index):
        start = self.strings + index
        return self.data[start:self.data.index(0, start)].decode()

    def _read_tables(self, base):
        heaps = self.data[base + 6]
        valid = struct.unpack_from("<Q", self.data, base + 8)[0]
        cursor = base + 24
        rows = [0] * 64
        for table in range(64):
            if valid >> table & 1:
                rows[table] = self.u32(cursor)
                cursor += 4

        s = 4 if heaps & 1 else 2   # #Strings index
        g = 4 if heaps & 2 else 2   # #GUID index
        b = 4 if heaps & 4 else 2   # #Blob index

        def index(*tables, tag_bits=0):
            return 4 if max(rows[t] for t in tables) >= 1 << (16 - tag_bits) else 2

        scope = index(0, 0x1A, 0x23, 1, tag_bits=2)
        type_ref = index(2, 1, 0x1B, tag_bits=2)
        sizes = {
            0: 2 + s + 3 * g,
            1: scope + 2 * s,
            2: 4 + 2 * s + type_ref + index(4) + index(6),
            3: index(4),
            4: 2 + s + b,
            5: index(6),
            6: 8 + s + b + index(8),
        }
        starts = {}
        for table in range(7):
            starts[table] = cursor
            cursor += rows[table] * sizes[table]

        read = lambda at, width: self.u16(at) if width == 2 else self.u32(at)
        types = []
        for row in range(rows[2]):
            at = starts[2] + row * sizes[2]
            name = self.name(read(at + 4, s))
            namespace = self.name(read(at + 4 + s, s))
            first = read(at + sizes[2] - index(6), index(6))
            types.append((f"{namespace}.{name}" if namespace else name, first))

        self.methods = {}
        for i, (type_name, first) in enumerate(types):
            end = types[i + 1][1] if i + 1 < len(types) else rows[6] + 1
            for row in range(first - 1, end - 1):
                at = starts[6] + row * sizes[6]
                key = f"{type_name}::{self.name(read(at + 8, s))}"
                self.methods.setdefault(key, []).append(self.u32(at))

    def replace_url(self, old, new):
        """Swap a string literal for a shorter one. Returns a token for the literal "local"."""
        def entry(text):
            raw = text.encode("utf-16-le") + b"\x00"
            assert len(raw) < 128
            return bytes([len(raw)]) + raw

        start, size = self.user_strings
        before, after, spare = entry(old), entry(new), entry("local")
        at = self.data.find(before, start, start + size)
        if at < 0:
            raise ValueError("server address not found - is this APK already patched?")
        if len(after) + len(spare) > len(before):
            raise ValueError(f"--server must be at most {len(old) - 7} characters")
        block = after + spare
        self.data[at:at + len(before)] = block + bytes(len(before) - len(block))
        return 0x70000000 | (at - start + len(after))

    def set_body(self, method, code):
        if method not in self.methods:
            raise ValueError(f"method not found: {method}")
        for rva in self.methods[method]:
            at = self.offset(rva)
            if self.data[at] & 3 == 2:          # tiny header
                room = self.data[at] >> 2
                header, body = bytes([len(code) << 2 | 2]), at + 1
            else:                               # fat header
                room = self.u32(at + 4)
                flags = self.u16(at) & ~0x8     # drop exception-handler sections
                struct.pack_into("<H", self.data, at, flags)
                struct.pack_into("<I", self.data, at + 4, len(code))
                header, body = None, at + 12
            if len(code) > room:
                raise ValueError(f"{method}: new code does not fit")
            if header:
                self.data[at:at + 1] = header
            self.data[body:body + room] = code + bytes(room - len(code))


def patch_dll(data, server, scan=False):
    dll = Assembly(data)
    local = struct.pack("<I", dll.replace_url(OLD_URL, server))
    android = "FPAuth.AndroidAuthManager::"

    for name in ("Init", "OnPause", "OnResume", "AwardAchievement", "ShowAchievements"):
        dll.set_body(android + name, RET)
    for name in ("PlayerId", "FirstPartyPlayerId", "PlayerName", "SessionToken"):
        dll.set_body(android + name, LDSTR + local + RET)
    for name in ("IsAnonymous", "NeedsUpgrade"):
        dll.set_body(android + name, FALSE + RET)
    dll.set_body(android + "GetAuthParams", LDNULL + RET)
    dll.set_body("FPAuth.AAuthManager::IsAuthenticated", TRUE + RET)
    # The camera library's built-in licence key is cancelled and the scan screen then never
    # stops loading, so without your own key the SCAN button does nothing.
    if not scan:
        dll.set_body("MainMenu::OnPortalButtonPressed", RET)
    # No real money: these are the game's only two calls that start a Google Play payment.
    dll.set_body("RealMoneyPurchaseBehavior::MakePurchase", RET)
    dll.set_body("UpsightOfferPurchaseListener::OnGameStateLoaded", RET)
    return bytes(dll.data)


def java_tool(name):
    found = shutil.which(name)
    if not found:
        matches = sorted(Path(r"C:\Program Files\Java").glob(f"jdk*/bin/{name}.exe"))
        found = str(matches[-1]) if matches else None
    return found


def openssl_tool():
    """Git for Windows ships openssl, which can sign when there is no Java."""
    git = Path(r"C:\Program Files\Git")
    for found in (shutil.which("openssl"), git / "usr/bin/openssl.exe", git / "mingw64/bin/openssl.exe"):
        if found and Path(found).exists():
            return str(found)
    raise SystemExit("A Java JDK, or openssl with your existing signing.keystore, is needed")


def digest(data):
    return base64.b64encode(hashlib.sha256(data).digest()).decode()


def attribute(key, value):
    """One "key: value" line of a signature file, wrapped at 70 bytes."""
    raw = f"{key}: {value}".encode()
    lines, raw = [raw[:70]], raw[70:]
    while raw:
        lines.append(b" " + raw[:69])
        raw = raw[69:]
    return b"\r\n".join(lines) + b"\r\n"


def sign_with_openssl(apk):
    """The same APK (JAR) v1 signature jarsigner makes, with the same key."""
    openssl = openssl_tool()
    with zipfile.ZipFile(apk) as z:
        sections = [(i.filename, attribute("Name", i.filename)
                     + attribute("SHA-256-Digest", digest(z.read(i))) + b"\r\n")
                    for i in z.infolist() if not i.is_dir()]
    manifest = b"Manifest-Version: 1.0\r\n\r\n" + b"".join(s for _, s in sections)
    summary = b"".join(
        [b"Signature-Version: 1.0\r\n",
         attribute("SHA-256-Digest-Manifest", digest(manifest)), b"\r\n"]
        + [attribute("Name", name) + attribute("SHA-256-Digest", digest(section)) + b"\r\n"
           for name, section in sections])
    with tempfile.TemporaryDirectory() as temp:
        pem, signed = Path(temp) / "key.pem", Path(temp) / "REVIVAL.SF"
        subprocess.run([openssl, "pkcs12", "-in", str(KEYSTORE), "-passin", f"pass:{KEY_PASS}",
                        "-nodes", "-out", str(pem)], check=True, capture_output=True)
        signed.write_bytes(summary)
        block = subprocess.run(
            [openssl, "smime", "-sign", "-binary", "-noattr", "-md", "sha256", "-outform", "DER",
             "-in", str(signed), "-signer", str(pem), "-inkey", str(pem)],
            check=True, capture_output=True).stdout
    with zipfile.ZipFile(apk, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr("META-INF/MANIFEST.MF", manifest)
        z.writestr("META-INF/REVIVAL.SF", summary)
        z.writestr("META-INF/REVIVAL.RSA", block)


def sign(apk):
    if KEYSTORE.exists() and not (java_tool("jarsigner")):
        sign_with_openssl(apk)
        return
    if not java_tool("jarsigner"):
        raise SystemExit("jarsigner not found - a Java JDK is needed to make the signing key")
    if not KEYSTORE.exists():
        subprocess.run([
            java_tool("keytool"), "-genkeypair", "-keystore", str(KEYSTORE),
            "-storepass", KEY_PASS, "-keypass", KEY_PASS, "-alias", "revival",
            "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
            "-dname", "CN=local revival",
        ], check=True)
    subprocess.run([
        java_tool("jarsigner"), "-keystore", str(KEYSTORE), "-storepass", KEY_PASS,
        "-digestalg", "SHA-256", "-sigalg", "SHA256withRSA", str(apk), "revival",
    ], check=True, stdout=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("apk", type=Path)
    parser.add_argument("--server", default="http://127.0.0.1:8080")
    parser.add_argument("--scan", action="store_true", help="leave the SCAN button working")
    options = parser.parse_args()

    out = HERE / ("Battlecast-scan.apk" if options.scan else "Battlecast-patched.apk")
    with zipfile.ZipFile(options.apk) as source, zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            name = info.filename
            old_signature = name.startswith("META-INF/") and name.upper().endswith(
                (".SF", ".RSA", ".DSA", ".EC", "MANIFEST.MF"))
            if old_signature:
                continue
            data = source.read(info)
            if name == DLL:
                data = patch_dll(data, options.server.rstrip("/"), options.scan)
            target.writestr(info, data, compress_type=info.compress_type)
    sign(out)
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
