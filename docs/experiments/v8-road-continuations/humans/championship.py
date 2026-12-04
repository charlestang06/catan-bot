"""Longest Road announcements in complete four-player championship games."""

import gzip
import hashlib
import json
import runpy
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[1] / "tournament-replays-2026-12-02"
SOURCE = ARCHIVE / "data/champs-s35-d1.jsonl.gz"
BOUNDARY = runpy.run_path(str(ARCHIVE / "report/elite-analysis/events.py"))["_setup_boundary"]


def turn_groups(events):
    turns = []
    start = BOUNDARY(events)
    assert start is not None
    for i in range(start, len(events)):
        if events[i][0] == "end":
            turns.append((start, i + 1))
            start = i + 1
    if start < len(events):
        turns.append((start, len(events)))
    return turns


def facts(game):
    events, winner = game["events"], game["winner"]
    turns = turn_groups(events)
    announcements = []
    for t, (lo, hi) in enumerate(turns, 1):
        actor = (t - 1) % 4 + 1
        for i in range(lo, hi):
            e = events[i]
            if e[0] in {"build", "roll", "end", "buy_dev", "play_dev"}:
                assert e[1] == actor
            if e[0] == "longest_road":
                assert e[1] == actor and events[i - 1] in (
                    ["build", actor, "road"],
                    ["build", actor, "settlement"],
                )
                announcements.append((t, i, actor, events[i - 1][2]))
    assert winner == (len(turns) - 1) % 4 + 1
    transfers = []
    for k in range(1, len(announcements)):
        _, _, old, _ = announcements[k - 1]
        t, i, new, piece = announcements[k]
        assert old != new
        next_turn = t + (old - new) % 4
        next_actions = None
        if next_turn <= len(turns):
            lo, hi = turns[next_turn - 1]
            next_actions = [
                (["buy_dev"] if e[0] == "buy_dev" else e[:1] + e[2:3])
                for e in events[lo:hi]
                if e[0] in {"build", "play_dev", "buy_dev"}
            ]
        reacquisition = next((a for a in announcements[k + 1 :] if a[2] == old), None)
        transfers.append(
            {
                "turn": t,
                "event": i,
                "prior_announced": old,
                "awarded": new,
                "preceding_build": piece,
                "former_next_own_turn": next_turn if next_actions is not None else None,
                "former_next_actions": next_actions,
                "former_next_reacquisition_turn": reacquisition[0] if reacquisition else None,
            }
        )
    return {
        "game": game["id"],
        "winner": winner,
        "turns": len(turns),
        "awards": announcements,
        "transfers": transfers,
    }


def report():
    with gzip.open(SOURCE, "rt") as fp:
        meta, *games = map(json.loads, fp)
    digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    assert (
        f"{digest}  data/{SOURCE.name}" in (ARCHIVE / "CHECKSUMS.sha256").read_text().splitlines()
    )
    assert [g["id"] for g in games] == [g["id"] for g in meta["games"]]
    assert len({g["id"] for g in games}) == len(games) == 105
    all_games = [facts(g) for g in games]
    counts = Counter(games=len(games))
    for g in all_games:
        counts["games_with_announced_claim"] += bool(g["awards"])
        counts["games_with_transfer"] += bool(g["transfers"])
        counts["announced_claims"] += len(g["awards"])
        if g["awards"]:
            counts["first_announced_claimant_won"] += g["awards"][0][2] == g["winner"]
            counts["last_announced_claimant_won"] += g["awards"][-1][2] == g["winner"]
        for row in g["transfers"]:
            counts["transfers"] += 1
            counts["transfers_after_" + row["preceding_build"]] += 1
            counts["new_claimant_won"] += row["awarded"] == g["winner"]
            counts["former_claimant_won"] += row["prior_announced"] == g["winner"]
            counts["third_seat_won"] += g["winner"] not in (row["awarded"], row["prior_announced"])
            counts["eventually_reclaimed"] += row["former_next_reacquisition_turn"] is not None
            actions = row["former_next_actions"]
            if actions is None:
                continue
            counts["former_had_another_turn"] += 1
            counts["former_next_built_road"] += ["build", "road"] in actions
            counts["former_next_built_city"] += ["build", "city"] in actions
            counts["former_next_built_settlement"] += ["build", "settlement"] in actions
            counts["former_next_reclaimed"] += (
                row["former_next_reacquisition_turn"] == row["former_next_own_turn"]
            )
    return {"source_sha256": digest, "counts": dict(counts), "boards": all_games}
