"""Match a completed V13 Practice game's decisions and four-wallet settlements."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from check_tabletop_run import RESOURCES, counts, native_worker_stats, require

V13 = "compact256-v13-scored-buyer"
UNCHANGED = {"same_selection", "kept_native", "unsupported_menu", "unsupported_public_worlds"}
SCORED = {"kept_native", "selected_v11"}


def payable_counter_menu(decision):
    state = decision["state"]
    return state["prompt"] == "pick_partner" and state["offer"] is not None and any(
        move[0] == "confirm" and state["offer"]["answers"].get(str(move[1]["partner"])) == "counter"
        for move in (decision["legal"] or ())
    )


def wallet(state, seat):
    return next(row["hand"] for row in state["players"] if row["seat"] == seat)


def verify_market_action(action, before, after):
    """Prove exact referee cash, or no cash, on the chosen original invitation."""
    kind = action[0]
    offer = before["offer"]
    require(offer is not None and before["bank"] == after["bank"], "trade lacks a live stable bank")
    owner = offer["from"]
    require(owner == before["on_turn"] == before["current"] and after["offer"] is None,
            "buyer did not uniquely close its current invitation")
    if kind == "cancel":
        require(all(wallet(before, seat) == wallet(after, seat) for seat in range(4)), "withdrawal moved cards")
        return "unpaid"

    seller = action[1]["partner"]
    require(type(seller) is int and seller in offer["to"] and seller != owner, "wrong settlement seat")
    answer = offer["answers"].get(str(seller))
    require(answer in {"accept", "counter"}, "seller never offered a payable price")
    price = offer if answer == "accept" else offer["counters"][str(seller)]
    give, receive = price["give"], price["get"]
    require(give and receive and set(give) <= set(RESOURCES) and set(receive) <= set(RESOURCES)
            and all(type(n) is int and n > 0 for n in (*give.values(), *receive.values()))
            and not set(give) & set(receive), "invalid typed price")
    for seat in range(4):
        previous, realized = wallet(before, seat), wallet(after, seat)
        local_give, local_get = (give, receive) if seat == owner else (receive, give) if seat == seller else ({}, {})
        require(all(previous[r] >= local_give.get(r, 0)
                    and realized[r] == previous[r] - local_give.get(r, 0) + local_get.get(r, 0)
                    for r in RESOURCES), "settlement differs from typed terms or changes a bystander")
    return "original" if answer == "accept" else "revised"


def review_outcome(review, decide, step, next_state):
    native, selected, status, rows = (review[name] for name in ("native", "selected", "status", "rows"))
    require(decide["state"]["prompt"] == "pick_partner" and native in decide["legal"] and selected in decide["legal"]
            and selected == step["action"] and selected[0] in {"confirm", "cancel"},
            "scorer output differs from the exact legal, factual referee decision")
    require(payable_counter_menu(decide), "V13 reviewed a menu without a payable revised price")
    require(type(rows) is int and (rows in {4, 6} if status in SCORED else rows == 0)
            and ((status == "selected_v11" and native != selected) or (status in UNCHANGED and selected == native)),
            "misclassified changed action, row count or scoring-service failure")
    return verify_market_action(selected, decide["state"], next_state)


def verify(records, console, expected_v13=4):
    require(len(records) > 2 and records[0]["type"] == "before" and records[-1]["type"] == "after",
            "missing complete referee recording")
    start, end = records[0], records[-1]
    game = start["game_id"]
    rules = start["ruleset"]
    require(start["players"] == 4 and rules["bank_shortage"] == rules["player_trading"] == "rulebook"
            and "offer_limit" in rules and rules["offer_limit"] is None and rules.get("counteroffers", True) is True
            and start.get("public_practice_observations", True) is True
            and all(row["game_id"] == game for row in records),
            "wrong announced tabletop rules or mixed referee games")
    fields = {"osp-result", "stats", "v13-tabletop-review", "v13-tabletop-stats"}
    evidence = {name: [] for name in fields}
    for line in console.splitlines():
        if line.startswith("{") and any(f'"type": "{kind}"' in line or f'"type":"{kind}"' in line for kind in fields):
            row = json.loads(line)
            require(row["game_id"] == game, "foreign tabletop console receipt")
            evidence[row["type"]].append(row)
    final = evidence["osp-result"]
    require(len(final) == 1 and final[0]["gaps"] == 0 and final[0]["result"] == end["result"]
            and end["truncated"] is False and final[0]["winner"] == end["winner"]
            and final[0]["vp"] == end["vp"], "no clean, independently logged terminal result")
    winner = end["winner"]
    require(type(winner) is int and winner in range(4) and len(end["vp"]) == 4
            and end["vp"][winner] >= rules.get("victory_points", 10), "no genuine winner")
    roster = end["result"]["seats"]
    seats = {row["seat"] for row in roster if row["agent"] == V13}
    require(len(roster) == 4 and len(seats) == expected_v13 and {row["seat"] for row in roster} == set(range(4))
            and all(row["fallbacks"] == row["resyncs"] == row["expired_trades"] == 0 and not row["failures"] for row in roster)
            and all(row["needs"] == "truth" and row["observe"] is True and row["lean"] is False
                    for row in roster if row["seat"] in seats), "wrong seat identities or native/observer health")
    native = [row for row in evidence["stats"] if row["seat"] in seats]
    native = native_worker_stats(native, [row for row in roster if row["seat"] in seats], game)

    counts(start["state"])
    require(counts(end["state"]) == end["final_resource_totals"], "terminal public bank totals differ")
    decisions, steps = records[1:-1:2], records[2:-1:2]
    require(len(decisions) == len(steps) == end["result"]["moves"], "missing paired decisions and steps")
    outcomes, actions = Counter(), Counter()
    for n, (decision, step) in enumerate(zip(decisions, steps, strict=True)):
        require(decision["type"] == "decide" and step["type"] == "step" and decision["n"] == step["n"] == n
                and decision["seat"] == step["seat"], "missing, duplicated or stale referee step")
        counts(decision["state"])
        action = step["action"]
        actions[action[0]] += 1
        next_state = decisions[n + 1]["state"] if n + 1 < len(decisions) else end["state"]
        if action[0] in {"confirm", "cancel"}:
            outcomes[verify_market_action(action, decision["state"], next_state)] += 1
        elif action[0] == "respond" and next_state["offer"] is None:
            before = decision["state"]
            require(action[1]["accept"] is False and before["bank"] == next_state["bank"]
                    and all(wallet(before, seat) == wallet(next_state, seat) for seat in range(4)),
                    "final denial changed the wallets instead of closing unpaid")
            outcomes["no_partner"] += 1

    expected_reviews = {row["n"] for row in decisions if row["seat"] in seats and payable_counter_menu(row)}
    status_by_seat = {seat: Counter() for seat in seats}
    matches, seen = Counter(), set()
    for review in evidence["v13-tabletop-review"]:
        seat, n = review["seat"], review["n"]
        require(seat in seats and type(n) is int and 0 <= n < len(steps) and n not in seen
                and steps[n]["seat"] == seat, "unconsumed or duplicate scored decision")
        seen.add(n)
        confirmed = decisions[n + 1]["state"] if n + 1 < len(decisions) else end["state"]
        outcome = review_outcome(review, decisions[n], steps[n], confirmed)
        status_by_seat[seat][review["status"]] += 1
        status_by_seat[seat]["value_rows"] += review["rows"]
        if review["status"] == "selected_v11":
            matches[outcome] += 1
    require(seen == expected_reviews, "recorded reviews differ from all legal payable-counter menus")

    stats = evidence["v13-tabletop-stats"]
    require(len(stats) == len(seats) and {row["seat"] for row in stats} == seats
            and all(row["finished"] is True and {k: v for k, v in row.items()
                                                  if k not in {"type", "game_id", "seat", "finished"}}
                    == status_by_seat[row["seat"]] for row in stats), "terminal V13 review counts differ from live choices")
    return {"winner": winner, "v13_seats": sorted(seats), "steps": len(steps), "actions": dict(actions),
            "review_count": len(seen), "scored_rows": sum(row["value_rows"] for row in status_by_seat.values()),
            "native_searches": sum(row["searches"] for row in native),
            "native_iterations": sum(row["iterations"] for row in native),
            "status_by_seat": {k: dict(v) for k, v in sorted(status_by_seat.items())},
            "actual_closures": dict(outcomes), "changed_actual_closures": dict(matches),
            "final_resource_totals": end["final_resource_totals"], "gaps": 0,
            "public_observation_marker_in_referee_header": "public_practice_observations" in start}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("journal", type=Path)
    cli.add_argument("console", type=Path, nargs="+", help="the terminal server log and each worker's stderr log")
    cli.add_argument("--v13-seats", type=int, default=4)
    args = cli.parse_args()
    raw_journal = args.journal.read_bytes()
    logs = {path.name: path.read_bytes() for path in args.console}
    require(len(logs) == len(args.console), "duplicate console log names")
    require(raw_journal.endswith(b"\n"), "truncated referee record")
    console = "\n".join(log.decode() for log in logs.values())
    checked = verify([json.loads(line) for line in raw_journal.splitlines()], console, args.v13_seats)
    print(json.dumps(checked | {"journal_sha256": sha256(raw_journal).hexdigest(),
                                "console_sha256": {name: sha256(log).hexdigest() for name, log in logs.items()}},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
