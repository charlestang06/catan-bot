"""Capture the public replay timeline with adjacent frame boundaries and private-data masking."""

import argparse
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import re
import sys
import tempfile


HERE = Path(__file__).resolve().parent
HISTORY = HERE.parent / "tournament-replays-2026-12-02/report/elite-collector"
FRAME_READER = HERE / "capture.js"
ORIGINS = ("https://old.twosheep.io", "https://twosheep.io")
SEASON_35 = "-NrqMyIjUkStdkp6r89N"


class CaptureError(ValueError):
    pass


def check(value, description):
    if not value:
        raise CaptureError(description)


def readers():
    base = (HISTORY / "readers.js").read_text()
    detail = FRAME_READER.read_text()
    return base, "(offset) => { const read = (" + base + "); return (" + detail + ")({read,offset}); }"


def labels(manifest, include_final=True):
    seen = set()
    jobs = []
    panels = [("highlight", manifest.get("games", []))]
    if include_final and manifest.get("separate_final"):
        panels.append(("supplemental_final", [manifest["separate_final"]]))
    for group, entries in panels:
        for entry in entries:
            game = entry["id"]
            check(re.fullmatch(r"[-_A-Za-z0-9]+", game) and game not in seen, "bad or duplicate ID")
            check(entry["url"] == "https://twosheep.io/replay/" + game, "published URL differs from ID")
            seen.add(game)
            jobs.append((group, game))
    return jobs


def append_frame(raw, prior_events, expected_at):
    check(raw["at"] == expected_at, "replay step skipped a frame")
    events = raw.pop("log")
    check(events[:len(prior_events)] == prior_events, "event prefix changed after single timeline step")
    if expected_at == 0:
        check(not events, "public log contains game events at frame zero")
    if expected_at == 1:
        check(len(raw["buildings"]) <= 1 and len(raw["roads"]) <= 1,
              "board did not begin at first placement")
        check(not any(e[0] == "roll" for e in events), "log includes future rolls on first placement")
    raw["addedEvents"] = events[len(prior_events):]
    return raw, events


def public_timeline(page, timeout):
    # Never read the app's stores, transport, storage, embedded state or private endpoints.
    selector = "input[type=range]"
    state = page.wait_for_function("""() => {
        const err = Array.from(document.querySelectorAll('p')).some(
          e=>e.getClientRects().length && /Anonymous accounts cannot download replays|Please sign in/i.test(e.innerText));
        return err ? "signin" : document.querySelector('svg.hexGrid') &&
            document.querySelector('input[type=range]') ? "ready" : null;
    }""", timeout=int(timeout*1000)).json_value()
    check(state == "ready", "viewer requires sign-in for this replay")
    return page.locator(selector)


