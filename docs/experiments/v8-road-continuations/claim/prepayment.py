"""Retrospective reach of port-funded three/four-road claims on STAC league turns."""

import argparse
import gzip
import hashlib
import json
from dataclasses import replace
from pathlib import Path

from claim import find_claim

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import Action
from colonist_rl.planner.public_turn_planner import PlannedStep, _context_supported
from colonist_rl.planner.race_to_ten import _as_intention, _PublicRace

HERE = Path(__file__).resolve().parent


def financed(view):
    race = _PublicRace(view)
    state = race.initial
    shape = race._geometry(state.buildings, state.roads)
    roots = tuple(Action("BUILD_ROAD", target=e) for e in shape.edges)
    for count in (4, 3):
        if state.roads_left < count:
            continue
        pay = race._fund(state, (count, count, 0, 0, 0))
        if pay is None:
            continue
        funded = race._play(state, race.holder, pay)
        if funded is None:
            continue
        # Geometry only search on the projected post-exchange hand. No actor
        # consumes this hypothetical menu; the first real action is checked below.
        status, path, nodes = find_claim(replace(view, hand=funded[0].hand, legal_actions=roots))
        if status != "proved":
            return None
        n = len(path)
        exact = race._fund(state, (n, n, 0, 0, 0))
        assert exact is not None
        actions = (*exact, *(PlannedStep("BUILD_ROAD", edge) for edge in path))
        if _as_intention(actions[0]) not in view.legal_actions:
            return None
        full = race._play(state, race.holder, actions)
        if full is None or full[1] != view.player_id:
            return None
        assert full[0].hand[0] >= 0 and race.points(*full) == view.own_victory_points + 2
        return {
            "edges": path,
            "exchanges": [[s.give, s.receive] for s in exact],
            "direct_affordable": min(view.hand[:2]) >= n,
            "nodes": nodes,
        }
    return None


def league(split):
    path = HERE.parents[3] / "datasets/stac-decisions-v1" / split
    digest = json.loads((path / "manifest.json").read_bytes())["file_sha256"]
    assert all(hashlib.sha256((path / f).read_bytes()).hexdigest() == h for f, h in digest.items())
    decisions = []
    with (
        gzip.open(path / "decisions.jsonl.gz", "rt") as d,
        gzip.open(path / "labels.jsonl.gz", "rt") as l,
    ):
        for row, label in zip(map(json.loads, d), map(json.loads, l), strict=True):
            assert row["id"] == label["id"]
            if label.get("phase") != "normal" or row["kind"] != "ordinary":
                continue
            raw = row["observation"]["observation"]
            if sum(raw["hand"]) < 6:
                continue
            view = view_from_dict(row["observation"])
            me = view.players[view.player_id]
            if (
                not _context_supported(view)
                or view.own_victory_points < 6
                or me.roads_left < 3
                or me.has_longest_road
            ):
                continue
            line = financed(view)
            if line:
                decisions.append(
                    {
                        "game": row["game_id"],
                        "index": row["event_index"],
                        "seat": me.player_id,
                        "turn": view.context.turn_number,
                        "hand": view.hand,
                        "human_kind": label["human_action_kind"],
                        "strict": row["strict_public_prefix"],
                        **line,
                    }
                )
    turns = {(r["game"], r["turn"]) for r in decisions}
    raw_turns = {(r["game"], r["turn"]) for r in decisions if r["direct_affordable"]}
    return {
        "menus": len(decisions),
        "turns": len(turns),
        "games": len({r["game"] for r in decisions}),
        "direct_menus": sum(r["direct_affordable"] for r in decisions),
        "direct_turns": len(raw_turns),
        "additional_turns": len(turns - raw_turns),
        "decisions": decisions,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("run", "check"))
    args = cli.parse_args()
    out = {k: league(k) for k in ("development", "holdout")}
    path = HERE / "prepayment.json"
    encoded = json.dumps(out, indent=2) + "\n"
    if args.mode == "run":
        path.write_text(encoded)
    else:
        assert encoded == path.read_text()
    print({k: {m: v for m, v in x.items() if m != "decisions"} for k, x in out.items()})


if __name__ == "__main__":
    main()
