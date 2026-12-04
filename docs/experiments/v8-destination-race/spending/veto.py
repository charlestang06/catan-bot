"""Can v8 protect vertex 47 just by declining the observed funding trade?"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from repair import ARENA, CORE

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent


class Veto(PlannerPolicy):
    def __init__(self):
        super().__init__()
        self.stats = {}
        self.decisions = []
        self.hit = False

    def act(self, view):
        stock = super().act(view)
        offer = view.context.offer
        if (
            not self.hit
            and stock.kind == "ACCEPT_TRADE"
            and view.context.turn_number == 48
            and offer
            and offer.proposer == 2
            and offer.recipient == 1
            and offer.give == (0, 0, 0, 1, 0)
            and offer.receive == (1, 0, 0, 0, 0)
        ):
            self.hit = True
            return next(
                a
                for a in view.legal_actions
                if a.kind == "REJECT_TRADE" and a.offer_id == offer.offer_id
            )
        return stock


def play(task):
    row, index = task
    slot = {k: row[k] for k in ARENA.SLOT}
    v = row["root"]["version"]
    suffix = (v, ARENA.ARENA["_key"](811387, slot["board"], index)) if index else None
    stock, events_a, sites_a = ARENA.game(slot, PlannerPolicy(), suffix, native_stock=True)
    assert ARENA.result(stock) == row["stock"]
    actor = Veto()
    alt, events_b, sites_b = ARENA.game(slot, actor, suffix)
    assert stock["deck"] == alt["deck"] and all(
        x == y for x, y in zip(stock["rolls"], alt["rolls"])
    )
    board = ARENA.ARENA["corrected_game"]().reset(slot["board"]).board
    first = None
    if actor.hit:
        old, new = next((x, y) for x, y in zip(events_a, events_b) if x != y)
        assert (
            old[:4] == new[:4]
            and old[1:4] == [48, 1, "act"]
            and old[4]["kind"] == "ACCEPT_TRADE"
            and new[4]["kind"] == "REJECT_TRADE"
            and old[4]["offer_id"] == new[4]["offer_id"]
        )
        first = [old, new]
    else:
        assert events_a == events_b and stock["trace"] == alt["trace"]
    site = lambda records: CORE["first_event"](records, slot, row["root"], 47, board)
    return {
        "index": index,
        "suffix": suffix,
        "hit": actor.hit,
        "first_difference": first,
        "stock": ARENA.result(stock),
        "veto": ARENA.result(alt),
        "secure_immediately": row["candidate"],
        "stock_site": site(sites_a),
        "veto_site": site(sites_b),
        "secure_site": row["timeline"]["candidate"]["site"],
        "veto_rival_turn48": [e for e in events_b if e[1] == 48],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    src = next(
        r for r in ARENA.read_rows(HERE / "repair-screen-games.jsonl.gz") if r["board"] == 811385051
    )
    other = ARENA.read_rows(HERE / "repair-futures-games.jsonl.gz")
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
    ):
        games = list(pool.map(play, [(r, i) for i, r in enumerate([src, *other])]))
    result = {"posthoc_selected_board": src["board"], "focal": src["seat"], "games": games}
    path = HERE / "veto.json"
    if args.mode == "run":
        ARENA.dump(path, result)
    else:
        assert ARENA.encode(result) == ARENA.encode(json.loads(path.read_bytes()))
    print(
        [
            (r["index"], r["hit"], r["stock"]["winner"], r["veto"]["winner"], r["veto_site"])
            for r in games
        ]
    )


if __name__ == "__main__":
    main()
