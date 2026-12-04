"""Count decisions that occur before the last public scoring move on a real turn."""

import argparse
import gzip
import json
import runpy
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
AUDIT = runpy.run_path(str(HERE.parent / "v8-mid-late-priorities/championship/audit.py"))


def turn_groups(events):
    normal = events[AUDIT["SETUP_BOUNDARY"](events) :]
    start = 0
    for i, event in enumerate(normal):
        if event[0] == "end":
            yield normal[start : i + 1]
            start = i + 1
    if start < len(normal):
        yield normal[start:]


def before_score(events, actor):
    scores = [
        i
        for i, e in enumerate(events)
        if (
            e[0] in ("longest_road", "largest_army")
            or e[0] == "build"
            and e[2] in ("settlement", "city")
        )
        and e[1] == actor
    ]
    if not scores:
        return {}
    prefix = events[: scores[-1]]
    bank = any(e[0] == "trade" and e[1] == actor and e[2] == "bank" for e in prefix)
    domestic = any(e[0] == "trade" and isinstance(e[2], int) and actor in e[1:3] for e in prefix)
    card = any(e[0] == "play_dev" and e[1] == actor for e in prefix)
    return {
        "has_public_score": True,
        "bank_before_score": bank,
        "domestic_before_score": domestic,
        "dev_before_score": card,
        "trade_or_dev_before_score": bank or domestic or card,
        "two_or_more_scoring_events": len(scores) >= 2,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["run", "check"])
    args = p.parse_args()
    catalog, *games = [
        json.loads(r) for r in gzip.decompress(AUDIT["SOURCE"].read_bytes()).splitlines()
    ]
    assert len(games) == len(catalog["games"]) == 105
    groups = {}
    for game in games:
        _, starts, _ = AUDIT["trace"](game)
        for i, (events, (vp, _, won)) in enumerate(
            zip(turn_groups(game["events"]), starts, strict=True)
        ):
            actor = i % 4 + 1
            assert not won or actor == game["winner"]
            counted = before_score(events, actor)
            for band in ("all", *(("five_plus",) if vp >= 5 else ())):
                group = groups.setdefault(band + ("_winning" if won else "_continuing"), Counter())
                group["turns"] += 1
                group.update(counted)
    assert groups["all_winning"]["turns"] == 105
    assert groups["all_continuing"]["turns"] == 6872
    result = {k: dict(v) for k, v in groups.items()}
    path = HERE / "tournament-turns.json"
    if args.mode == "run":
        path.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert json.loads(path.read_bytes()) == result
    print(result)


if __name__ == "__main__":
    main()
