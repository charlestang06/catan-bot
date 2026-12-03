"""Measure coverage on historical public decision menus, retaining every human move."""

import gzip
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import Action
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.road_building_finish import find_road_building_finish

HERE = Path(__file__).resolve().parent
RELEASE = "8a9f10fbd635aa72d89a89231f3248aa4b426527"
ECONOMIC_ACTIONS = {
    "BUILD_ROAD",
    "BUILD_CITY",
    "BUILD_SETTLEMENT",
    "BUY_DEVELOPMENT_CARD",
    "MARITIME_TRADE",
    "PLAY_YEAR_OF_PLENTY",
    "PLAY_MONOPOLY",
}


def data_file(split, name):
    location = f"{RELEASE}:datasets/stac-decisions-v1/{split}/{name}"
    return subprocess.check_output(["git", "show", location], cwd=HERE)


def read(split):
    manifest = json.loads(data_file(split, "manifest.json"))
    contents = []
    for name in ("decisions.jsonl.gz", "labels.jsonl.gz"):
        raw = data_file(split, name)
        assert hashlib.sha256(raw).hexdigest() == manifest["file_sha256"][name]
        contents.append(list(map(json.loads, gzip.decompress(raw).splitlines())))
    return manifest, list(zip(*contents, strict=True))


def audit(split):
    manifest, rows = read(split)
    assert all(d["id"] == label["id"] for d, label in rows)
    assert len(rows) == manifest["rows"]
    policies = {}
    first = {}
    material = defaultdict(list)
    counts = Counter()
    examples = []
    changed = []
    for d, label in rows:
        if d["kind"] != "ordinary":
            continue
        view = view_from_dict(d["observation"])
        ctx = view.context
        player = d["game_id"], view.player_id
        if player not in policies:
            policies[player] = PlannerPolicy(road_building_finish=False), PlannerPolicy()
        v7, v8 = policies[player]
        turn = (*player, ctx.turn_number)
        if d["deployment_window"] is True:
            assert turn not in first
            first[turn] = v7.propose(view)
        old, new = v7.act(view), v8.act(view)
        assert old in view.legal_actions and new in view.legal_actions
        counts["ordinary"] += 1
        human = Action(**label["human_action"]) if label["human_action"] is not None else None
        if human is not None:
            counts["labeled"] += 1
            counts["v7_exact"] += old == human
            counts["v8_exact"] += new == human
        if old != new:
            changed.append(
                {
                    "id": d["id"],
                    "old": old.kind,
                    "new": new.kind,
                    "human": human.kind if human else None,
                }
            )
        if any(a.kind == "PLAY_ROAD_BUILDING" for a in view.legal_actions):
            counts["road_card_legal"] += 1
            counts["road_card_certified"] += bool(find_road_building_finish(view))
        if (
            human
            and human.kind in ECONOMIC_ACTIONS
            and ctx.kind == "PLAY_TURN"
            and ctx.turn_owner == view.player_id
            and ctx.has_rolled
            and not ctx.free_roads
        ):
            material[turn].append((d["source_before_state"], human.kind))
    for d, label in rows:
        if d["kind"] != "proposal":
            continue
        offer = label["human_offer"]
        view = view_from_dict(d["observation"])
        assert offer["proposer"] == view.player_id == view.context.turn_owner
        counts["directed_offers"] += 1
        if d["deployment_window"]:
            counts["at_first_window"] += 1
            continue
        counts["at_later_window"] += 1
        turn = (d["game_id"], view.player_id, view.context.turn_number)
        prior = [kind for state, kind in material[turn] if state < d["source_before_state"]]
        if prior:
            counts["late_with_verified_economic_action"] += 1
        if prior and turn in first and first[turn] is None:
            counts["late_with_prior_economic_action_after_v7_pass"] += 1
        examples.append(
            {
                "id": d["id"],
                "turn": turn[-1],
                "prior_paid_or_economic_actions": prior,
                "v7_first_window": "unknown"
                if turn not in first
                else "offer"
                if first[turn]
                else "pass",
                "give": offer["give"],
                "receive": offer["receive"],
            }
        )
    return {
        "boards": len(manifest["games"]),
        "counts": dict(counts),
        "changed_moves": changed,
        "later_directed_offers": examples,
        "input_sha256": manifest["file_sha256"],
    }


if __name__ == "__main__":
    result = {split: audit(split) for split in ("development", "holdout")}
    (HERE / "human-replay.json").write_text(json.dumps(result, indent=2) + "\n")
