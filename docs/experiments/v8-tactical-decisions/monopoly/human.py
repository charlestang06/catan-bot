"""What payout-aware purchase planning would do at logged human card menus."""

import argparse
import gzip
import json
from collections import Counter
from dataclasses import replace

from payout import HERE, MONO, ROLLS, WORLDS, evaluate, menu, samples
from study import ARENA

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import RESOURCES
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.race_to_ten import _PublicRace
from tools.fast_paired_study import _configure_worker


def records(path):
    with gzip.open(path, "rt") as f:
        return list(map(json.loads, f))


def audit():
    base = HERE.parents[3] / "datasets/stac-decisions-v1"
    output = []
    inputs = {}
    for split in ("development", "holdout"):
        folder = base / split
        for f in ("decisions.jsonl.gz", "labels.jsonl.gz"):
            inputs[str((folder / f).relative_to(HERE.parents[3]))] = ARENA["sha"](
                (folder / f).read_bytes()
            )
        streams = [r for r in records(folder / "decisions.jsonl.gz") if r["kind"] == "ordinary"]
        labels = {
            r["id"]: r for r in records(folder / "labels.jsonl.gz") if r["kind"] == "ordinary"
        }
        for j, r in enumerate(streams):
            raw = r["observation"]["observation"]
            if not any(a["kind"] == MONO for a in raw["legal_actions"]):
                continue
            v = view_from_dict(r["observation"])
            if not menu(v):
                continue
            policy = PlannerPolicy()
            stock = policy.act(v)
            new, details = evaluate(v, stock, policy, diagnostic=True)
            row = {
                "id": r["id"],
                "game": r["game_id"],
                "split": split,
                "known_points": v.own_victory_points,
                "port_ratios": _PublicRace(v)._ratios(v.buildings),
                "stock": [stock.kind, stock.resource],
                "payout": [new.kind, new.resource],
                "estimate": details,
            }
            label = labels[r["id"]]
            human = label["human_action"] or {"kind": label["human_action_kind"], "resource": None}
            row["human"] = [human["kind"], human["resource"]]
            if human["kind"] == MONO:
                after = streams[j + 1]
                state = view_from_dict(after["observation"])
                assert (
                    after["game_id"] == r["game_id"]
                    and state.player_id == v.player_id
                    and state.context.version == v.context.version + 1
                )
                delta = [a - b for a, b in zip(state.hand, v.hand, strict=True)]
                idx = RESOURCES.index(human["resource"])
                assert all(n == 0 for i, n in enumerate(delta) if i != idx)
                row["realized_human_haul"] = delta[idx]
                continuations = []
                for following in streams[j + 1 :]:
                    public = following["observation"]["observation"]
                    turn = public["context"]["turn_number"]
                    if following["game_id"] != r["game_id"] or turn > v.context.turn_number + 4:
                        break
                    if public["player_id"] != v.player_id or turn not in (
                        v.context.turn_number,
                        v.context.turn_number + 4,
                    ):
                        continue
                    observed = labels[following["id"]]
                    action = observed["human_action"] or {"kind": observed["human_action_kind"]}
                    continuations.append({"frame": following["id"], "turn": turn, "action": action})
                row["human_continuation"] = continuations
            output.append(row)
    human_plays = [r for r in output if r["human"][0] == MONO]
    return {
        "input_sha256": inputs,
        "games": len({r["game"] for r in output}),
        "menus": len(output),
        "humans_played": len(human_plays),
        "declaration_agreement_on_observed_plays": {
            k: sum(r[k] == r["human"] for r in human_plays) for k in ("stock", "payout")
        },
        "actual_changes": sum(r["stock"] != r["payout"] for r in output),
        "analysis_reasons": dict(Counter(r["estimate"]["reason"] for r in output)),
        "choices": output,
    }


def checks():
    # Reuse a known legal late turn solely to exercise public-information invariants.
    base = HERE.parents[3] / "datasets/stac-decisions-v1"
    frame = "s2-league5-game4:ordinary:248"
    r = next(r for r in records(base / "development/decisions.jsonl.gz") if r["id"] == frame)
    v = view_from_dict(r["observation"])
    race = _PublicRace(v)
    worlds = samples(v, race.initial)
    assert len(worlds) == len(ROLLS) == WORLDS and len(set(worlds)) > 1
    assert {w[0][-1] for w in worlds} == {3}
    outside = tuple(x - y for x, y in zip(v.rules.bank_resources, v.hand))
    assert all(tuple(h + b for h, b in zip(haul, stock)) == outside for haul, stock in worlds)
    haul, bank = worlds[0]
    fixed = replace(v, bank=bank)
    assert samples(fixed, _PublicRace(fixed).initial) == [(haul, bank)] * WORLDS
    assert not menu(replace(v, context=replace(v.context, has_played_development_card=True)))
    assert not menu(replace(v, context=replace(v.context, has_rolled=False)))
    assert not menu(replace(v, legal_actions=tuple(a for a in v.legal_actions if a.kind != MONO)))
    return {
        "source_frame": frame,
        "guaranteed_ore_in_every_sample": 3,
        "distinct_public_worlds": len(set(worlds)),
        "fixed_bank_identifies_aggregate": True,
        "preserves_totals": True,
        "simulated_rolls": WORLDS,
        "no_second_card_same_turn": True,
        "no_preroll_or_new_card_override": True,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["run", "check"])
    args = p.parse_args()
    _configure_worker()
    result = {"human": audit(), "invariants": checks()}
    file = HERE / "human.json"
    if args.mode == "run":
        ARENA["dump"](file, result)
    else:
        assert ARENA["encode"](result) == ARENA["encode"](json.loads(file.read_bytes()))
    print({k: v for k, v in result["human"].items() if k not in ("choices", "input_sha256")})
