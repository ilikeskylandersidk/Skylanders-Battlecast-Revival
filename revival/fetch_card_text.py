"""Collect each card's "Card Text" line from skylanderscharacterlist.com into card_text.json.

Usage: py -I fetch_card_text.py   (safe to re-run; pages already read are skipped)
"""
import html
import json
import re
import time
import urllib.request
from pathlib import Path

INDEX = "https://skylanderscharacterlist.com/battlecast-cards/"
OUT = Path(__file__).with_name("card_text.json")


def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (card text reader)"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        return reply.read().decode("utf-8", "replace")


def plain(fragment):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def main():
    cards = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    index = get(INDEX)
    links = dict.fromkeys(re.findall(
        r'href="(https://skylanderscharacterlist\.com/[a-z0-9\-]+-(?:spell|gear|relic|skylander)[a-z0-9\-]*/)"', index))
    for name in ("feel-my-pain", "eons-might"):   # listed without a card type in the address
        links[f"https://skylanderscharacterlist.com/{name}/"] = None
    print(len(links), "card pages")
    for number, url in enumerate(links, 1):
        if url in cards:
            continue
        try:
            page = get(url)
        except OSError as error:
            print("skipped", url, error)
            continue
        title = re.search(r"<title>(.*?)</title>", page, re.S)
        body = page[page.find("<body"):]   # the page header repeats the text, cut short
        text = re.search(r"Card Text:(.*?)(?:</p>|<br|</div>|Explanation)", body, re.S)
        cards[url] = {
            "title": plain(title.group(1)).split(" - Skylanders")[0] if title else "",
            "text": plain(text.group(1)) if text else "",
        }
        if number % 25 == 0:
            OUT.write_text(json.dumps(cards, indent=1), encoding="utf-8")
            print(number, "read")
        time.sleep(0.4)
    OUT.write_text(json.dumps(cards, indent=1), encoding="utf-8")
    print("with text:", sum(1 for c in cards.values() if c["text"]), "of", len(cards))


if __name__ == "__main__":
    main()
