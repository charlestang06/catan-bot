"""Run the v7 destination planner against the retained v6 on paired four-player boards."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import random
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from itertools import product
from pathlib import Path

import numpy as np

from colonist_rl.contracts import RESOURCES, Road
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.road_continuation import _distances
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape, new_match
from tools.turn_win_study import _action

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "docs/experiments/destination-policy-promotion-2026-12-03"
PROTOCOL_SHA256 = "593ffe34cc04016052ebceaf1dcedc7edb54a596c1121aa61a28c8502001d55e"
BOARDS = range(846105000, 846105016)
TABLES = ("hybrid", "peer")
DOMAIN = 846105
KEYS = tuple(product(BOARDS, range(4), TABLES))


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sources():
    paths = {Path(__file__).resolve(), DIR / "protocol.md", ROOT / "uv.lock"}
    for mod in sys.modules.values():
        filename = getattr(mod, "__file__", None)
        if filename and filename.endswith(".py"):
            path = Path(filename).resolve()
            if any(path.is_relative_to(ROOT / d) for d in ("src", "tools")):
                paths.add(path)
    paths.update((ROOT / "src/colonist_rl/planner").rglob("*.py"))
    paths.update((ROOT / "src/colonist_rl").rglob("*.json"))
    return {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in sorted(paths)}


def pack(value):
    return {k: v for k, v in asdict(value).items() if v is not None and v != (0,) * 5}


def price_source(view, action):
    (give,) = (r for r, n in zip(RESOURCES, action.give, strict=True) if n)
    (received,) = (r for r, n in zip(RESOURCES, action.receive, strict=True) if n)
    paid = sum(action.give)
    owned = {b.vertex for b in view.buildings if b.owner == view.player_id}
    suppliers = {
        v
        for p in view.board.ports
        if p.resource in (None, give) and p.ratio <= paid
        for v in p.vertices
        if v in owned
    }
    if paid < 4 and not suppliers:
        raise ValueError("Discounted maritime trade has no supplying harbor")
    return {
        "give": give,
        "get": received,
        "rate": paid,
        "unique_site": next(iter(suppliers)) if paid < 4 and len(suppliers) == 1 else None,
    }


def observe_move(view, action, actor, before, prior_decision):
    """Keep observed pieces and read-only planner telemetry independent."""
    tracker = getattr(actor, "destination_plan", None)
    target = getattr(tracker, "target", None)
    decision = getattr(tracker, "last_decision", None)
    record = {
        "version": view.context.version,
        "turn": view.context.turn_number,
        "kind": action.kind,
        "action": action.target,
    }
    if action.kind == "BUILD_ROAD":
        record["phase"] = (
            "setup"
            if view.context.kind == "BUILD_INITIAL_ROAD"
            else "free"
            if view.context.free_roads
            else "paid"
        )
    elif action.kind == "BUILD_SETTLEMENT":
        record["phase"] = "setup" if view.context.kind == "BUILD_INITIAL_SETTLEMENT" else "paid"
    elif action.kind == "MARITIME_TRADE":
        record["exchange"] = price_source(view, action)
    if decision is not None and decision is not prior_decision and decision.selected is action:
        record.update(
            reason=decision.reason,
            source=decision.source,
            ordinary=decision.ordinary.target,
            ordinary_kind=decision.ordinary.kind,
            site=decision.target,
            route=list(decision.route),
        )
    elif target is not None:
        record["site"] = target
        if (
            record.get("phase") == "setup"
            and action.kind == "BUILD_ROAD"
            and len(tracker.route) == 1
        ):
            connector = tracker.route[0]
            first = view.board.edges[action.target]
            second = view.board.edges[connector]
            if target not in first and target in second and set(first).intersection(second):
                record.update(
                    route=[action.target, connector], source=tracker.source, reason="setup_route"
                )
    if before is not None and action.kind in {"BUILD_SETTLEMENT", "BUILD_ROAD"}:
        record["prior_site"] = before
    if before != target:
        record["plan_change"] = [before, target]
    site = record.get("site")
    if record.get("phase") in ("free", "paid") and action.kind == "BUILD_ROAD" and site is not None:
        old = _distances(view, view.roads, len(view.board.vertices)).get(site)
        roads = (*view.roads, Road(action.target, view.player_id))
        new = _distances(view, roads, len(view.board.vertices)).get(site)
        record["edges_to_site"] = [old, new]
    if (
        action.kind in {"BUILD_SETTLEMENT", "BUILD_ROAD", "BUILD_CITY", "MARITIME_TRADE"}
        or "plan_change" in record
        or ("ordinary_kind" in record and record["ordinary_kind"] != action.kind)
    ):
        return record
    return None


def play(key, arm):
    board, seat, table = key
    driver = new_match(board, seat, "heuristics" if table == "peer" else table)
    if table == "peer":
        driver.policies = {p: PlannerPolicy(funding=False) for p in driver.policies}
        if {p.identity for p in driver.policies.values()} != {"public-planner-v5"}:
            raise ValueError("Peer lineup identity changed")
    # This historical destination study used the protected trade price in both arms.
    actor = (
        PlannerPolicy(destination_planning=False)
        if arm == "v6"
        else PlannerPolicy(road_building_finish=False, learned_trades=False)
    )
    expected = "public-planner-v7" if arm == "v7" else "public-planner-v6"
    if actor.identity != expected or actor.trade_identity != "protected-pricing-v1":
        raise ValueError(f"Wrong actor in {arm}: {actor.identity}")
    seed = _key(board, DOMAIN, seat)
    tape = ChanceTape(seed, driver, reuse_observations=True)
    deck = digest(encode(driver.env.game.state.development_listdeck))
    trace = hashlib.sha256()
    moves = []
    public_actions = []
    for _ in range(5000):
        view = driver.view
        version = view.context.version
        driver.maybe_offer(focal_policy=actor)
        view = driver.view
        if view.context.version != version:
            offer = (version, view.context.turn_number, "offer", pack(view.context.offer))
            trace.update(encode(offer) + b"\n")
            public_actions.append(offer)
        if view.player_id == seat:
            state = getattr(actor, "destination_plan", None)
            before = getattr(state, "target", None)
            prior_decision = getattr(state, "last_decision", None)
            action = actor.act(view)
            record = observe_move(view, action, actor, before, prior_decision)
            if record is not None:
                moves.append(record)
        else:
            action = driver.opponent_action()
        played = (view.context.version, view.context.turn_number, view.player_id, pack(action))
        trace.update(encode(played) + b"\n")
        public_actions.append(played)
        result = tape.step(driver, view, _action(view, action))
        if result.truncated or result.terminated:
            break
    else:
        raise ValueError("Game exceeded the allowed number of decisions")
    scores = list(driver.env._actual_vp())
    if (
        result.truncated
        or not result.terminated
        or result.winner != driver.env.winner
        or not isinstance(result.winner, int)
        or min(scores) < 0
        or scores[result.winner] < 10
        or scores != [driver.env.observe(p).own_victory_points for p in range(4)]
    ):
        raise ValueError("Unverified game ending")
    for turn, observed in tape.rolls:
        rng = random.Random(_key(seed, 0, turn))
        if rng.randint(1, 6) + rng.randint(1, 6) != observed:
            raise ValueError("Dice do not match the scheduled turn key")
    return {
        "moves": moves,
        "winner": result.winner,
        "scores": scores,
        "rolls": [list(x) for x in tape.rolls],
        "trace_sha256": trace.hexdigest(),
        "deck_sha256": deck,
        "actions": public_actions,
        "offers_sent": driver.focal_offers,
        "offers_accepted": driver.focal_offers_accepted,
    }


def run_arm(job):
    key, arm = job
    result = play(key, arm)
    if key[0] == BOARDS.start and key[1] == 0 and play(key, arm) != result:
        raise ValueError("Independent first-board replay differs")
    return {"key": list(key), "game": result}


def write_journal(path, rows):
    raw = b"".join(encode(r) + b"\n" for r in rows)
    path.write_bytes(gzip.compress(raw, mtime=0))
    return digest(raw)


def execute(arm, out, workers):
    frozen = sources()
    if frozen[str((DIR / "protocol.md").relative_to(ROOT))] != PROTOCOL_SHA256:
        raise ValueError("Different protocol")
    out.mkdir(parents=True, exist_ok=True)
    snapshot = {
        "source": frozen,
        "engine": verify_engine_installation(),
        "protocol_sha256": PROTOCOL_SHA256,
        "boards": list(BOARDS),
        "tables": TABLES,
        "chance_domain": DOMAIN,
    }
    (out / f"{arm}-freeze.json").write_bytes(encode(snapshot) + b"\n")
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(workers, initializer=_configure_worker) as pool,
    ):
        rows = []
        for row in pool.map(run_arm, ((key, arm) for key in KEYS)):
            rows.append(row)
            if len(rows) % 32 == 0:
                print(f"{arm} finished {len(rows)} of {len(KEYS)}", flush=True)
    if [(tuple(r["key"])) for r in rows] != list(KEYS) or sources() != frozen:
        raise ValueError("Incomplete schedule or changed playing sources")
    journal = write_journal(out / f"{arm}.jsonl.gz", rows)
    (out / f"{arm}-receipt.json").write_text(
        json.dumps({**snapshot, "journal_sha256": journal}, indent=2) + "\n"
    )


def load_arm(path, arm):
    receipt = json.loads((path / f"{arm}-receipt.json").read_bytes())
    raw = gzip.decompress((path / f"{arm}.jsonl.gz").read_bytes())
    if digest(raw) != receipt["journal_sha256"] or receipt["protocol_sha256"] != PROTOCOL_SHA256:
        raise ValueError(f"Wrong game journal for {arm}")
    rows = list(map(json.loads, raw.splitlines()))
    if [tuple(r["key"]) for r in rows] != list(KEYS):
        raise ValueError(f"Wrong schedule for {arm}")
    return rows, receipt


def make_pair(original, control, candidate):
    key = tuple(candidate["key"])
    old, a, b = (r["game"] for r in (original, control, candidate))
    if not all(old[k] == a[k] for k in old.keys() - {"actions"}):
        raise ValueError(f"Retained v6 differs from pre-integration source on {key}")
    if a["deck_sha256"] != b["deck_sha256"] or any(x != y for x, y in zip(a["rolls"], b["rolls"])):
        raise ValueError(f"Paired initial deck or common rolls differ on {key}")
    aa, bb = a.pop("actions"), b.pop("actions")
    diff = next(((i, x, y) for i, (x, y) in enumerate(zip(aa, bb)) if x != y), None)
    if diff is None and (len(aa) != len(bb) or a["trace_sha256"] != b["trace_sha256"]):
        raise ValueError(f"Unexplained trace difference on {key}")
    first = None
    if diff is not None:
        i, x, y = diff
        if x[:2] != y[:2]:
            raise ValueError(f"Divergence outside shared state on {key}")
        if x[2] != key[1] and y[2] != key[1] and "offer" not in (x[2], y[2]):
            raise ValueError(f"Opponents diverged before the focal player's action on {key}")
        first = {"shared_events": i, "v6": x, "v7": y}
    return {
        "board": key[0],
        "seat": key[1],
        "table": key[2],
        "first_difference": first,
        "v6": a,
        "v7": b,
    }


def target_measures(game):
    nominations = {}
    paid_settlements = {}
    counts = Counter()
    reasons = Counter()
    last_road_site = None
    for e in game["moves"]:
        site = e.get("site")
        if e["kind"] == "BUILD_ROAD":
            phase = e["phase"]
            counts[f"{phase}_roads"] += 1
            last_road_site = None
            if site is not None and e.get("route") and e["route"][0] == e["action"]:
                nominations.setdefault(site, e["version"])
                counts[f"{phase}_roads_on_named_route"] += 1
                last_road_site = site
            if phase != "setup":
                before, after = e.get("edges_to_site", (None, None))
                if after is not None and before is not None and after < before:
                    counts[f"{phase}_roads_reduced_distance_to_named_site"] += 1
                reasons[e.get("reason", "no_plan_decision")] += 1
        elif e["kind"] == "BUILD_SETTLEMENT" and e["phase"] == "paid":
            paid_settlements[e["action"]] = e["version"]
            counts["paid_settlements"] += 1
            if e.get("prior_site") == e["action"]:
                counts["settled_current_target"] += 1
            if last_road_site == e["action"]:
                counts["settled_exact_target_of_last_road"] += 1
        elif e["kind"] == "END_TURN" and e.get("ordinary_kind") == "BUILD_ROAD":
            counts["passed_instead_of_paying_for_road"] += 1
        elif e["kind"] == "BUILD_CITY":
            counts["cities"] += 1
    realized = {v for v, at in nominations.items() if paid_settlements.get(v, -1) > at}
    counts["unique_targets_named_on_roads"] = len(nominations)
    counts["those_targets_later_settled"] = len(realized)
    counts["games_with_road_target"] = int(bool(nominations))
    counts["games_realizing_a_road_target"] = int(bool(realized))
    return counts, reasons


def score(rows):
    wins = Counter()
    by_board = Counter()
    telemetry = {"v6": Counter(), "v7": Counter()}
    reasons = Counter()
    openings = {"first": Counter(), "second": Counter()}
    differences = Counter()
    for row in rows:
        a, b, seat = row["v6"], row["v7"], row["seat"]
        aw, bw = a["winner"] == seat, b["winner"] == seat
        wins.update(
            {
                "assignments": 1,
                "v6_wins": aw,
                "v7_wins": bw,
                "gained": bw and not aw,
                "lost": aw and not bw,
                "v6_capped_vp": min(10, a["scores"][seat]),
                "v7_capped_vp": min(10, b["scores"][seat]),
            }
        )
        by_board[row["board"]] += int(bw) - int(aw)
        if d := row["first_difference"]:
            x, y = d["v6"][3], d["v7"][3]
            differences[f"{x.get('kind', 'offer')} to {y.get('kind', 'offer')}"] += 1
        for arm, totals in telemetry.items():
            counts, choices = target_measures(row[arm])
            totals.update(counts)
            if arm == "v7":
                reasons.update(choices)
        opening_roads = [
            e for e in b["moves"] if e.get("phase") == "setup" and e["kind"] == "BUILD_ROAD"
        ]
        for order, entry in zip(("first", "second"), opening_roads, strict=True):
            site = entry.get("site")
            if site is None or not entry.get("route") or entry["route"][0] != entry["action"]:
                continue
            figures = openings[order]
            figures["named_opening_sites"] += 1
            figures["chosen_road_follows_plan"] += bool(
                entry.get("route") and entry["route"][0] == entry["action"]
            )
            for arm in ("v6", "v7"):
                placed = [
                    e
                    for e in row[arm]["moves"]
                    if e["kind"] == "BUILD_SETTLEMENT" and e["action"] == site
                ]
                exchanges = [
                    e for e in row[arm]["moves"] if e.get("exchange", {}).get("unique_site") == site
                ]
                figures[arm + "_acquired_same_site"] += bool(placed)
                figures[arm + "_paid_settlement_same_site"] += any(
                    e["phase"] == "paid" for e in placed
                )
                figures[arm + "_games_used_unique_discount"] += bool(exchanges)
                figures[arm + "_unique_exchanges"] += len(exchanges)
    values = np.array([by_board[b] for b in BOARDS]) * (100 * len(BOARDS) / len(rows))
    samples = np.random.default_rng(DOMAIN).choice(values, (20000, len(values))).mean(axis=1)
    return {
        "wins": wins,
        "delta_pp": float(values.mean()),
        "board_bootstrap_95_pp": np.percentile(samples, [2.5, 97.5]).tolist(),
        "first_difference": differences,
        "road_and_site_counts": telemetry,
        "opening_targets_in_both_games": openings,
        "v7_nonsetup_road_reasons": reasons,
    }


def report(out, reference):
    old, original_source = load_arm(reference, "original")
    v6, v6_source = load_arm(out, "v6")
    v7, v7_source = load_arm(out, "v7")
    if v6_source["source"] != v7_source["source"] or not (
        original_source["engine"] == v6_source["engine"] == v7_source["engine"]
    ):
        raise ValueError("Different integrated source snapshots or engines")
    rows = [make_pair(o, a, b) for o, a, b in zip(old, v6, v7, strict=True)]
    games_sha = write_journal(out / "games.jsonl.gz", rows)
    result = {
        "all": score(rows),
        "by_lineup": {t: score([r for r in rows if r["table"] == t]) for t in TABLES},
        "protocol_sha256": PROTOCOL_SHA256,
        "journal_sha256": games_sha,
        "unmodified_v6_full_trace_matches": len(rows),
        "verified_die_totals": sum(len(r[arm]["rolls"]) for arm in ("v6", "v7") for r in rows),
        "source_manifest_sha256": digest(encode(v7_source["source"])),
        "original_journal_sha256": original_source["journal_sha256"],
    }
    (out / "summary.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    (out / "sources.json").write_text(
        json.dumps({"integrated": v7_source, "previous": original_source}, indent=2, sort_keys=True)
        + "\n"
    )
    print(json.dumps(result["all"], indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("original", "v6", "v7", "score"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--reference", type=Path, help="Materialized original v6 arm for the score command"
    )
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    args = parser.parse_args()
    if os.environ.get("PYTHONHASHSEED") != "0":
        parser.error("Set PYTHONHASHSEED=0")
    if args.mode == "score":
        if args.reference is None:
            parser.error("score requires --reference")
        report(args.out, args.reference)
    else:
        execute(args.mode, args.out, args.workers)


if __name__ == "__main__":
    main()