def acquire(browser, group, game, args, base_reader, frame_reader):
    page = browser.new_page(locale="en-US", viewport={"width": 1440, "height": 1000})
    page.set_default_timeout(int(args.timeout * 1000))
    url = f"{args.origin}/replay/{game}"
    try:
        page.goto(url, wait_until="domcontentloaded")
        check(page.url.split("?")[0].rstrip("/") == url, "unexpected replay redirect")
        slider = public_timeline(page, args.timeout)
        if int(slider.input_value()) != 0:
            hide = page.get_by_role("button", name=re.compile("Hide Stats", re.I))
            if hide.is_visible():
                hide.click()
            page.get_by_role("button", name="Game start", exact=True).click()
        page.wait_for_function("() => document.querySelector('input[type=range]').value === '0'")
        maximum = int(slider.get_attribute("max"))
        check(maximum > 16, "timeline has no four-player opening")
        until = maximum if args.all_frames else min(maximum, args.frames)
        board = page.evaluate(base_reader, "board")
        check(board.get("tiles"), "rendered board contains no land")
        frames, events = [], []
        raw_rows = 0
        forward = page.get_by_role("button", name="Next action", exact=True)
        for at in range(until + 1):
            if at:
                forward.click()
                page.wait_for_function(
                    "n => Number(document.querySelector('input[type=range]').value) === n", arg=at)
            raw = page.evaluate(frame_reader, raw_rows)
            frame, events = append_frame(raw, events, at)
            raw_rows = frame["rawEventRows"]
            frames.append(frame)
        if until != maximum:
            page.get_by_role("button", name="Game end", exact=True).click()
        page.locator("h1").filter(has_text=re.compile(r" Victory!$")).first.wait_for()
        page.wait_for_function(
            "() => {const s=document.querySelector('input[type=range]'); return s.value === s.max}")
        terminal = page.evaluate(base_reader, "log")
        extras = page.evaluate(base_reader, "extras")
        check(terminal["events"][:len(events)] == events, "captured prefix disagrees with terminal history")
        check(len(extras["pieceColors"]) == 4, "not a four-seat replay")
        check(len(terminal["scoresBySeat"]) == 4 and terminal["winner"] in (1,2,3,4),
              "terminal winner/score table missing")
        check(maximum == terminal["sliderMax"] == extras["sliderAtEnd"], "final slider mismatch")
        check(len(frames[8]["buildings"]) == 4 and len(frames[16]["buildings"]) == 8,
              "unexpected setup frame counts")
        def setup(at):
            return {key:frames[at][key] for key in ("at","buildings","roads")}
        return {"schemaVersion":1, "id":game, "panel":group, "source":url, "board":board,
                "capturedAt": datetime.now(timezone.utc).isoformat(), "firstFour":setup(8),
                "allEight":setup(16), "frames":frames, "capturedThrough":until, **terminal, **extras}
    finally:
        page.close()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".pending-")
    os.close(fd)
    try:
        with gzip.open(temp, "wt", encoding="utf-8") as stream:
            json.dump(value, stream, separators=(",", ":"), allow_nan=False)
            stream.write("\n")
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def usable(path, game, group, args):
    if not path.is_file():
        return False
    try:
        with gzip.open(path, "rt") as f:
            d = json.load(f)
        until = d["sliderMax"] if args.all_frames else min(args.frames,d["sliderMax"])
        return (d.get("schemaVersion") == 1 and d["id"] == game and d["panel"] == group
                and d["source"] == f"{args.origin}/replay/{game}" and d["capturedThrough"] >= until
                and [f["at"] for f in d["frames"]] == list(range(d["capturedThrough"]+1))
                and [e for f in d["frames"] for e in f["addedEvents"]] ==
                    d["events"][:sum(len(f["addedEvents"]) for f in d["frames"])])
    except (OSError, EOFError, ValueError, TypeError, KeyError):
        return False


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    source=ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--development",action="store_true",help="only the frozen S35 development replay")
    source.add_argument("--manifest",type=Path)
    ap.add_argument("--only",help="exact ID from the manifest")
    ap.add_argument("--out",required=True,type=Path)
    ap.add_argument("--origin",choices=ORIGINS,default=ORIGINS[0])
    ap.add_argument("--frames",type=int,default=100,help="last prefix frame, inclusive")
    ap.add_argument("--all-frames",action="store_true")
    ap.add_argument("--timeout",type=float,default=40)
    ap.add_argument("--chromium-executable")
    args=ap.parse_args()
    if args.frames < 16 or args.timeout <= 0:
        ap.error("need at least 16 setup frames and a positive timeout")
    jobs = [("development", SEASON_35)] if args.development else labels(json.loads(args.manifest.read_text()))
    if args.only:
        jobs=[item for item in jobs if item[1] == args.only]
        check(jobs, "requested ID not in manifest")
    pending=[]
    for group, game in jobs:
        path=args.out/group/(game+".json.gz")
        if not usable(path,game,group,args):
            pending.append((group,game,path))
    if not pending:
        return 0
    from playwright.sync_api import sync_playwright
    base, frame=readers()
    failures=0
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=args.chromium_executable)
        try:
            for group, game, path in pending:
                try:
                    result=acquire(browser,group,game,args,base,frame)
                    save(path,result)
                    check(usable(path,game,group,args), "persisted prefix failed validation")
                    print(game,len(result["frames"]),"frames",flush=True)
                except Exception as exc:
                    failures+=1
                    # Keep all browser error payloads, handles and raw markup out of output.
                    print(game, str(exc) if isinstance(exc,CaptureError) else type(exc).__name__,flush=True)
                    if isinstance(exc,CaptureError) and "sign-in" in str(exc):
                        break
        finally:
            browser.close()
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
