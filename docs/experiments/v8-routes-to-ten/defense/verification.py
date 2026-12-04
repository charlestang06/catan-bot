"""Audit exchange, card-age and threat witnesses; reconstruct the failed public robber forecast."""

import argparse
import json
import runpy
from dataclasses import replace

import numpy as np
from model import N, affordable, forecast
from study import ARENA, HERE, ROOT, Monitor, game, read_rows

from colonist_rl.board import Port
from colonist_rl.contracts import Building, ResourceBelief, Road, TradeOffer, VisibleEvent


def port_witness():
    view = runpy.run_path(str(ROOT / "tests/test_incoming_trade_risk.py"))["_view"]()
    hand = (0, 0, 1, 0, 0)
    theirs = (0, 1, 1, 2, 2)
    offer = TradeOffer("case", 1, 0, (0, 1, 0, 0, 0), hand)
    players = tuple(
        replace(p, resource_count=(sum(hand), sum(theirs), 0, 0)[i])
        for i, p in enumerate(view.players)
    )
    return replace(
        view,
        context=replace(view.context, offer=offer),
        board=replace(view.board, ports=(Port((21, 22), "SHEEP", 2),)),
        players=players,
        hand=hand,
        beliefs=(ResourceBelief(1, theirs, theirs, theirs, (0,) * 5, True),),
        events=(VisibleEvent(20, "END_TURN", 0),),
    )


def witnesses():
    v = port_witness()

    def counts(view):
        f = forecast(view, view.legal_actions[1], view.legal_actions, "incoming")
        return {a: [r["wins"][1] for r in z] for a, z in f.items()}

    port = counts(v)
    assert port == {"ports": [0, N], "cards": [0, N]}
    four = counts(replace(v, board=replace(v.board, ports=())))
    assert four == {"ports": [0, 0], "cards": [0, 0]}
    # The only remaining hidden card face on this artificial deck is Year of Plenty.
    v = replace(
        v,
        rules=replace(v.rules, development_cards=(0, 1, 0, 0, 0)),
        players=(v.players[0], replace(v.players[1], development_count=1), *v.players[2:]),
    )
    plenty = counts(v)
    assert plenty == {"ports": [0, N], "cards": [N, N]}
    bought = counts(replace(v, events=(*v.events, VisibleEvent(22, "BUY_DEVELOPMENT_CARD", 1))))
    assert bought == port
    played = counts(replace(v, context=replace(v.context, has_played_development_card=True)))
    assert played == port
    army_player = replace(v.players[1], victory_points=8, played_knights=2)
    knight = counts(
        replace(
            v,
            rules=replace(v.rules, development_cards=(3, 0, 0, 0, 0)),
            players=(v.players[0], army_player, *v.players[2:]),
        )
    )
    assert knight == {"ports": [0, 0], "cards": [N, N]}
    wood_offer = replace(v.context.offer, receive=(1, 0, 0, 0, 0))
    monopoly = counts(
        replace(
            v,
            rules=replace(v.rules, development_cards=(0, 0, 1, 0, 0)),
            players=(replace(v.players[0], resource_count=4), *v.players[1:]),
            hand=(4, 0, 0, 0, 0),
            context=replace(v.context, offer=wood_offer),
            buildings=(Building(21, 1),),
            board=replace(v.board, ports=()),
        )
    )
    assert monopoly == {"ports": [0, 0], "cards": [N, N]}
    single_hex = runpy.run_path(str(ROOT / "tests/test_turn_win_search.py"))["_view"]().board
    road = counts(
        replace(
            v,
            rules=replace(v.rules, development_cards=(0, 0, 0, 1, 0)),
            players=(
                v.players[0],
                replace(v.players[1], longest_road=4, victory_points=8),
                *v.players[2:],
            ),
            board=replace(single_hex, ports=()),
            roads=tuple(Road(i, 1) for i in range(4)),
            buildings=(Building(0, 1),),
        )
    )
    assert road == {"ports": [0, 0], "cards": [N, N]}
    # Even an old grant and unlimited surplus cannot produce grain absent from the bank.
    assert not affordable(
        np.array([[12, 0, 0, 0, 3]]),
        np.array([[0, 9, 9, 0, 9]]),
        np.array([0, 0, 0, 2, 3]),
        np.array([2, 4, 4, 4, 4]),
        2,
    )[0]
    return {
        "two_to_one_port": port,
        "ordinary_bank": four,
        "old_plenty": plenty,
        "old_knight": knight,
        "old_monopoly": monopoly,
        "old_road_building": road,
        "new_plenty": bought,
        "card_already_played": played,
    }


def sequences():
    cases = json.loads((HERE / "known-cases.json").read_bytes())
    cases += [
        r for r in read_rows(HERE / "screen-games.jsonl.gz") if r["board"] in (811270034, 811270031)
    ]
    origins = {}
    for case in cases:
        slot = {k: case[k] for k in ("board", "chance", "field", "layout", "seat")}
        root = case["arms"]["cards"]["root"]
        by_arm = {}
        for mode in ("stock", "cards"):
            player = Monitor((), replay=root if mode == "cards" and root["changed"] else None)
            run, events = game(slot, player)
            assert (
                run["trace"] == (case["stock"] if mode == "stock" else case["arms"][mode])["trace"]
            )
            horizon = root["turn"] + ((slot["seat"] - root["turn_owner"]) % 4 or 4)
            selected = []
            for version, turn, seat, call, data in events:
                if version >= root["version"] and turn <= horizon:
                    selected.append(
                        [
                            version,
                            turn,
                            seat,
                            call,
                            {
                                k: x
                                for k, x in data.items()
                                if x is not None and x != [0, 0, 0, 0, 0] and x != (0, 0, 0, 0, 0)
                            },
                        ]
                    )
            by_arm[mode] = {
                "events_through_next_turn": selected,
                "winner": run["winner"],
                "terminal": run["turn"],
                "points": run["points"],
                "rolls": [[t, d] for t, d in run["rolls"] if root["turn"] <= t <= horizon],
            }
        origins[str(slot["board"])] = by_arm
    return origins


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    data = {"constructed": witnesses(), "replayed_positions": sequences()}
    path = HERE / "verification.json"
    if args.mode == "run":
        ARENA["dump"](path, data)
    else:
        assert ARENA["encode"](data) == ARENA["encode"](json.loads(path.read_bytes()))
    print(data["constructed"])
