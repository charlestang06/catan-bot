"""Controlled native card-and-port wins and bounds-only falsification checks."""

import argparse
import json
from dataclasses import asdict, replace

from cards import HERE, KNIGHT, MONOPOLY, PLENTY, card_choices, enhanced, grant, public_bank
from study import Probe

from colonist_rl.contracts import RESOURCES, Action
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.race_to_ten import _PublicRace
from colonist_rl.simulator import corrected_game


def fixture():
    data = json.loads((HERE.parents[3] / "tests/fixtures/gameplay-endgames.json").read_bytes())
    case = data["city_trade_longest_road"]
    env = corrected_game()
    env.reset(case["board_seed"])
    for entry in case["recorded_actions"][: case["decision_version"]]:
        env.step(Action(**entry))
    assert env.observe().own_victory_points == 7
    return env


def set_hand(env, seat, hand):
    before = [env._hand(p) for p in range(4)]
    state = env.game.state
    for i, resource in enumerate(RESOURCES):
        state.resource_freqdeck[i] += before[seat][i] - hand[i]
        state.player_state[f"P{seat}_{resource}_IN_HAND"] = hand[i]
    env._record_known_changes(before, "PUBLIC_FIXTURE_HAND_CHANGE", seat)


def add_card(env, seat, kind):
    state = env.game.state
    player = state.player_state
    if kind in state.development_listdeck:
        state.development_listdeck.remove(kind)
    else:
        # Reassign an already spent copy in this constructed position.
        donor = next(p for p in range(4) if player[f"P{p}_PLAYED_{kind}"] > 0)
        player[f"P{donor}_PLAYED_{kind}"] -= 1
    player[f"P{seat}_{kind}_IN_HAND"] += 1
    if kind == "VICTORY_POINT":
        player[f"P{seat}_ACTUAL_VICTORY_POINTS"] += 1
    else:
        player[f"P{seat}_{kind}_OWNED_AT_START"] = True


def setup(card):
    env = fixture()
    seat = env.observe().player_id
    player = env.game.state.player_state
    for _ in range(2):
        add_card(env, seat, "VICTORY_POINT")
    if card == MONOPOLY:
        add_card(env, seat, "MONOPOLY")
        set_hand(env, seat, (0, 0, 0, 6, 0))
        receiver = (seat + 1) % 4
        hand = list(env._hand(receiver))
        hand[-1] += 2
        set_hand(env, receiver, hand)
    else:
        add_card(env, seat, "KNIGHT")
        challenger = 3
        assert player[f"P{seat}_HAS_ARMY"] and player[f"P{seat}_PLAYED_KNIGHT"] == 3
        player["P0_PLAYED_KNIGHT"] -= 1
        player[f"P{challenger}_PLAYED_KNIGHT"] += 1
        for p, gain in ((seat, -2), (challenger, 2)):
            player[f"P{p}_HAS_ARMY"] = gain > 0
            player[f"P{p}_ACTUAL_VICTORY_POINTS"] += gain
            player[f"P{p}_VICTORY_POINTS"] += gain
        set_hand(env, seat, (0, 0, 0, 6, 2))
    env._refresh_actions()
    env.assert_resource_conservation()
    return env


def check_case(kind):
    env = setup(kind)
    view = env.observe()
    seat = view.player_id
    legal = card_choices(view)
    root = next(a for a in legal if a.kind == kind and a.resource in (None, "ORE"))
    route = enhanced(view, legal, root)
    assert route and route.path[0] == root
    if kind == MONOPOLY:
        # Same public totals, but strip known hand bounds. Positive expected
        # value or true ore held behind the scene cannot certify the payoff.
        hidden = replace(view, beliefs=(), bank=None)
        assert enhanced(hidden, card_choices(hidden), root) is None
    stock = PlannerPolicy()
    actions = []
    for step in route.path:
        state = env.observe()
        if state.context.kind == "MOVE_ROBBER":
            # Exercise the zero-haul branch explicitly.
            move = next(
                a for a in state.legal_actions if a.kind == "MOVE_ROBBER" and a.partner is None
            )
            before = state.hand
            env.step(move)
            state = env.observe()
            assert state.hand == before
            actions.append(asdict(move))
        actual = next(a for a in state.legal_actions if a == step)
        actions.append(asdict(actual))
        result = env.step(actual)
        assert not result.truncated and result.terminated == (step == route.path[-1])
    assert result.winner == seat and env.observe(seat).own_victory_points == 10
    return {
        "card": kind,
        "initial_points": view.own_victory_points,
        "initial_hand": view.hand,
        "stock_first": asdict(stock.act(view)),
        "guaranteed_resource_gain": route.guaranteed_gain,
        "realized_actions": actions,
        "winner": seat,
        "terminal_points": 10,
    }


def policy_comparison(kind):
    branches = {}
    for name, policy in (("stock", PlannerPolicy()), ("extended", Probe("extended"))):
        env = setup(kind)
        start = env.observe()
        actions = []
        for _ in range(40):
            view = env.observe()
            assert (
                view.context.turn_number == start.context.turn_number
                and view.player_id == start.player_id
            )
            action = policy.act(view)
            actions.append(asdict(action))
            result = env.step(action)
            assert not result.truncated
            if result.terminated or action.kind == "END_TURN":
                break
        else:
            raise AssertionError("constructed card turn exceeded 40 decisions")
        branches[name] = {
            "actions": actions,
            "won_this_turn": result.winner == start.player_id,
            "domestic_offers_enabled": False,
            "proven_path": policy.roots.get("extended") if name == "extended" else None,
        }
    return branches


def menu_test():
    factory = __import__("runpy").run_path(str(HERE.parents[3] / "tests/test_turn_win_search.py"))[
        "_view"
    ]
    view = factory()
    # Full actual game bank is hidden. A posted two-wheat Year of Plenty draw
    # guarantees two wheat, even if a different pair is selected on this turn.
    cards = (
        Action(PLENTY, resource="WHEAT", second_resource="WHEAT"),
        Action(PLENTY, resource="ORE", second_resource="SHEEP"),
    )
    initial_view = replace(view, legal_actions=(*cards, *view.legal_actions))
    state = _PublicRace(initial_view).initial
    bounded = public_bank(initial_view, state, cards)
    assert state.bank_lower[3] == 1 and bounded.bank_lower[3] == 2
    assert grant(cards[1])[3] == 0
    # Duplicate legal descriptions still guarantee two, never four.
    assert public_bank(initial_view, state, (*cards, *cards)) == bounded
    return {
        "initial_lower": state.bank_lower,
        "proved_lower": bounded.bank_lower,
        "selected_pair": [cards[1].resource, cards[1].second_resource],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("op", choices=["run", "check"])
    args = parser.parse_args()
    report = {
        "controlled_native": [check_case(k) for k in (MONOPOLY, KNIGHT)],
        "legal_menu": menu_test(),
        "actual_policy_on_controlled_turn": {k: policy_comparison(k) for k in (MONOPOLY, KNIGHT)},
    }
    raw = json.dumps(report, indent=2) + "\n"
    output = HERE / "witnesses.json"
    if args.op == "run":
        output.write_text(raw)
    else:
        assert raw == output.read_text()
    print(raw)
