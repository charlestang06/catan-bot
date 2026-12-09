"""Audit V11, V12, or V13 ordinary decisions on a seeded Colonist browser replay.

Run with the released evaluator's Python environment and model assets. The
original recorded action advances the reconstructed local game, and the
policy's suggested action is reported.
"""

import argparse
import hashlib
import json
from dataclasses import asdict
from math import isclose
from pathlib import Path

CARD_MOVES = {"PLAY_ROAD_BUILDING", "PLAY_YEAR_OF_PLENTY"}
TRADE_MOVES = {"OFFER_TRADE", "ACCEPT_TRADE", "REJECT_TRADE", "COUNTER_TRADE", "FINALIZE_TRADE"}
V11_POLICIES = ("v11", "v11-posterior-counters", "v11-stock")
NATIVE_POLICIES = ("v12", "v13")


class _ReleaseMovePolicy:
    """Convert a referee-bound release policy to the common move interface."""

    def __init__(self, policy, native=None):
        self.policy = policy
        self.native = native

    def act(self, observed):
        from catan_bot.adapters.observation_io import observation_to_dict
        from catan_bot.contracts import Action
        from colonist_rl.adapters.observation_io import view_from_dict

        view = view_from_dict(observation_to_dict(observed))
        if (
            self.native is not None
            and view.legal_actions != self.native.table.env.observe().legal_actions
        ):
            # Open Seat builds its ordinary menu from the referee's playable actions.
            # Send the same subset the Colonist seat adapter offered to the policy.
            menu = [
                (wire, action)
                for wire, action in self.native._menu()
                if action in view.legal_actions
            ]
            if {action for _, action in menu} != set(view.legal_actions):
                raise ValueError("native worker cannot encode the Colonist move menu")
            chosen = self.native.table.ask(self.native.seat, [wire for wire, _ in menu])
            reply = next(action for wire, action in menu if wire == chosen)
        else:
            reply = self.policy.act(view)
        return Action(**asdict(reply))


def _observation(view, declarations):
    from colonist_rl.adapters.observation_io import observation_to_dict

    encoded = observation_to_dict(view)
    for event in encoded["observation"]["events"]:
        declaration = declarations.get((event["sequence"], event["actor"]))
        if event["kind"] == "PLAY_MONOPOLY" and event["resource"] is None and declaration:
            # The browser fixture includes the declared resource with the receipt.
            event["resource"] = declaration
    return encoded


def _match_observations(actual, recorded):
    # Historical evaluators can sum the same distribution in different orders.
    # Compare only derived floating summaries with a numerical tolerance.
    observed_beliefs = actual["observation"].get("beliefs", ())
    saved_beliefs = recorded["observation"].get("beliefs", ())
    if len(observed_beliefs) == len(saved_beliefs):
        for observed, saved in zip(observed_beliefs, saved_beliefs, strict=True):
            for field in ("expected", "variance"):
                if len(observed[field]) == len(saved[field]) and all(
                    isclose(a, b, rel_tol=0, abs_tol=1e-10)
                    for a, b in zip(observed[field], saved[field], strict=True)
                ):
                    observed[field] = saved[field]
    return actual == recorded


def _drive(game, replay, *, reviewed=(), seats=None, table=None):
    from catan_bot.adapters.colonist.seat import move_request

    choices = []
    declarations = {}
    for decision, row in enumerate(replay["actions"], 1):
        view = game.observe()
        actual = _observation(view, declarations)
        recorded = row["observation"]
        if recorded["observation"].get("bank") is not None:
            # The browser fixture can show the bank even when the historic
            # referee's observation omits it. Check it against the live ledger.
            actual["observation"]["bank"] = list(game.game.state.resource_freqdeck)
        if (
            row["decision"] != decision
            or row["resolution"] != "committed"
            or row["seat"] != view.player_id
            or view.context.actor != view.player_id
            or not _match_observations(actual, recorded)
        ):
            raise ValueError(
                f"decision {decision}: recorded observation differs from the seeded game"
            )
        index = row["action_index"]
        if type(index) is not int or not 0 <= index < len(view.legal_actions):
            raise ValueError(f"decision {decision}: recorded action index is outside the menu")
        if recorded["observation"]["legal_actions"][index] != row["action"]:
            raise ValueError(f"decision {decision}: recorded action does not match its menu index")
        action = view.legal_actions[index]
        if action.kind in TRADE_MOVES:
            raise ValueError(f"decision {decision}: a player-trade transcript is required")
        if decision in reviewed:
            chosen = seats[view.player_id].handle(move_request(recorded, decision))["action_index"]
            reply = view.legal_actions[chosen]
            choices.append(
                {
                    "decision": decision,
                    "seat": view.player_id,
                    "action_index": chosen,
                    "action": asdict(reply),
                    "matches_recorded_action": reply == action,
                }
            )

        before = table.state() if table is not None else None
        game.step(action)
        if table is not None:
            table.ordinary_step(before, action)
        if action.kind == "PLAY_MONOPOLY":
            declarations[(game.version, view.player_id)] = action.resource
        after = _observation(game.observe(view.player_id), declarations)
        events = [
            event
            for event in after["observation"]["events"]
            if event["sequence"] > view.context.version
        ]
        outcome = f"Winner: seat {game.winner}" if game.winner is not None else "Playing"
        if (
            game.version != row["after_version"]
            or events != row["events"]
            or outcome != row["status"]
        ):
            raise ValueError(f"decision {decision}: recorded outcome differs from the seeded game")
    if replay["outcome"] != outcome:
        raise ValueError("replay outcome differs from the seeded game")
    return choices


