"""Follow the sole screened long claim rejected by the loose stock-win ceiling.

Include the original tape and two fresh dice/steal futures, keyed with fixed
domain 2368471, repeats 1 and 2, at the first eligible root. Each comparison
shares the board, deck, prefix and future chance draws. Complete the paid claim
when still legal and yield to a certified new win. This is a conditional case
selected after the screen, separate from its 32 independent results.
"""

import argparse
import json
import runpy
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from claim import ClaimPlanner, find_claim

from colonist_rl.planner.funding import _after_spending
from colonist_rl.planner.race_to_ten import _PublicRace
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
DRIVER = runpy.run_path(str(HERE / "study.py"))
ROADS, dump, encode, inputs = (DRIVER[k] for k in ("ROADS", "dump", "encode", "inputs"))


class Probe(ClaimPlanner):
    def __init__(self, force=False):
        super().__init__()
        self.force = force
        self.blocked = None

    def act(self, view):
        n = self.stats["uncertain_stock_win"]
        ordinary = super().act(view)
        if self.stats["uncertain_stock_win"] == n or self.blocked is not None:
            return ordinary
        status, edges, nodes = find_claim(view)
        assert status == "proved" and len(edges) >= 3
        race = _PublicRace(view)
        state, holder = _after_spending(race, ordinary)
        cap = (
            race.points(state, holder)
            + (ordinary.kind == "BUY_DEVELOPMENT_CARD")
            + sum(state.hand) // 3
            + 2 * (holder != race.actor)
        )
        self.blocked = {
            "version": view.context.version,
            "turn": view.context.turn_number,
            "score_before": view.own_victory_points,
            "hand": list(view.hand),
            "stock": [ordinary.kind, ordinary.target],
            "remaining_after_stock": list(state.hand),
            "stock_upper": cap,
            "road_score": view.own_victory_points + 2,
            "proved_route": list(edges),
            "search_states": nodes,
        }
        assert cap >= 10 and self.blocked["road_score"] < 10
        if not self.force:
            return ordinary
        self.decisions.append(self.blocked)
        self.stats["fired"] += 1
        self.remaining = edges[1:]
        self.claim_turn = view.context.turn_number
        self.next_version = view.context.version + 1
        self.receipts.append([view.context.version, edges[0]])
        return next(
            a for a in view.legal_actions if a.kind == "BUILD_ROAD" and a.target == edges[0]
        )


def play(task):
    slot, root, future = task
    seed = ROADS["ARENA"]["_key"](2368471, slot["board"], future) if future else None
    suffix = (root["version"], seed) if future else None
    ordinary, forced = Probe(), Probe(force=True)
    x, a, stock_events = ROADS["game"](slot, ordinary, suffix)
    y, b, forced_events = ROADS["game"](slot, forced, suffix)
    assert ordinary.blocked == forced.blocked == root
    assert x["deck"] == y["deck"] and all(p == q for p, q in zip(x["rolls"], y["rolls"]))
    first = next((old, new) for old, new in zip(a, b) if old != new)
    assert first[0][:4] == first[1][:4] == [root["version"], root["turn"], slot["seat"], "act"]
    assert [first[0][4]["kind"], first[0][4]["target"]] == root["stock"] and first[1][4][
        "target"
    ] == root["proved_route"][0]
    assert [edge for _, edge in forced.receipts] == root["proved_route"]
    complete = next(e for e in forced_events if e["version"] == forced.receipts[-1][0])
    assert complete["holder"] == slot["seat"] and complete["focal_points"] == root["road_score"]

    def purchases(events):
        return [
            [e[4]["kind"], e[4]["target"], e[4]["give"], e[4]["receive"]]
            for e in events
            if e[0] >= root["version"]
            and e[1] == root["turn"]
            and e[2] == slot["seat"]
            and e[3] == "act"
        ]

    def awards(events):
        return {
            "last_observed_holder": events[-1]["holder"],
            "first_award_after_root": next(
                (
                    e["turn"]
                    for e in events
                    if e["version"] >= root["version"] and e["holder"] == slot["seat"]
                ),
                None,
            ),
        }

    return {
        "future": future,
        "chance_after_choice": seed,
        "stock": ROADS["result"](x),
        "forced": ROADS["result"](y),
        "stock_purchases": purchases(a),
        "forced_purchases": purchases(b),
        "confirmed_claim": complete,
        "stock_award": awards(stock_events),
        "forced_award": awards(forced_events),
    }


def selected_ending():
    report = json.loads((HERE / "protected-case.json").read_bytes())
    row = next(r for r in report["futures"] if r["future"] == 1)
    v = report["root"]["version"]
    slot = report["assignment"]
    out = {}
    for mode in ("stock", "forced"):
        end, actions, boards = ROADS["game"](
            slot, Probe(force=mode == "forced"), (v, row["chance_after_choice"])
        )
        assert end["trace"] == row[mode]["trace"]
        out[mode] = {
            "winning_action": actions[-1],
            "roads_on_claim_turn": [
                [e["target"], e["focal_trail"], e["holder"]]
                for e in boards
                if e["version"] >= v and e["turn"] == report["root"]["turn"]
            ],
            "subsequent_own_purchases": [
                [a[1], a[4]["kind"], a[4]["target"]]
                for a in actions
                if a[1] > report["root"]["turn"]
                and a[2] == slot["seat"]
                and a[3] == "act"
                and a[4]["kind"]
                in {"BUY_DEVELOPMENT_CARD", "BUILD_CITY", "BUILD_ROAD", "BUILD_SETTLEMENT"}
            ],
        }
    print(json.dumps(out, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check", "ending"))
    args = parser.parse_args()
    assert json.loads((HERE / "freeze.json").read_bytes())["inputs"] == inputs()
    if args.mode == "ending":
        selected_ending()
        return
    eligible = [
        r
        for r in ROADS["read_rows"](HERE / "screen-games.jsonl.gz")
        if r["stats"].get("uncertain_stock_win")
    ]
    assert len(eligible) == 1
    source = eligible[0]
    slot = {k: source[k] for k in ROADS["SLOT"]}
    observer = Probe()
    end, _, _ = ROADS["game"](slot, observer)
    assert ROADS["result"](end) == source["stock"] and observer.blocked is not None
    tasks = [(slot, observer.blocked, i) for i in range(3)]
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(2, initializer=_configure_worker) as pool,
    ):
        rows = list(pool.map(play, tasks))
    assert rows[0]["stock"] == source["stock"]
    report = {"assignment": slot, "root": observer.blocked, "futures": rows}
    path = HERE / "protected-case.json"
    if args.mode == "run":
        dump(path, report)
    else:
        assert encode(json.loads(path.read_bytes())) == encode(report)
    print(
        observer.blocked, [(r["future"], r["stock"]["winner"], r["forced"]["winner"]) for r in rows]
    )


if __name__ == "__main__":
    main()
