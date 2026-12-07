"""Check a completed four-robot tabletop Practice compatibility recording."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

RESOURCES = ("lumber", "brick", "wool", "grain", "ore")
LEGACY_MODELS = {
    "v8": ("PlannerPolicy", "public-planner-v8+fourth-seat-road-grant"),
    "v9": ("DesktopMarketPolicy", "v9-neural-economic-value+robber-forecast+discard-value+purchase-market-v1"),
    "v10": ("DesktopMarketPolicy", "v9-neural-economic-value+robber-forecast+discard-value+opponent-specific-premium-ladder"),
}
OSP_POLICIES = {
    "v11": ("colonist-rl-v11-posterior-counters", "view"),
    "v12": ("lanzenbrecher-ismcts-fair-256it-b16-serial", "truth"),
    "v13": ("compact256-v13-scored-buyer", "truth"),
}
SEAT = re.compile(r"^Catan Practice seat=(\d+) policy=([\w]+) model=(\S+)\s*$", re.MULTILINE)
FORCED = re.compile(r"^For robot .*: force (?:end turn|discard/pick) in game ", re.MULTILINE)
NATIVE_FAULTS = ("patches", "fallbacks", "rebuilds", "resyncs", "resyncs_asked")


def require(ok, issue):
    if not ok:
        raise ValueError(issue)


def counts(state):
    bank = {name: state["bank"][name] for name in RESOURCES}
    people = state["players"]
    require(len(people) == 4 and {p["seat"] for p in people} == {0, 1, 2, 3}, "invalid four-seat state")
    totals = dict.fromkeys(RESOURCES, 0)
    for player in people:
        hand = player["hand"]
        require(isinstance(hand, dict) and set(hand) == set(RESOURCES), "missing typed authoritative hand")
        require(all(type(n) is int and n >= 0 for n in hand.values()) and sum(hand.values()) == player["hand_size"],
                "invalid authoritative resource hand")
        for name, n in hand.items():
            totals[name] += n
    require(all(type(bank[name]) is int and 0 <= bank[name] <= 19 and bank[name] + totals[name] == 19
                for name in RESOURCES), "finite bank failed the 19-per-resource conservation check")
    return {"bank": bank, "hands_total": totals}


def native_worker_stats(rows, seats, game):
    """Bind each native worker's terminal receipt to its Java bridge session."""
    by_seat = {row["seat"]: row for row in rows}
    require(len(by_seat) == len(rows) == len(seats)
            and set(by_seat) == {seat["seat"] for seat in seats}, "missing or repeated native worker stats")
    for seat in seats:
        row = by_seat[seat["seat"]]
        require(row["game_id"] == game and type(row["seat"]) is int
                and row["fair"] is True and row["lost"] is False and row.get("lost_why") is None
                and type(row["decisions"]) is int and row["decisions"] == seat["decisions"]
                and type(row["searches"]) is int and 0 < row["searches"] <= row["decisions"]
                and type(row["iterations"]) is int and row["iterations"] == 256 * row["searches"]
                and all(type(row[key]) is int and row[key] == 0 for key in NATIVE_FAULTS),
                "native worker did not report healthy fair 256-visit search for its bridge session")
    return [{key: row[key] for key in ("seat", "decisions", "searches", "iterations")}
            for _, row in sorted(by_seat.items())]


def policy_receipts(result, log, opponent):
    seats = result["seats"]
    require(len(seats) == 4 and {seat["seat"] for seat in seats} == {0, 1, 2, 3},
            "missing or repeated terminal seat receipts")
    require(all(seat["fallbacks"] == 0 and not seat["failures"] for seat in seats),
            "bridge reported fallback or failures at terminal")
    if opponent in OSP_POLICIES:
        model, needs = OSP_POLICIES[opponent]
        require(all((seat["agent"], seat["needs"], seat["observe"]) == (model, needs, True)
                    and type(seat["decisions"]) is int and seat["decisions"] > 0 for seat in seats),
                "four active Open Seat handshakes did not identify the requested complete policy")
        require(all(type(seat[key]) is int and seat[key] >= 0 for seat in seats
                    for key in ("resyncs", "robot_decisions", "expired_trades")),
                "invalid Open Seat health counters")
        require(all(seat["resyncs"] == seat["expired_trades"] == 0 for seat in seats),
                "Open Seat reported a resynchronization or expired trade decision")
        # robot_decisions includes ordinary successful requests and forced singleton choices.
        health = [{key: seat[key] for key in ("seat", "decisions", "resyncs", "robot_decisions", "expired_trades")}
                  for seat in sorted(seats, key=lambda seat: seat["seat"])]
        return model, health

    policy, model = LEGACY_MODELS[opponent]
    roster = SEAT.findall(log)
    require(len(roster) == 4 and {int(seat) for seat, _, _ in roster} == {0, 1, 2, 3}
            and {(kind, identity) for _, kind, identity in roster} == {(policy, model)},
            "four per-seat receipts did not identify the requested complete policy")
    return model, None


