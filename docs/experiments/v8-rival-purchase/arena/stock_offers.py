"""Audit the purchase after each actual incoming stock offer from observed public board moves."""

import argparse
from dataclasses import replace
from itertools import takewhile

import native

from colonist_rl.contracts import Building, Road
from colonist_rl.settlement_sites import settlement_exclusion, settlement_site_distances


def events(row):
    view = native.ARENA["corrected_game"]().reset(row["board"])
    seat = row["seat"]
    buildings, roads, receipt = {}, [], []
    for i, event in enumerate(row["events"]):
        version, turn, actor, event_kind, move = event
        if event_kind == "act":
            if move["kind"] == "BUILD_SETTLEMENT":
                assert move["target"] not in buildings
                buildings[move["target"]] = Building(move["target"], actor)
            elif move["kind"] == "BUILD_CITY":
                old = buildings[move["target"]]
                assert old.level == 1 and old.owner == actor
                buildings[move["target"]] = replace(old, level=2)
            elif move["kind"] == "BUILD_ROAD":
                roads.append(Road(move["target"], actor))
            continue
        if move["recipient"] != seat:
            continue
        response = row["events"][i + 1]
        assert (
            response[2] == seat
            and response[3] == "act"
            and response[4]["offer_id"] == move["offer_id"]
        )
        after = list(takewhile(lambda e, paid_turn=turn: e[1] == paid_turn, row["events"][i + 2 :]))
        sites = [
            e[4]["target"]
            for e in after
            if e[2] == actor and e[3] == "act" and e[4]["kind"] == "BUILD_SETTLEMENT"
        ]
        buildings_now = tuple(buildings.values())
        players = list(view.players)
        players[seat] = replace(
            players[seat],
            settlements_left=5 - sum(b.owner == seat and b.level == 1 for b in buildings_now),
            roads_left=15 - sum(r.owner == seat for r in roads),
        )
        public = replace(view, players=tuple(players), roads=tuple(roads), buildings=buildings_now)
        distance = settlement_site_distances(
            public, seat, settlement_exclusion(view.board, buildings_now)
        )
        nearby = set(sites)
        nearby.update(v for edge in view.board.edges if set(edge) & set(sites) for v in edge)
        closed = sorted(set(distance) & nearby)
        receipt.append(
            {
                "version": version,
                "turn": turn,
                "rival": actor,
                "decision": response[4]["kind"],
                "subsequent_settlements_this_turn": sites,
                "closed_focal_sites": {str(v): distance[v] for v in closed},
            }
        )
    return {"board": row["board"], "seat": seat, "field": row["field"], "offers": receipt}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    native.release()
    data = [events(r) for r in native.read_rows(native.HERE / "screen-stock.jsonl.gz")]
    counts = {}
    for name in ("ACCEPT_TRADE", "REJECT_TRADE"):
        offers = [e for r in data for e in r["offers"] if e["decision"] == name]
        counts[name] = {
            "offers": len(offers),
            "had_settlement_after": sum(
                bool(o["subsequent_settlements_this_turn"]) for o in offers
            ),
            "closed_focal_site_now_or_one_road": sum(bool(o["closed_focal_sites"]) for o in offers),
            "closed_already_connected_focal_site": sum(
                0 in o["closed_focal_sites"].values() for o in offers
            ),
        }
    assert sum(o["offers"] for o in counts.values()) == sum(len(r["offers"]) for r in data)
    assert len({r["board"] for r in data}) == len(data) == 96
    counts["incoming_offer_boards"] = sum(bool(r["offers"]) for r in data)
    file = native.HERE / "stock-offers.jsonl.gz"
    out = native.HERE / "stock-offers-summary.json"
    if args.mode == "run":
        native.write_rows(file, data)
        native.dump(out, counts)
    else:
        assert data == native.read_rows(file) and counts == native.read(out)
    print(counts, flush=True)


if __name__ == "__main__":
    main()
