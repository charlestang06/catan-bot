"""Reconstruct why the same rival could close vertex 31 on one archived branch."""

import argparse
import json
import math
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from anchor_futures import ARENA, BASE, HERE, SLOT, Forced, first_rival, original

from colonist_rl.contracts import DEVELOPMENT_CARDS
from colonist_rl.planner.monopoly_policy import _unseen_development
from colonist_rl.planner.road_continuation import _distances
from colonist_rl.settlement_sites import connected_settlement_sites


def record(arm, old):
    slot = {k: old[k] for k in SLOT}
    v = old["root"]["version"]
    seat = 3
    rival = []
    details = []

    class Capture(ARENA["ChanceTape"]):
        def step(self, driver, view, action):
            ctx = view.context
            if ctx.version == v:
                direct = connected_settlement_sites(view.board, view.buildings, view.roads, seat)
                actor = driver.policies[seat]
                distances = _distances(driver.env.observe(seat), view.roads, 3)
                b = next(b for b in view.beliefs if b.player_id == seat)
                n = sum(_unseen_development(view))
                card = DEVELOPMENT_CARDS.index("YEAR_OF_PLENTY")
                seen = {ev.sequence for ev in view.events if ev.kind == "PLAY_YEAR_OF_PLENTY"}
                successes = max(
                    0, view.rules.development_cards[card] - view.development[card] - len(seen)
                )
                draws = view.players[seat].development_count
                prior = 1 - math.comb(n - successes, draws) / math.comb(n, draws)
                details.append(
                    {
                        "role": type(actor).__name__,
                        "public_count": view.players[seat].resource_count,
                        "public_rival_development_cards": draws,
                        "unseen_development_population": n,
                        "unseen_year_of_plenty": successes,
                        "uniform_prior_at_least_one_year_of_plenty": prior,
                        "public_lower": list(b.lower),
                        "public_upper": list(b.upper),
                        "public_connected": sorted(direct),
                        "public_roads_to_32": distances.get(32),
                        "offline_rival_memory": actor.destination_plan.target,
                        "offline_rival_hand": list(driver.env.observe(seat).hand),
                    }
                )
            if ctx.version > v and ctx.turn_number <= 45 and view.player_id == seat:
                policy = driver.policies[seat]
                rival.append(
                    {
                        "version": ctx.version,
                        "turn": ctx.turn_number,
                        "kind": action.kind,
                        "target": action.target,
                        "resources": [action.resource, action.second_resource],
                        "give": list(action.give),
                        "receive": list(action.receive),
                        "hand": list(view.hand),
                        "legal_settlements": [
                            a.target for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT"
                        ],
                        "remembered_after_decision": policy.destination_plan.target,
                        "funding_committed": getattr(policy._economy, "committed_action", None)
                        is action,
                        "policy": type(policy).__name__,
                    }
                )
            return super().step(driver, view, action)

    with patch.dict(ARENA, {"ChanceTape": Capture}):
        raw, moves, _ = BASE["game"](slot, Forced(arm, v))
    assert BASE["result"](raw) == old["stock" if arm == "stock" else "roads"] and len(details) == 1
    suffix = [e for e in moves if e[0] > v and e[1] <= 45]
    return (
        raw,
        suffix,
        {
            "public_at_root_and_offline_check": details[0],
            "seat3_replies": rival,
            "events_to_turn45": suffix,
        },
    )


def run():
    old = original()
    stock = record("stock", old)
    other = record("site_edge", old)
    return {
        "board": old["board"],
        "root_version": old["root"]["version"],
        "common_future_rolls": min(len(stock[0]["rolls"]), len(other[0]["rolls"])),
        "stock": stock[2],
        "site_edge": other[2],
        "first_different_rival_event": first_rival(
            stock[1], other[1], old["root"]["version"], old["seat"]
        ),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    result = run()
    file = HERE / "rival-response.json"
    if args.mode == "run":
        BASE["dump"](file, result)
    else:
        assert BASE["encode"](result) == BASE["encode"](json.loads(file.read_bytes()))
    print(result["stock"]["public_at_root_and_offline_check"])
    for arm in ("stock", "site_edge"):
        print(
            arm,
            [(x["turn"], x["kind"], x["target"], x["hand"]) for x in result[arm]["seat3_replies"]],
        )


if __name__ == "__main__":
    main()
