"""Veto the two accepted stock offers whose proposers actually preempted a reachable site."""

import argparse
import json
from collections import Counter
from dataclasses import asdict

import native
import study

from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.rival_purchase import forecast_rival_purchase
from colonist_rl.planner.rival_response import trade_exposure


def play(task):
    slot, stock, receipt = task
    offer_version = receipt["version"]
    sites = [int(s) for s in receipt["closed_focal_sites"]]
    risk = []

    class Veto(PlannerPolicy):
        def __init__(self):
            super().__init__()
            self.changes = Counter()
            self.last_change = None

        def act(self, view):
            ordinary = super().act(view)
            self.last_change = None
            if view.context.version != offer_version + 1:
                return ordinary
            assert ordinary.kind == "ACCEPT_TRADE" and view.player_id == slot["seat"]
            offer = view.context.offer
            assert offer.proposer == receipt["rival"] and offer.recipient == slot["seat"]
            give, get = offer.for_player(offer.proposer)
            before = forecast_rival_purchase(view, offer.proposer, required=give)
            after = forecast_rival_purchase(
                view, offer.proposer, give=give, receive=get, required=give
            )
            target = self.destination_plan.target
            guard = trade_exposure(view, offer, target)
            risk.append(
                {
                    "offer": asdict(offer),
                    "remembered": target,
                    "proposer_cards": view.players[offer.proposer].resource_count,
                    "guard": asdict(guard) if guard else None,
                    "before": {str(s): before.closure_probability(view.board, s) for s in sites},
                    "after": {str(s): after.closure_probability(view.board, s) for s in sites},
                }
            )
            answer = next(
                a
                for a in view.legal_actions
                if a.kind == "REJECT_TRADE" and a.offer_id == offer.offer_id
            )
            self.changes["forced_veto"] += 1
            self.last_change = {
                "version": view.context.version,
                "turn": view.context.turn_number,
                "kind": "forced_veto",
            }
            return answer

    veto = Veto()
    changed = json.loads(native.encode(native.native_game(slot, actor=veto)))
    assert veto.changes == {"forced_veto": 1} and len(risk) == 1
    assert stock["end"]["deck"] == changed["end"]["deck"] and all(
        a == b for a, b in zip(stock["rolls"], changed["rolls"])
    )
    split = next(i for i, (a, b) in enumerate(zip(stock["events"], changed["events"])) if a != b)
    a, b = stock["events"][split], changed["events"][split]
    assert a[:4] == b[:4] == [offer_version + 1, receipt["turn"], slot["seat"], "act"]
    assert a[4]["kind"] == "ACCEPT_TRADE" and b[4]["kind"] == "REJECT_TRADE"
    board = native.ARENA["corrected_game"]().reset(slot["board"]).board

    def summarize(raw):
        return {
            "end": raw["end"],
            "sites": {
                str(s): study.endpoint(
                    slot,
                    raw,
                    {
                        "version": offer_version + 1,
                        "turn": receipt["turn"],
                        "rival": receipt["rival"],
                        "site": s,
                    },
                    board,
                )
                for s in sites
            },
        }

    return {
        **slot,
        "offer_version": offer_version,
        "turn": receipt["turn"],
        "rival": receipt["rival"],
        "public_forecast": risk[0],
        "common_events": split,
        "stock": summarize(stock),
        "reject": summarize(changed),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    native.release()
    assert study.identity() == native.read(native.HERE / "freeze.json")
    slots = native.read(native.HERE / "assignments.json")["schedule"]["screen"]
    stocks = native.read_rows(native.HERE / "screen-stock.jsonl.gz")
    audit = native.read_rows(native.HERE / "stock-offers.jsonl.gz")
    tasks = [
        (s, base, r)
        for s, base, g in zip(slots, stocks, audit, strict=True)
        for r in g["offers"]
        if r["decision"] == "ACCEPT_TRADE" and r["closed_focal_sites"]
    ]
    assert len(tasks) == 2
    rows = native.parallel(play, tasks, args.workers)
    file = native.HERE / "exposed-offers.json"
    if args.mode == "run":
        native.dump(file, rows)
    else:
        assert native.encode(rows) == native.encode(native.read(file))
    for r in rows:
        print(
            r["board"],
            r["turn"],
            r["stock"]["end"]["winner"],
            r["reject"]["end"]["winner"],
            r["public_forecast"]["before"],
            r["public_forecast"]["after"],
            flush=True,
        )


if __name__ == "__main__":
    main()
