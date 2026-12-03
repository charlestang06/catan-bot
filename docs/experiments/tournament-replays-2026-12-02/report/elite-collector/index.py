"""Create a four-player tournament manifest from the public, paginated TwoSheep catalog."""

import argparse
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from collect import Invalid, atomic_write, replay_id, require, valid_id, valid_scores


LINK = 'a[aria-label="View"]'
READ_CARDS = r"""
(links, tag) => links.map(link => {
    const card = link.closest('.MuiPaper-root');
    const text = card?.innerText || '';
    const scores = [...(card?.querySelectorAll('h4') || [])]
        .map(heading => heading.innerText.trim())
        .filter(value => /^\d+$/.test(value)).map(Number);
    return {
        url: link.href, tagPresent: text.includes(tag),
        finished: text.includes('Victory!'), scores
    };
})
"""


def tournament_tag(url):
    parts = urlsplit(url)
    tags = parse_qs(parts.query).get("to", [])
    require(parts.scheme == "https" and parts.netloc == "twosheep.io"
            and parts.path.rstrip("/") == "/games" and len(tags) == 1 and tags[0].strip(),
            "supply the organizer-linked https://twosheep.io/games?to=... URL")
    return tags[0]


def add_page(manifest, page_games, seen):
    require(page_games, "empty catalog page")
    for game in page_games:
        require(isinstance(game, dict) and valid_id(game.get("id")) and valid_scores(game.get("scores")),
                "a catalog card lacks a replay ID or exactly four numeric scores")
        require(game["id"] not in seen, "repeated replay ID or page during catalog traversal")
        seen.add(game["id"])
    manifest["pages"].append(len(page_games))
    manifest["games"].extend(page_games)


def validate_manifest(manifest):
    require(isinstance(manifest, dict) and manifest.get("event") == tournament_tag(manifest["source"]),
            "tournament label disagrees with the source link")
    sizes = manifest.get("pages")
    require(isinstance(sizes, list) and sizes and all(type(n) is int and n > 0 for n in sizes),
            "invalid catalog page counts")
    games = manifest.get("games")
    require(isinstance(games, list) and len(games) == sum(sizes), "catalog row count mismatch")
    seen = set()
    for game in games:
        require(isinstance(game, dict) and set(game) == {"id", "scores"}
                and valid_id(game["id"]) and valid_scores(game["scores"]), "invalid catalog entry")
        require(game["id"] not in seen, "duplicate replay ID in manifest")
        seen.add(game["id"])


def collect_index(page, url):
    tag = tournament_tag(url)
    manifest = {"source": url, "event": tag, "pages": [], "games": []}
    seen = set()
    page.goto(url, wait_until="domcontentloaded")
    # The filtered catalog exposes the selected tournament as a visible button.
    tag_button = page.get_by_role("button", name=tag, exact=True).first
    tag_button.wait_for()
    links = page.locator(LINK)
    next_button = page.get_by_role("button", name=re.compile(r"\bnext page\b", re.I))
    while True:
        links.first.wait_for()
        cards = links.evaluate_all(READ_CARDS, tag)
        require(all(c["tagPresent"] and c["finished"] for c in cards),
                "page includes a card without the selected tag or a victory result")
        page_games = [{"id": replay_id(card["url"]), "scores": card["scores"]} for card in cards]
        add_page(manifest, page_games, seen)
        print(f"Page {len(manifest['pages'])}: {len(page_games)} games", flush=True)
        next_button.wait_for()
        if next_button.is_disabled():
            break
        old_head = cards[0]["url"]
        next_button.click()
        # React can replace the whole card or reuse a DOM node for a different link.
        page.wait_for_function(
            """old => !Array.from(document.querySelectorAll('a[aria-label="View"]'))
                .some(link => link.href === old)""", arg=old_head)
    validate_manifest(manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--verify", type=Path, metavar="MANIFEST")
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--headful", action="store_true")
    parser.add_argument("--chromium-executable")
    args = parser.parse_args()
    if args.verify:
        if args.url or args.out:
            parser.error("--verify needs only the manifest path")
        doc = json.loads(args.verify.read_text())
        validate_manifest(doc)
    else:
        if not args.url or not args.out or args.timeout <= 0:
            parser.error("provide the tournament URL, --out and a positive timeout")
        tournament_tag(args.url)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as driver:
            browser = driver.chromium.launch(headless=not args.headful, executable_path=args.chromium_executable)
            try:
                page = browser.new_page(locale="en-US")
                page.set_default_timeout(args.timeout * 1000)
                doc = collect_index(page, args.url)
            finally:
                browser.close()
        args.out.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(args.out, doc)
    print(f"{len(doc['games'])} distinct games on {len(doc['pages'])} pages")


if __name__ == "__main__":
    try:
        main()
    except Invalid as exc:
        raise SystemExit(str(exc)) from None
