"""Compare stock's remembered settlement with the alternative award-road destination."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import ARENA, BASE, HERE, SLOT, RaceRoad, after_road, first_arrival, predict

from colonist_rl.planner.race_to_ten import _PublicRace
from colonist_rl.settlement_sites import connected_settlement_sites


def run():
    old = next(
        r
        for r in BASE["read_rows"](
            HERE.parents[1] / "v8-road-continuations/search/screen-games.jsonl.gz"
        )
        if r["board"] == 811361011
    )
    slot = {k: old[k] for k in SLOT}
    version = old["root"]["version"]

    class Probe(RaceRoad):
        def __init__(self):
            super().__init__(shadow=True, only_version=version)
            self.detail = None

        def act(self, view):
            stock = super().act(view)
            if view.context.version == version:
                site = self.destination_plan.target
                assert site == 30 and len(self.destination_plan.route) == 0 and stock.target == 7
                reached = connected_settlement_sites(
                    view.board, view.buildings, view.roads, view.player_id
                )
                assert (
                    site in reached
                    and 31 not in reached
                    and any(set(e) == {site, 31} for e in view.board.edges)
                )
                race = _PublicRace(view)
                data = {}
                for edge in (7, 39):
                    road = next(
                        a for a in view.legal_actions if a.kind == "BUILD_ROAD" and a.target == edge
                    )
                    post = after_road(view, race._project_root(road))
                    available = connected_settlement_sites(
                        post.board, post.buildings, post.roads, post.player_id
                    )
                    data[edge] = {
                        "connected_now": sorted(available),
                        "forecasts": {v: predict(post, v) for v in (site, 31)},
                    }
                self.detail = {
                    "root": version,
                    "turn": view.context.turn_number,
                    "seat": view.player_id,
                    "remembered": site,
                    "route": list(self.destination_plan.route),
                    "original_connected": sorted(reached),
                    "edge_30_to_31": next(
                        i for i, e in enumerate(view.board.edges) if set(e) == {site, 31}
                    ),
                    "hand_before": list(view.hand),
                    "site30_legal_now": any(
                        a.kind == "BUILD_SETTLEMENT" and a.target == 30 for a in view.legal_actions
                    ),
                    "post_road": data,
                }
            return stock

    probe = Probe()
    raw, _, events = BASE["game"](slot, probe)
    assert BASE["result"](raw) == old["stock"]
    board = ARENA["corrected_game"]().reset(slot["board"]).board
    return {
        **probe.detail,
        "observed_stock": {
            v: first_arrival(slot, events, old["root"], v, board, raw["turn"]) for v in (30, 31)
        },
        "stock": BASE["result"](raw),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    result = run()
    path = HERE / "retained-site.json"
    if args.mode == "run":
        BASE["dump"](path, result)
    else:
        assert json.loads(json.dumps(result)) == json.loads(path.read_bytes())
    print(
        "Remembered",
        result["remembered"],
        "already connected; after either paid road",
        {
            e: {s: round(v["own_exact"], 4) for s, v in c["forecasts"].items()}
            for e, c in result["post_road"].items()
        },
    )


if __name__ == "__main__":
    main()
