"""Run the actual installed v8 policies and verify every price against the upstream scorer."""

import gzip
import hashlib
import json
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from types import ModuleType

from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.goal_trade import propose_goal_trade
from colonist_rl.planner.learned_trade import LearnedTradePlanner
from colonist_rl.planner.road_building_finish import find_road_building_finish
from colonist_rl.race_action_effects import _key
from colonist_rl.trades import validate_trade_offer
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape, new_match
from tools.opening_opponent_pool import DraftOpponent

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
DOMAIN = 982617
PATH = "src/colonist_rl/planner/learned_trade.py"
UPSTREAM = "a691c401"


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def original_proposer():
    source = subprocess.check_output(["git", "show", f"{UPSTREAM}:{PATH}"], cwd=ROOT)
    assert digest(source) == "87d87788d5ea2f4e05bd8799db41b3cfe2f30af2c7273617b14f899bef7e1b48"
    module = ModuleType("colonist_rl.planner.upstream_learned_price")
    sys.modules[module.__name__] = module
    exec(compile(source, f"{UPSTREAM}:{PATH}", "exec"), module.__dict__)  # noqa: S102
    return module.LearnedTradePlanner.propose


ORIGINAL_PROPOSE = original_proposer()


class Specialist(DraftOpponent):
    propose = staticmethod(propose_goal_trade)

    def __init__(self, role, chance):
        super().__init__(role)
        self.chance = chance
        self.replies = Counter()
        self.responder = HeuristicPolicy()

    def act(self, view):
        if view.context.offer is None:
            return super().act(view)
        key = view.context.turn_number, view.player_id
        self.responder.rng.seed(_key(self.chance, 3, *key, self.replies[key]))
        self.replies[key] += 1
        return self.responder.act(view)


class PriceAudit:
    def __init__(self, learned):
        self.learned = learned
        self.policy = LearnedTradePlanner() if learned else PlannerPolicy()
        assert self.policy.identity == "public-planner-v8"
        self.windows = []
        self.protected = Counter()

    def propose(self, view):
        offer = self.policy.propose(view)
        self.windows.append(view.context.turn_number)
        if self.learned:
            upstream = ORIGINAL_PROPOSE(self.policy, view)
            if upstream != offer:
                assert offer is None and upstream is not None and find_road_building_finish(view)
                self.protected["v8_road_finish_veto"] += 1
            if offer is not None and offer.offer_id.startswith("choice-"):
                assert PlannerPolicy.propose(self.policy, view) is None
                self.protected["fallback_sent"] += 1
        return offer


def play(index, learned):
    board = DOMAIN * 1000 + index
    seat = index // 2 % 4
    roles = ["v7"] * 3 if not board % 2 else ["v7", "ore_wheat_sheep", "port"]
    shift = (board + seat) % 3
    chance = _key(board, DOMAIN, seat)
    driver = new_match(board, seat, "heuristics")
    assert driver.planner_trade_timing == "single"
    for offset, role in enumerate(roles[shift:] + roles[:shift], 1):
        driver.policies[(seat + offset) % 4] = (
            PlannerPolicy(road_building_finish=False) if role == "v7" else Specialist(role, chance)
        )
    tape = ChanceTape(chance, driver, reuse_observations=True)
    deck = digest(encoded(driver.env.game.state.development_listdeck))
    audit = PriceAudit(learned)
    trace = hashlib.sha256()
    fallback_accepted = 0
    for _ in range(5000):
        before = driver.view
        driver.maybe_offer(focal_policy=audit)
        view = driver.view
        if view.context.version != before.context.version:
            offer = view.context.offer
            assert validate_trade_offer(offer, before, before.context)
            assert view.player_id == offer.recipient
            trace.update(encoded(("offer", asdict(offer))))
        action = audit.policy.act(view) if view.player_id == seat else driver.opponent_action()
        assert any(action is legal for legal in view.legal_actions)
        if view.context.offer is not None:
            offer = view.context.offer
            assert action.offer_id == offer.offer_id
            if (
                offer.proposer == seat
                and offer.offer_id.startswith("choice-")
                and action.kind == "ACCEPT_TRADE"
            ):
                fallback_accepted += 1
        trace.update(encoded((view.context.version, view.player_id, asdict(action))))
        result = tape.step(driver, view, action)
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated
            points = [driver.env.observe(p).own_victory_points for p in range(4)]
            assert points == list(driver.env._actual_vp()) and points[result.winner] >= 10
            assert len(set(audit.windows)) == len(audit.windows)
            return {
                "winner": result.winner,
                "points": points,
                "deck": deck,
                "rolls": tape.rolls,
                "trace": trace.hexdigest(),
                "sent": driver.focal_offers,
                "accepted": driver.focal_offers_accepted,
                "windows": len(audit.windows),
                "fallback_accepted": fallback_accepted,
                **audit.protected,
            }
    raise AssertionError("unresolved game")


def pair(index):
    control, learned = play(index, False), play(index, True)
    assert control["deck"] == learned["deck"]
    assert all(a == b for a, b in zip(control["rolls"], learned["rolls"]))
    return {
        "board": DOMAIN * 1000 + index,
        "seat": index // 2 % 4,
        "field": ("peer", "mixed")[index % 2],
        "protected": control,
        "learned": learned,
    }


def main():
    engine = verify_engine_installation()
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(2, initializer=_configure_worker) as pool,
    ):
        rows = list(pool.map(pair, range(32)))
    raw = b"".join(encoded(row) + b"\n" for row in rows)
    (HERE / "games.jsonl.gz").write_bytes(gzip.compress(raw, mtime=0))
    groups = {}
    for field in ("peer", "mixed", "all"):
        matches = [r for r in rows if field in ("all", r["field"])]
        groups[field] = {"pairs": len(matches)}
        for arm in ("protected", "learned"):
            groups[field][arm] = {"wins": sum(r[arm]["winner"] == r["seat"] for r in matches)} | {
                k: sum(r[arm].get(k, 0) for r in matches)
                for k in (
                    "sent",
                    "accepted",
                    "windows",
                    "fallback_sent",
                    "fallback_accepted",
                    "v8_road_finish_veto",
                )
            }
        for a, b, metric in (("learned", "protected", "gained"), ("protected", "learned", "lost")):
            groups[field][metric] = sum(
                r[a]["winner"] == r["seat"] != r[b]["winner"] for r in matches
            )
    paths = [
        Path(__file__),
        HERE / "PROTOCOL.md",
        ROOT / PATH,
        ROOT / "src/colonist_rl/planner/policy.py",
    ]
    report = {
        "engine": engine,
        "groups": groups,
        "journal_sha256": digest(raw),
        "sha256": {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in paths},
    }
    (HERE / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(groups))


if __name__ == "__main__":
    main()
