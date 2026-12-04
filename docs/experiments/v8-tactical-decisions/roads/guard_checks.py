"""Exercise the price, funding and win guards on the real historical award menu."""

import argparse
import json
from dataclasses import replace
from unittest.mock import patch

import completed_funding
import study
from award_road import AwardRoadPolicy, equivalent_edges
from completed_funding import CompletedFunding

from colonist_rl.planner import PlannerPolicy


def run():
    case = json.loads((study.PREV / "midgame/award-edge-case.json").read_bytes())
    slot = {k: case[k] for k in study.SLOT}
    version = case["root_version"]
    captured = {}

    class Captured(Exception):
        pass

    class Observer(AwardRoadPolicy):
        def act(self, view):
            move = super().act(view)
            if view.context.version == version:
                captured.update(
                    view=view,
                    stock=move,
                    label=self.menus[-1],
                    committed=self._economy.committed_action is move,
                    remaining=len(self._economy._remaining),
                )
                raise Captured
            return move

    try:
        study.game(slot, Observer(shadow=True))
    except Captured:
        pass
    view, stock = captured["view"], captured["stock"]
    assert stock.target == 34 and captured["committed"] and not captured["remaining"]
    assert equivalent_edges(view, stock) == (5, [29, 30, 34, 64])

    def decision(*, test_view=view, remaining=(), certified=False, tied=False, weak=None):
        player = CompletedFunding()
        player._economy.committed_action = stock
        player._economy._route_turn = test_view.context.turn_number
        player._economy._remaining = remaining
        if certified:
            player._finisher.certified_action = stock
        edges = captured["label"]["equal_roads"]
        prices = {e: {"site": 26, "value": 4.0 if tied or e == 30 else 1.0} for e in edges}
        receipts = {
            e: {
                "actor_owns_award": True,
                "points_immediately": 6,
                "points_after_funded_builds": 6 if e == weak else 7,
            }
            for e in edges
        }
        with (
            patch.object(PlannerPolicy, "act", return_value=stock),
            patch.object(completed_funding, "site_options", return_value=prices),
            patch.object(completed_funding, "point_receipts", return_value=receipts),
        ):
            move = player.act(test_view)
            if move is not stock:
                assert player.act(test_view) is stock
        return move.target

    late = replace(
        view,
        players=tuple(
            replace(p, victory_points=8) if p.player_id == view.player_id else p
            for p in view.players
        ),
    )
    high_rival = replace(
        view,
        players=tuple(
            replace(p, victory_points=9) if p.player_id == (view.player_id + 1) % 4 else p
            for p in view.players
        ),
    )
    exhausted = replace(
        view,
        players=tuple(
            replace(p, settlements_left=0) if p.player_id == view.player_id else p
            for p in view.players
        ),
    )
    free = replace(view, context=replace(view.context, free_roads=1))
    out = {
        "physical_board": slot["board"],
        "native_root_version": version,
        "native_committed": True,
        "pending_native_funding_steps": 0,
        "equal_five_road_awards": captured["label"]["equal_roads"],
        "synthetic_price_checks": {
            "funding_finished": decision(),
            "ongoing_funding": decision(remaining=(stock,)),
            "current_win_proof": decision(certified=True),
            "equal_prices": decision(tied=True),
            "weaker_same_turn_funding": decision(weak=30),
            "two_points_from_ten": decision(test_view=late),
            "rival_at_nine": decision(test_view=high_rival),
            "no_settlements": decision(test_view=exhausted),
            "free_road": decision(test_view=free),
        },
    }
    assert out["synthetic_price_checks"]["funding_finished"] == 30
    assert all(v == 34 for k, v in out["synthetic_price_checks"].items() if k != "funding_finished")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check"))
    args = parser.parse_args()
    result = run()
    path = study.HERE / "guard-checks.json"
    if args.mode == "run":
        study.dump(path, result)
    else:
        assert json.loads(path.read_bytes()) == result
    print(result)