def verify(records, log, opponent, native_logs=None):
    require(len(records) > 2 and records[0]["type"] == "before" and records[-1]["type"] == "after",
            "journal lacks complete start and terminal records")
    start, end = records[0], records[-1]
    game = start["game_id"]
    rules = start["ruleset"]
    require(start["players"] == 4 and rules["bank_shortage"] == "rulebook"
            and rules["player_trading"] == "rulebook" and rules.get("offer_limit") is None,
            "journal is outside the four-seat finite-bank unlimited-offer mode")
    require(all(row["game_id"] == game for row in records), "journal mixed different games")

    require(not re.search(r"Catan Agent .* fell back to JSettlers|\bOSP.*agent failed", log, re.IGNORECASE),
            "recorded policy worker fallback")

    final = [json.loads(line[line.index("{"):]) for line in log.splitlines()
             if line.startswith("{") and '"type":"osp-result"' in line]
    require(len(final) == 1 and final[0]["game_id"] == game, "missing independent terminal console result")
    final = final[0]
    win, vp = end["winner"], end["vp"]
    require(end["truncated"] is False and type(win) is int and win in range(4)
            and len(vp) == 4 and vp[win] >= rules.get("victory_points", 10)
            and final["winner"] == win and final["vp"] == vp and end["rounds"] == final["rounds"]
            and len(final["players"]) == len(set(final["players"])) == 4 and end["result"] == final["result"],
            "missing or inconsistent genuine terminal winner")
    model, osp_health = policy_receipts(final["result"], log, opponent)
    counts(start["state"])
    require(counts(end["state"]) == end["final_resource_totals"], "terminal public bank totals differ from truth")

    expected_steps = final["result"]["moves"]
    gap_record = final["gaps"]
    require(type(expected_steps) is int and expected_steps > 0 and len(records) == 2 * expected_steps + 2,
            "missing or extraneous decision and step receipts")
    require(type(gap_record) is int and gap_record == 0, f"recorder reported {gap_record} unexplained gaps")
    require(FORCED.search(log) is None, "referee forced an unattended action")
    actions = Counter()
    for index, (decision, step) in enumerate(zip(records[1:-1:2], records[2:-1:2], strict=True)):
        require(decision["type"] == "decide" and step["type"] == "step" and decision["n"] == step["n"] == index
                and decision["seat"] == step["seat"] and step["seat"] in range(4),
                "missing, out of order or mismatched decision and step receipts")
        counts(decision["state"])
        actions[step["action"][0]] += 1

    report = {"opponent": opponent, "model": model, "seats": 4, "winner": win, "vp": vp,
              "rounds": final["rounds"], "decision_steps": expected_steps, "checked_bank_states": expected_steps + 2,
              "unexplained_record_gaps": gap_record, "forced_actions": 0, "actions": dict(actions), "fallbacks": 0,
              "terminal_resource_totals": end["final_resource_totals"]}
    if osp_health is not None:
        report["osp_health"] = osp_health
    if native_logs is not None:
        expected = {f"{game}-{player}.log": seat for seat, player in enumerate(final["players"])}
        require(set(native_logs) == set(expected), "missing or unexpected native worker logs")
        rows = []
        for name, seat in expected.items():
            worker = [json.loads(line) for line in native_logs[name].splitlines()
                      if line.startswith("{") and re.search(r'"type"\s*:\s*"stats"', line)]
            require(len(worker) == 1 and worker[0]["seat"] == seat, "native worker log differs from terminal roster")
            rows.extend(worker)
        report["native_workers"] = native_worker_stats(rows, final["result"]["seats"], game)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opponent", choices=tuple(LEGACY_MODELS) + tuple(OSP_POLICIES))
    parser.add_argument("journal", type=Path)
    parser.add_argument("console", type=Path)
    parser.add_argument("--native-worker-logs", type=Path, nargs="+",
                        help="also check the matching native worker terminal receipts")
    args = parser.parse_args()
    records = [json.loads(line) for line in args.journal.read_text().splitlines()]
    paths = args.native_worker_logs
    logs = {path.name: path.read_text() for path in paths} if paths else None
    require(paths is None or len(paths) == len(logs), "duplicate native worker log names")
    report = verify(records, args.console.read_text(), args.opponent, logs)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
