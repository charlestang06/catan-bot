"""Collect public facts from the TwoSheep replay viewer, one replay at a time."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.parse import urlsplit

BASE = "https://twosheep.io/replay/"
ID_PATTERN = re.compile(r"[-A-Za-z0-9_]{1,128}")
RESOURCES = {"brick", "wood", "sheep", "wheat", "ore"}
DEV_PLAYS = {"knight", "monopoly", "year_of_plenty", "road_building", "unknown"}
SNAKE = [1, 2, 3, 4, 4, 3, 2, 1]
CORNER_OFFSETS = [(0, -2), (1, -1), (1, 1), (0, 2), (-1, 1), (-1, -1)]
SLIDER = "input[type=range]"
READERS = Path(__file__).with_name("readers.js").read_text()


class Invalid(ValueError):
    """Only fixed, identity-free messages are used in progress and failure reports."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def valid_id(value):
    return isinstance(value, str) and ID_PATTERN.fullmatch(value) is not None


def valid_scores(values):
    return (isinstance(values, list) and len(values) == 4
            and all(type(v) is int and v >= 0 for v in values))


def replay_id(value):
    if valid_id(value):
        return value
    if isinstance(value, str):
        parts = urlsplit(value)
        result = parts.path.removeprefix("/replay/").rstrip("/")
        if (valid_id(result) and parts.netloc == "twosheep.io" and parts.scheme == "https"
                and parts.path.rstrip("/") == "/replay/" + result):
            return result
    raise Invalid("manifest contains an invalid replay ID or URL")


def read_manifest(path):
    data = json.loads(path.read_text())
    entries = data.get("games") if isinstance(data, dict) else data
    require(isinstance(entries, list) and entries, "manifest has no games list")
    games = {}
    for entry in entries:
        value = entry.get("id", entry.get("source")) if isinstance(entry, dict) else entry
        game_id = replay_id(value)
        scores = entry.get("scores") if isinstance(entry, dict) else None
        require(scores is None or valid_scores(scores), "invalid manifest score vector")
        scores = sorted(scores, reverse=True) if scores is not None else None
        if game_id in games and games[game_id] is not None and scores is not None:
            require(games[game_id] == scores, "duplicate ID has conflicting score vectors")
        if game_id not in games or scores is not None:
            games[game_id] = scores
    return games


def integer(value):
    return type(value) is int


def point(values):
    return isinstance(values, (list, tuple)) and len(values) == 2 and all(map(integer, values))


def board_geometry(board):
    require(isinstance(board, dict) and set(board) == {"tiles", "ports"}, "invalid board fields")
    tiles, ports = board["tiles"], board["ports"]
    require(isinstance(tiles, list) and len(tiles) == 19 and isinstance(ports, list)
            and len(ports) == 9, "ineligible board size")
    centers, vertices, roads = set(), set(), {}
    kinds = Counter()
    for tile in tiles:
        require(isinstance(tile, list) and len(tile) == 4 and point(tile[:2]), "invalid tile")
        x, y, kind, pip = tile
        require(kind in RESOURCES | {"desert"} and integer(pip), "invalid tile resource or number")
        require((kind == "desert" and pip == 0) or (kind != "desert" and 2 <= pip <= 12 and pip != 7),
                "tile number disagrees with resource")
        kinds[kind] += 1
        centers.add((x, y))
        corners = [(x + dx, y + dy) for dx, dy in CORNER_OFFSETS]
        vertices.update(corners)
        for a, b in zip(corners, corners[1:] + corners[:1]):
            roads[(a[0] + b[0], a[1] + b[1])] = frozenset((a, b))
    require(len(centers) == 19 and len(vertices) == 54 and len(roads) == 72 and kinds["desert"] == 1,
            "ineligible base-board geometry")
    port_vertices = set()
    for port in ports:
        require(isinstance(port, list) and len(port) == 3 and port[0] in RESOURCES | {"generic"}
                and point(port[1]) and point(port[2]), "invalid port")
        a, b = tuple(port[1]), tuple(port[2])
        require(roads.get((a[0]+b[0], a[1]+b[1])) == {a, b}, "port endpoints are not an edge")
        port_vertices.update((a, b))
    require(len(port_vertices) == 18, "overlapping port vertices")
    return vertices, roads


