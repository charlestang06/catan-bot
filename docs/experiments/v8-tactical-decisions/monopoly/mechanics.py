"""Check the public payout and preservation of a real simulator finish."""

import argparse
import gzip
import json
import runpy
import sys
from dataclasses import asdict, replace
from unittest.mock import patch

from payout import FINISH, HERE, MONO, WORLDS, PayoutPlanner, samples

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import RESOURCES
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.race_to_ten import _PublicRace

with patch.object(sys, "path", [str(FINISH), *sys.path]):
    fixture = runpy.run_path(str(FINISH / "witnesses.py"))["setup"]


def timeline(policy):
    env = fixture(MONO)
    seat = env.observe().player_id
    start = env.observe().context.turn_number
    moves = []
    for _ in range(32):
        v = env.observe()
        assert v.player_id == seat and v.context.turn_number == start
        a = policy.act(v)
        assert any(a is leg for leg in v.legal_actions)
        done = env.step(a)
        moves.append(asdict(a))
        if done.terminated:
            break
    assert done.winner == seat and env.observe(seat).own_victory_points >= 10
    return moves


def funding_checks(race):
    ratios = race._ratios(race.initial.buildings)
    prices = []
    for donor, ratio in enumerate(ratios):
        receiver = (donor + 1) % 5
        need = tuple(int(i == receiver) for i in range(5))
        hand = tuple(ratio if i == donor else 0 for i in range(5))
        state = replace(race.initial, hand=hand, bank_lower=need, bank_upper=need)
        route = race._fund(state, need)
        assert len(route) == 1 and route[0].give == hand and route[0].receive == need
        assert race._fund(replace(state, bank_lower=(0,) * 5), need) is None
        assert race._fund(replace(state, hand=tuple(max(0, n - 1) for n in hand)), need) is None
        prices.append([RESOURCES[donor], ratio, RESOURCES[receiver]])
    return prices


def verify():
    env = fixture(MONO)
    v = env.observe()
    race = _PublicRace(v)
    worlds = samples(v, race.initial)
    assert len(worlds) == WORLDS
    # Access the referee only to check the public model after its forecast has been saved.
    actual_bank = tuple(env.game.state.resource_freqdeck)
    exact = replace(v, bank=actual_bank)
    exact_worlds = samples(exact, _PublicRace(exact).initial)
    expected = tuple(
        sum(env._hand(p.player_id)[i] for p in v.players if p.player_id != v.player_id)
        for i in range(5)
    )
    assert exact_worlds == [(expected, actual_bank)] * WORLDS
    call = next(a for a in v.legal_actions if a.kind == MONO and a.resource == "ORE")
    env.step(call)
    actual = env.observe()
    assert actual.hand == tuple(
        n + (expected[i] if RESOURCES[i] == "ORE" else 0) for i, n in enumerate(v.hand)
    )
    assert tuple(env.game.state.resource_freqdeck) == actual_bank
    prices = funding_checks(race)
    frame = "s2-league5-game3:ordinary:120"
    source = HERE.parents[3] / "datasets/stac-decisions-v1/development/decisions.jsonl.gz"
    with gzip.open(source, "rt") as fp:
        row = next(r for r in map(json.loads, fp) if r["id"] == frame)
    reported = view_from_dict(row["observation"])
    port = funding_checks(_PublicRace(reported))
    assert {p[1] for p in prices + port} == {2, 3, 4}
    test = PayoutPlanner()
    stock = timeline(PlannerPolicy())
    moves = timeline(test)
    assert moves == stock and test.root is None
    return {
        "native_ore_hauled": expected[-1],
        "payout_lower_from_samples": min(x[0][-1] for x in worlds),
        "native_bank_unchanged": True,
        "exact_aggregate_when_bank_public": True,
        "tested_donor_prices": prices,
        "documented_port_frame": frame,
        "known_2_and_3_to_1_prices": port,
        "protected_card_and_finish": moves,
        "native_winner_ten_points": True,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["run", "check"])
    args = p.parse_args()
    out = verify()
    path = HERE / "mechanics.json"
    data = json.dumps(out, indent=2) + "\n"
    if args.mode == "run":
        path.write_text(data)
    else:
        assert path.read_text() == data
    print(
        out["tested_donor_prices"], out["native_ore_hauled"], len(out["protected_card_and_finish"])
    )