def _drive_native(game, data, reviewed, actor_ids, seed, policy):
    from catan_bot.adapters.colonist.seat import BotSeat
    from colonist_rl.adapters.compact256 import CompactTable

    table = CompactTable(game, seed)
    try:
        workers = {seat: table.seat(seat) for seat in sorted(actor_ids)}
        policies = workers
        if policy == "v13":
            from colonist_rl.adapters.native_singleton_buyer import NativeSingletonBuyer

            policies = {seat: NativeSingletonBuyer(worker) for seat, worker in workers.items()}
        seats = {
            seat: BotSeat(seat, _ReleaseMovePolicy(policy, workers[seat]))
            for seat, policy in policies.items()
        }
        choices = _drive(game, data, reviewed=reviewed, seats=seats, table=table)
    except table.osp.AgentFailure as error:
        raise RuntimeError(str(error)) from error
    finally:
        receipts = table.close(game.winner)
    if set(receipts) != {str(seat) for seat in seats} or any(
        receipt.get("fair") is not True or receipt.get("lost") is not False
        for receipt in receipts.values()
    ):
        raise ValueError("missing an intact fair worker receipt for a reviewed seat")
    return choices, receipts


def _v11_policy(policy):
    from colonist_rl.dynamic_play import dynamic_v9_player, dynamic_v11_player

    player = dynamic_v9_player("v11") if policy == "v11-stock" else dynamic_v11_player()
    return _ReleaseMovePolicy(player)


def replay(path, *, policy, seed, decisions, limit):
    from catan_bot.adapters.colonist.seat import BotSeat
    from catan_bot.adapters.colonist.trace_actions import review_choices
    from colonist_rl.simulator import FourPlayerGame

    if policy not in (*V11_POLICIES, *NATIVE_POLICIES):
        raise ValueError(f"unsupported replay policy {policy!r}")
    native = policy in NATIVE_POLICIES
    raw = path.read_bytes()
    data = json.loads(raw)
    formats = ("catan-bot.browser-actions",)
    if not native and seed is None:
        formats += ("catan-bot.referee-actions",)
    if not isinstance(data, dict) or (
        data.get("format") not in formats
        or data.get("version") != 1
        or not isinstance(data.get("actions"), list)
        or not data["actions"]
    ):
        raise ValueError("expected an action export supported by the selected replay mode")

    rows = data["actions"]

    reviewed = (
        set(decisions)
        if decisions
        else {
            row["decision"]
            for row in rows
            if not native
            or row["action"]["kind"] in CARD_MOVES
            or row["observation"]["observation"]["context"]["free_roads"] > 0
        }
    )
    if not reviewed or min(reviewed) < 1 or max(reviewed) > len(rows):
        raise ValueError("select at least one recorded decision number within the replay")
    if limit is not None:
        reviewed = set(sorted(reviewed)[:limit])
    if seed is None:
        if native:
            raise ValueError("native review requires the recorded referee seed")
        return {
            "policy": policy,
            "replay_sha256": hashlib.sha256(raw).hexdigest(),
            "recorded_decisions": len(rows),
            "choices": list(
                review_choices(rows, lambda _seat: _v11_policy(policy), selected=reviewed)
            ),
        }
    if native and any(
        rows[number - 1]["action"]["kind"] == "DISCARD_RESOURCE" for number in reviewed
    ):
        raise ValueError("native decision review requires a complete discard basket")

    game = FourPlayerGame(max_steps=len(rows) + 1)
    game.reset(seed)
    _drive(game, data)
    game.reset(seed)
    actor_ids = {rows[number - 1]["seat"] for number in reviewed}
    if native:
        choices, receipts = _drive_native(game, data, reviewed, actor_ids, seed, policy)
    else:
        seats = {seat: BotSeat(seat, _v11_policy(policy)) for seat in sorted(actor_ids)}
        choices = _drive(game, data, reviewed=reviewed, seats=seats)
        receipts = {}
    return {
        "policy": policy,
        "seed": seed,
        "replay_sha256": hashlib.sha256(raw).hexdigest(),
        "factual_steps": len(rows),
        "factual_winner": game.winner,
        "unqueried_decisions": len(rows) - len(choices),
        "recorded_discard_cards": sum(row["action"]["kind"] == "DISCARD_RESOURCE" for row in rows),
        "choices": choices,
        "worker_receipts": receipts,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path)
    parser.add_argument("--policy", required=True, choices=(*V11_POLICIES, *NATIVE_POLICIES))
    parser.add_argument("--seed", type=int)
    parser.add_argument(
        "--decision",
        type=int,
        nargs="+",
        help="decisions to review (default: all for V11, development card cases for V12/V13)",
    )
    parser.add_argument("--limit", type=int, help="maximum number of decisions to ask the worker")
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    try:
        result = replay(
            args.replay,
            policy=args.policy,
            seed=args.seed,
            decisions=args.decision,
            limit=args.limit,
        )
    except ImportError as error:
        parser.error(f"use the released evaluator's Python environment and PYTHONPATH: {error}")
    except (OSError, ValueError, TypeError, RuntimeError, KeyError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
