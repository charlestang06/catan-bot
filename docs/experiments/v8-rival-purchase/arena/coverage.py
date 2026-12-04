"""Count actual rival-purchase comparisons on a prespecified prefix of the fresh panel."""

import argparse
from collections import Counter, defaultdict
from unittest.mock import patch

import native
import study

from colonist_rl.planner import rival_destination as roads
from colonist_rl.planner import rival_response as replies


def inspect(slot):
    seen = defaultdict(set)
    counts = Counter()

    def count(kind, version):
        counts[kind] += 1
        seen[kind].add(version)

    def wrap_forecast(label, method):
        def call(view, seat, **kwargs):
            result = method(view, seat, **kwargs)
            count(label, view.context.version)
            if result.support:
                count(label + "_supported", view.context.version)
            return result

        return call

    stock_menu, stock_exposure = roads._option_menu, replies.trade_exposure
    refresh = roads.RivalDestinationPlanner._refresh_route

    def options(view, ordinary, tracker, me):
        result = stock_menu(view, ordinary, tracker, me)
        count("road_or_spend_menu", view.context.version)
        if result[1]:
            count("competing_sites", view.context.version)
        return result

    def trade(view, offer, *args, **kwargs):
        name = "outgoing_offer" if view.player_id == offer.proposer else "would_accept_offer"
        count(name, view.context.version)
        result = stock_exposure(view, offer, *args, **kwargs)
        if result is not None:
            count(name + "_veto", view.context.version)
        return result

    def refresh_route(view, tracker):
        count("public_network_refresh", view.context.version)
        before = tracker.target, tracker.route
        refresh(view, tracker)
        if before != (tracker.target, tracker.route):
            count("refresh_changed_target_or_path", view.context.version)

    with (
        patch.object(roads, "_option_menu", options),
        patch.object(replies, "trade_exposure", trade),
        patch.object(
            roads,
            "forecast_rival_purchase",
            wrap_forecast("road_forecast", roads.forecast_rival_purchase),
        ),
        patch.object(
            replies,
            "forecast_rival_purchase",
            wrap_forecast("trade_forecast", replies.forecast_rival_purchase),
        ),
        patch.object(roads.RivalDestinationPlanner, "_refresh_route", staticmethod(refresh_route)),
    ):
        game = native.native_game(slot, actor=replies.RivalResponsePlanner())
    return {
        **slot,
        "trace": game["end"]["trace"],
        "counts": dict(counts),
        "unique_decisions": {k: len(v) for k, v in seen.items()},
        "interventions": dict(Counter(r["kind"] for r in game["changes"])),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    native.release()
    assert study.identity() == native.read(native.HERE / "freeze.json")
    rows_path, summary_path = (
        native.HERE / "coverage.jsonl.gz",
        native.HERE / "coverage-summary.json",
    )
    slots = native.read(native.HERE / "assignments.json")["schedule"]["screen"][:16]
    if args.mode == "run":
        native.write_rows(rows_path, native.parallel(inspect, slots, args.workers))
    rows = native.read_rows(rows_path)
    assert all(all(r[k] == x for k, x in s.items()) for r, s in zip(rows, slots, strict=True))
    totals = {
        name: dict(sum((Counter(r[name]) for r in rows), Counter()))
        for name in ("counts", "unique_decisions", "interventions")
    }
    totals["boards_with_observation"] = dict(
        sum((Counter({k: 1 for k in r["counts"]}) for r in rows), Counter())
    )
    if args.mode == "run":
        native.dump(summary_path, totals)
    else:
        assert totals == native.read(summary_path)
        combined = native.read_rows(native.HERE / "screen-games.jsonl.gz")[:16]
        assert all(
            r["trace"] == game["combined"]["trace"] for r, game in zip(rows, combined, strict=True)
        )
    if args.mode == "replay":
        for i in (0, 1):
            assert native.encode(inspect(slots[i])) == native.encode(rows[i])
    print(totals, flush=True)


if __name__ == "__main__":
    main()