def snapshot(snapshot_doc, frame, colors, vertices, roads):
    require(isinstance(snapshot_doc, dict) and set(snapshot_doc) == {"at", "buildings", "roads"}
            and snapshot_doc["at"] == frame, "wrong opening snapshot frame")
    snapshots = []
    for field, piece, locations in (("buildings", "settlement", vertices), ("roads", "road", roads)):
        items = snapshot_doc[field]
        require(isinstance(items, list) and len(items) == frame // 2,
                "ineligible opening snapshot piece count")
        patterns = {f"{piece}-def-{color}": color for color in colors}
        by_owner = {color: set() for color in colors}
        used = set()
        for item in items:
            require(isinstance(item, list) and len(item) == 3 and item[0] in patterns
                    and point(item[1:]), "invalid opening piece or owner")
            xy = tuple(item[1:])
            require(xy in locations and xy not in used, "unknown or occupied opening location")
            by_owner[patterns[item[0]]].add(xy)
            used.add(xy)
        require(all(len(x) == frame // 8 for x in by_owner.values()), "wrong opening pieces per seat")
        snapshots.append(by_owner)
    return snapshots


def valid_seat(value):
    return integer(value) and 1 <= value <= 4


def validate_events(doc):
    events = doc["events"]
    require(isinstance(events, list) and events and integer(doc["rawEventNodes"])
            and doc["rawEventNodes"] >= len(events), "missing public event rows")
    require(type(doc["lastEventIsDivider"]) is bool and integer(doc["explicitOfferRows"])
            and 0 <= doc["explicitOfferRows"] <= doc["rawEventNodes"], "invalid event accounting")
    setup, rolls = [], 0
    prior_turn_ended = True
    for event in events:
        require(isinstance(event, list) and len(event) > 0, "invalid event")
        kind = event[0]
        if kind == "bank_shortage":
            require(len(event) == 1, "invalid bank-shortage event")
            continue
        require(len(event) >= 2 and (valid_seat(event[1]) or (kind == "other" and event[1] == 0)),
                "missing event seat")
        actor = event[1]
        if kind == "build":
            require(len(event) == 3 and event[2] in {"settlement", "road", "city"}, "unknown build")
            if rolls == 0:
                setup.append((actor, event[2]))
        elif kind == "roll":
            require(len(event) == 4 and all(integer(d) and 1 <= d <= 6 for d in event[2:]),
                    "invalid dice pair")
            require(prior_turn_ended, "two rolls without an intervening end-turn event")
            prior_turn_ended = False
            rolls += 1
        elif kind == "trade":
            require(len(event) == 5 and (valid_seat(event[2]) or event[2] == "bank")
                    and event[2] != actor and all(isinstance(leg, list) and leg
                    and all(card in RESOURCES for card in leg) for leg in event[3:]),
                    "unknown trade amount, leg or recipient")
        elif kind == "production_or_grant":
            require(len(event) > 2 and all(card in RESOURCES for card in event[2:]),
                    "unknown received resource")
        elif kind == "rob":
            require(len(event) == 3 and valid_seat(event[2]) and event[2] != actor, "unknown theft target")
        elif kind == "play_dev":
            require(len(event) == 3 and event[2] in DEV_PLAYS, "unknown development play format")
        else:
            require(len(event) == 2 and kind in {"end", "buy_dev", "move_robber", "discard", "other",
                    "longest_road", "largest_army"}, "unknown event type or unexpected event details")
            if kind == "end":
                prior_turn_ended = True
    require(rolls > 0 and setup == [(p, piece) for p in SNAKE for piece in ("settlement", "road")],
            "pre-roll history is incomplete or the setup snake differs")


def validate(doc, game_id, expected):
    fields = {"id", "board", "firstFour", "allEight", "events", "explicitOfferRows", "scoresBySeat",
              "sliderMax", "winner", "lastEventIsDivider", "pieceColors", "rawEventNodes", "sliderAtEnd"}
    require(isinstance(doc, dict) and set(doc) == fields and doc["id"] == game_id, "wrong schema or ID")
    require(integer(doc["sliderMax"]) and doc["sliderMax"] > 16 and doc["sliderAtEnd"] == doc["sliderMax"],
            "public replay timeline did not reach its final frame")
    scores = doc["scoresBySeat"]
    require(isinstance(scores, list) and len(scores) == 4 and all(isinstance(pair, list)
            and len(pair) == 2 and valid_seat(pair[0]) for pair in scores), "invalid score table")
    by_seat = dict(scores)
    require(set(by_seat) == {1, 2, 3, 4} and valid_scores(list(by_seat.values())), "invalid seat scores")
    leaderboard = sorted(by_seat.values(), reverse=True)
    require(expected is None or sorted(expected, reverse=True) == leaderboard,
            "index scores disagree with replay results")
    require(valid_seat(doc["winner"]) and by_seat[doc["winner"]] == leaderboard[0]
            and leaderboard[0] >= 10, "winner differs from score table or winning score is missing")
    colors = doc["pieceColors"]
    require(isinstance(colors, list) and len(colors) == 4 and all(isinstance(c, str)
            and re.fullmatch("[a-z]+", c) for c in colors) and len(set(colors)) == 4,
            "four unique opening piece colors required")
    vertices, roads = board_geometry(doc["board"])
    first_sites, first_edges = snapshot(doc["firstFour"], 8, colors, vertices, roads)
    all_sites, all_edges = snapshot(doc["allEight"], 16, colors, vertices, roads)
    occupied = set.union(*all_sites.values())
    require(not any(edge.issubset(occupied) for edge in roads.values()), "adjacent opening settlements")
    for c in colors:
        require(first_sites[c] < all_sites[c] and first_edges[c] < all_edges[c],
                "first setup round differs across frames")
        first_road, = first_edges[c]
        second_road, = all_edges[c] - first_edges[c]
        require(first_sites[c].issubset(roads[first_road])
                and (all_sites[c] - first_sites[c]).issubset(roads[second_road]),
                "opening road is not attached to its settlement")
    validate_events(doc)


def read_frame(slider):
    return slider.evaluate("(input) => Number(input.value)")


def advance(page, slider, target):
    current = read_frame(slider)
    while current < target:
        if target - current == 1:
            page.get_by_role("button", name="Next action", exact=True).click()
        else:
            slider.press("ArrowRight")
        page.wait_for_function(
            "old => Number(document.querySelector('input[type=range]').value) !== old", arg=current)
        new = read_frame(slider)
        require(current < new <= target, "replay control skipped a required setup frame")
        current = new
    require(current == target, "cannot collect a snapshot after its frame")
    result = page.evaluate(READERS, "pieces")
    require(result["at"] == target and len(result["buildings"]) == len(result["roads"]) == target // 2,
            "ineligible opening snapshot piece count")
    return result


def capture(browser, game_id, expected, timeout):
    page = browser.new_page(locale="en-US", viewport={"width": 1440, "height": 1000})
    page.set_default_timeout(timeout * 1000)
    try:
        page.goto(BASE + game_id, wait_until="domcontentloaded")
        require(replay_id(page.url) == game_id, "initial replay URL differs from manifest")
        slider = page.locator(SLIDER)
        slider.wait_for(state="visible")
        if read_frame(slider) != 0:
            hide_stats = page.get_by_role("button", name=re.compile("Hide Stats", re.I))
            if hide_stats.is_visible():
                hide_stats.click()
            page.get_by_role("button", name="Game start", exact=True).click()
            page.wait_for_function("() => Number(document.querySelector('input[type=range]').value) === 0")
        page.locator("svg.hexGrid .hexagon-group.land").first.wait_for(state="attached")
        board = page.evaluate(READERS, "board")
        board_geometry(board)
        first = advance(page, slider, 8)
        second = advance(page, slider, 16)
        page.get_by_role("button", name="Game end", exact=True).click()
        page.locator("h1").filter(has_text=re.compile(r" Victory!$")).first.wait_for()
        page.wait_for_function(
            "() => { const s=document.querySelector('input[type=range]'); return s.value === s.max; }")
        log = page.evaluate(READERS, "log")
        extras = page.evaluate(READERS, "extras")
        require(replay_id(page.url) == game_id, "replay URL changed during collection")
        doc = {"id": game_id, "board": board, "firstFour": first, "allEight": second, **log, **extras}
        validate(doc, game_id, expected)
        return doc
    finally:
        page.close()
def atomic_write(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".pending-")
    try:
        with os.fdopen(fd, "w") as out:
            json.dump(data, out, separators=(",", ":"), allow_nan=False)
            out.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def existing(path, game_id, expected):
    if not path.is_file():
        return False
    try:
        validate(json.loads(path.read_text()), game_id, expected)
    except (ValueError, TypeError, KeyError, AttributeError):
        return False
    return True


def run(args):
    games = list(read_manifest(args.manifest).items())
    if args.limit is not None:
        games = games[:args.limit]
    folder = args.out / "games"
    missing = [(key, scores) for key, scores in games
               if not existing(folder / (key + ".json"), key, scores)]
    valid = len(games) - len(missing)
    print(f"{len(games)} unique requested, {valid} valid on disk, {len(missing)} pending", flush=True)
    if not missing or args.verify_only:
        if args.verify_only:
            for key, _ in missing:
                print(f"{key} missing or invalid")
        return int(bool(missing))
    from playwright.sync_api import sync_playwright

    folder.mkdir(parents=True, exist_ok=True)
    failures = 0
    with sync_playwright() as playwright:
        opts = {"headless": not args.headful}
        if args.chromium_executable:
            opts["executable_path"] = args.chromium_executable
        browser = playwright.chromium.launch(**opts)
        try:
            for idx, (key, expected) in enumerate(missing):
                if idx:
                    time.sleep(args.pause)
                for attempt in range(args.retries + 1):
                    try:
                        doc = capture(browser, key, expected, args.timeout)
                    except Exception as exc:
                        # Playwright error messages can include names, URLs and snapshots.
                        reason = str(exc) if isinstance(exc, Invalid) else type(exc).__name__
                        print(f"{key} attempt {attempt + 1}: {reason}", file=sys.stderr, flush=True)
                        if attempt == args.retries:
                            failures += 1
                        else:
                            time.sleep(max(1, args.pause) * (attempt + 1))
                    else:
                        atomic_write(folder / (key + ".json"), doc)
                        valid += 1
                        print(f"{key} saved {len(doc['events'])} events ({valid}/{len(games)})",
                              flush=True)
                        break
        finally:
            browser.close()
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--limit", type=int, help="first N distinct replay IDs in manifest order")
    parser.add_argument("--pause", type=float, default=2, help="seconds between games")
    parser.add_argument("--timeout", type=float, default=30, help="seconds per browser operation")
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--headful", action="store_true")
    parser.add_argument("--chromium-executable")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if (args.limit is not None and args.limit < 1) or args.retries < 0 or args.pause < 0 or args.timeout <= 0:
        parser.error("use a positive limit and timeout, and nonnegative pause and retries")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
