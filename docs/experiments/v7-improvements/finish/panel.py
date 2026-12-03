"""Compare the production card finisher to frozen v7 on matched native games."""

import gzip
import hashlib
import importlib.util
import json
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

import colonist_rl.planner.policy as frozen
from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape, new_match

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PRODUCTION = ROOT / "src/colonist_rl/planner"
FIXTURES = ROOT / "tests/fixtures/road-building-finishes.json.gz"
RELEASE = "8a9f10fbd635aa72d89a89231f3248aa4b426527"
FRESH = [(932740000 + i, i % 4, ("hybrid", "peer", "mixed")[i % 3], 932740) for i in range(96)]
HISTORICAL = [
    (917673001, 0, "hybrid", 917673),
    (917673003, 3, "peer", 917673),
]


def load_production(name, filename):
    spec = importlib.util.spec_from_file_location(
        "colonist_rl.planner." + name, PRODUCTION / filename
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


card = load_production("road_building_finish", "road_building_finish.py")
candidate = load_production("candidate_policy", "policy.py")


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def play(key, use_v8):
    board, seat, field, domain = key
    driver = new_match(board, seat, "heuristics" if field == "peer" else field)
    if field == "peer":
        driver.policies = {p: frozen.PlannerPolicy(funding=False) for p in driver.policies}
    policy = candidate.PlannerPolicy() if use_v8 else frozen.PlannerPolicy()
    assert policy.identity == ("public-planner-v8" if use_v8 else "public-planner-v7")
    tape = ChanceTape(_key(board, domain, seat), driver, reuse_observations=True)
    deck_hash = digest(encoded(driver.env.game.state.development_listdeck))
    trace = hashlib.sha256()
    proofs, observations = [], []
    card_menus = 0
    for _ in range(5000):
        version = driver.view.context.version
        driver.maybe_offer(focal_policy=policy)
        view = driver.view
        if version != view.context.version:
            trace.update(encoded(("offer", version, asdict(view.context.offer))))
        action = policy.act(view) if view.player_id == seat else driver.opponent_action()
        assert any(action is legal for legal in view.legal_actions)
        if view.player_id == seat and view.own_victory_points >= 7:
            available = any(a.kind == "PLAY_ROAD_BUILDING" for a in view.legal_actions)
            card_menus += available
            if available and (route := card.find_road_building_finish(view)):
                proofs.append(
                    {
                        "turn": view.context.turn_number,
                        "version": view.context.version,
                        "route": [[a.kind, a.target] for a in route],
                        "choice": [action.kind, action.target],
                    }
                )
                if key in HISTORICAL and use_v8:
                    observations.append(observation_to_dict(view))
        trace.update(encoded((view.context.version, view.player_id, asdict(action))))
        result = tape.step(driver, view, action)
        if result.truncated or result.terminated:
            assert result.terminated and not result.truncated
            points = [driver.env.observe(p).own_victory_points for p in range(4)]
            assert points == list(driver.env._actual_vp()) and points[result.winner] >= 10
            turn = view.context.turn_number
            if use_v8:
                assert all(proof["turn"] == turn and result.winner == seat for proof in proofs)
            return {
                "winner": result.winner,
                "turn": turn,
                "points": points,
                "deck_sha256": deck_hash,
                "trace_sha256": trace.hexdigest(),
                "rolls": tape.rolls,
                "focal_offers": driver.focal_offers,
                "card_menus_7_to_9": card_menus,
                "proofs": proofs,
            }, observations
    raise AssertionError("match step budget exhausted")


def pair(key):
    control, _ = play(key, False)
    revised, observations = play(key, True)
    assert revised["deck_sha256"] == control["deck_sha256"]
    baseline_dice = dict(control["rolls"])
    assert all(baseline_dice.get(turn, roll) == roll for turn, roll in revised["rolls"])
    return {"key": key, "v7": control, "v8": revised}, observations


def main():
    path = "src/colonist_rl/planner/policy.py"
    expected = subprocess.check_output(["git", "show", f"{RELEASE}:{path}"], cwd=ROOT)
    assert expected == Path(frozen.__file__).read_bytes(), "set PYTHONPATH to the clean v7 release"
    engine = verify_engine_installation()
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(2, initializer=_configure_worker) as pool,
    ):
        cases = list(pool.map(pair, HISTORICAL))
        fixtures = []
        for (row, views), (turn, end, edges) in zip(
            cases, ((78, 82, (6, 7)), (81, 89, (35, 36))), strict=True
        ):
            assert row["v8"]["turn"] == turn and row["v7"]["turn"] == end
            assert row["v8"]["winner"] == row["v7"]["winner"] == row["key"][1]
            (proof,) = row["v8"]["proofs"]
            assert [target for _, target in proof["route"][1:]] == list(edges)
            (public,) = views
            fixtures.append({"key": row["key"], "sha256": digest(encoded(public)), "view": public})
        FIXTURES.write_bytes(gzip.compress(encoded(fixtures), mtime=0))
        records = []
        for i, (row, _) in enumerate(pool.map(pair, FRESH), 1):
            records.append(row)
            if i % 12 == 0:
                print(f"Finished {i} of {len(FRESH)} fresh pairs", flush=True)
    raw = b"".join(encoded(row) + b"\n" for row in records)
    (HERE / "games.jsonl.gz").write_bytes(gzip.compress(raw, mtime=0))
    groups = {}
    for field in ("hybrid", "peer", "mixed", "all"):
        rows = [r for r in records if field == "all" or r["key"][2] == field]
        counts = Counter()
        for r in rows:
            seat, v7, v8 = r["key"][1], r["v7"], r["v8"]
            counts.update(
                {
                    "pairs": 1,
                    "v7_wins": v7["winner"] == seat,
                    "v8_wins": v8["winner"] == seat,
                    "changed_winner": v7["winner"] != v8["winner"],
                    "changed_trace": v7["trace_sha256"] != v8["trace_sha256"],
                    "v8_roots_with_proof": len(v8["proofs"]),
                    "v8_games_with_proof": bool(v8["proofs"]),
                    "v8_card_menus_7_to_9": v8["card_menus_7_to_9"],
                    "earlier_win": v8["winner"] == v7["winner"] == seat and v8["turn"] < v7["turn"],
                }
            )
        groups[field] = counts
    paths = [
        HERE / "PROTOCOL.md",
        Path(__file__),
        PRODUCTION / "road_building_finish.py",
        PRODUCTION / "policy.py",
        FIXTURES,
    ]
    report = {
        "release_commit": RELEASE,
        "release_policy_sha256": digest(expected),
        "engine": engine,
        "files": {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in paths},
        "fresh_journal_sha256": digest(raw),
        "groups": groups,
        "historical": [r for r, _ in cases],
        "fixture_view_sha256": [f["sha256"] for f in fixtures],
    }
    (HERE / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(groups))


if __name__ == "__main__":
    main()
