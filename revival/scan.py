"""Scan real cards with the PC's webcam: read the printed name and match it to a game card.

The page is scan.html; server.py serves it at http://127.0.0.1:8080/scan.
"""
import base64
import difflib
import re
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).parent


def plain(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def catalogue(cards, strings):
    """{card id: printed name} for collectable cards, one id for each name."""
    found, seen = {}, set()
    for def_id, card in sorted(cards.items()):
        name = strings.get(card.get("CardName", ""), "")
        if re.search("reward|training", card.get("CardName", "")):
            continue    # not printed cards, and they share the real card's name
        if card.get("IsCollectable") and plain(name) and plain(name) != "attack" and plain(name) not in seen:
            seen.add(plain(name))
            found[def_id] = name
    return found


def match(lines, names, limit=3):
    """Card ids whose names best fit the text read from a picture, best first."""
    texts = [plain(line) for line in lines]
    texts += [a + b for a, b in zip(texts, texts[1:])]    # a name printed over two lines
    texts = [t for t in texts if len(t) >= 3]
    scores = {}
    for def_id, name in names.items():
        wanted = plain(name)
        best = max((difflib.SequenceMatcher(None, t, wanted).ratio() for t in texts), default=0)
        if best >= 0.7:
            scores[def_id] = (best, len(wanted))
    return sorted(scores, key=scores.get, reverse=True)[:limit]


def read_text(data_url):
    """The lines of text in a JPEG sent by the page as a data: URL."""
    picture = base64.b64decode(data_url.partition(",")[2])
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "card.jpg"
        path.write_bytes(picture)
        done = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "ocr.ps1"), str(path)],
            capture_output=True, text=True, errors="replace", timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode:
        raise RuntimeError(done.stderr.strip() or "The text reader failed.")
    return done.stdout.splitlines()
