"""Resumable V9 research panels using the production evaluation and market loop."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import platform
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import nullcontext
from importlib.metadata import distribution, version
from multiprocessing import get_context
from multiprocessing.util import Finalize
from pathlib import Path
from tempfile import NamedTemporaryFile

from .adapters.compact256_runtime import COMPACT256_NATIVE, COMPACT256_SELECTORS
from .adapters.compact256_warm import warm_compact256
from .dynamic_counteroffers import COUNTEROFFER_RULES
from .neural_policy_id import POLICY_ID
from .v13_1 import PANEL_POLICIES

PUBLIC_COUNTER_TABLE = {
    "market_rules": COUNTEROFFER_RULES,
    "clockwise_trade_replies": True,
    "public_counter_terms": True,
    "public_bank_and_discards": True,
}


def digest(value):
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()).hexdigest()


def identity():
    from .engine_identity import verify_engine_installation

    root = Path(__file__).resolve().parent
    files = {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*")) if p.suffix in {".py", ".json", ".pt", ".npz"}
    }
    project = root.parents[1] / "pyproject.toml"
    if project.is_file() and root.parent.name == "src":
        files["pyproject.toml"] = hashlib.sha256(project.read_bytes()).hexdigest()
    else:
        metadata = distribution("catan-bot").read_text("METADATA")
        if metadata is None:
            raise ValueError("The installed catan-bot distribution is missing its METADATA")
        files["package_metadata"] = hashlib.sha256(metadata.encode()).hexdigest()
    seed = os.environ.get("PYTHONHASHSEED", "")
    if not seed.isdecimal() or not 0 <= int(seed) < 2**32:
        raise ValueError("start Python with a fixed numeric PYTHONHASHSEED")
    return {
        "source": digest(files), "engine": verify_engine_installation(),
        "python": sys.version, "platform": platform.platform(),
        "packages": {p: version(p) for p in ("numpy", "torch")},
        "hash_seed": seed, "hash_probe": hash("v9-research-v1"),
    }


def _lineup_identity(players):
    from .adapters.catanrl_v2 import CATANRL_V2
    from .adapters.catanrl_v2 import identity as catanrl_identity
    from .adapters.compact256_runtime import compact_identity
    from .adapters.lanzenbrecher import LANZENBRECHER
    from .adapters.lanzenbrecher import identity as lanzen_identity
    from .adapters.v89w import V89W
    from .adapters.v89w import identity as v89w_identity

    runtime = identity()
    if CATANRL_V2 in players:
        runtime[CATANRL_V2] = catanrl_identity()
    if V89W in players:
        runtime[V89W] = v89w_identity()
    if LANZENBRECHER in players:
        runtime[LANZENBRECHER] = lanzen_identity()
    if any(name in COMPACT256_SELECTORS for name in players):
        runtime[COMPACT256_NATIVE] = compact_identity()
    if any(name in PANEL_POLICIES for name in players):
        from .v13_1.panel import runtime_identity

        runtime["colonist_live"] = runtime_identity()
    return runtime


def _neural_identity():
    from .neural_policy import policy_identity
    from .neural_policy.prior import prior_identity

    return {"policy": policy_identity(), "ordinary_prior": prior_identity()}


def validate(spec):
    from .adapters.catanatron_players import CATANATRON_PLAYERS
    from .adapters.catanrl_v2 import CATANRL_V2
    from .adapters.lanzenbrecher import LANZENBRECHER
    from .adapters.v89w import V89W
    from .planner.v9_presets import HUMAN_PROXY, V9_PLAYERS

    required = {"version", "hypothesis", "role", "boards", "arms", "reference",
                "opponent_lineup", "max_game_steps"}
    optional = {"forecast", *PUBLIC_COUNTER_TABLE}
    if (not isinstance(spec, dict) or set(spec) - optional != required
            or type(spec["version"]) is not int or spec["version"] != 1):
        raise ValueError("expected a version 1 research manifest with exact documented fields")
    if not isinstance(spec["hypothesis"], str) or not spec["hypothesis"].strip():
        raise ValueError("a hypothesis is required")
    if spec["role"] not in {"smoke", "development", "confirmation"}:
        raise ValueError("unknown research role")
    boards = spec["boards"]
    if (not isinstance(boards, list) or not boards
            or any(type(b) is not int or b < 0 for b in boards)
            or len(set(boards)) != len(boards)):
        raise ValueError("boards must be unique nonnegative integers")
    arms = spec["arms"]
    supported = {*V9_PLAYERS, *COMPACT256_SELECTORS, "planner", "heuristic", "greedy_no_trade"}
    if (not isinstance(arms, dict) or len(arms) < 2
            or any(not isinstance(n, str) or not n or not isinstance(p, str)
                   or (p not in supported and p not in PANEL_POLICIES and p != POLICY_ID) for n, p in arms.items())
            or spec["reference"] not in arms):
        raise ValueError("declare at least two named supported arms and a reference")
    supported_opponents = (supported - {"planner"}) | {HUMAN_PROXY, LANZENBRECHER, CATANRL_V2, V89W, *CATANATRON_PLAYERS}
    lineup = spec["opponent_lineup"]
    if (not isinstance(lineup, list) or len(lineup) != 3
            or any(not isinstance(p, str) or p not in supported_opponents for p in lineup)):
        raise ValueError("declare three supported opponents")
    public_counter_market = set(PUBLIC_COUNTER_TABLE).intersection(spec)
    uses_compact = any(name in COMPACT256_SELECTORS or name in PANEL_POLICIES for name in (*arms.values(), *lineup))
    if (public_counter_market or uses_compact) and (
        spec.get("market_rules") != COUNTEROFFER_RULES
        or any(spec.get(k) is not True for k in PUBLIC_COUNTER_TABLE if k != "market_rules")
    ):
        raise ValueError("V12 panels require all four documented public counteroffer-table fields")
    if public_counter_market and LANZENBRECHER in lineup:
        raise ValueError("the legacy Lanzenbrecher bridge does not support the public counteroffer table")
    if type(spec["max_game_steps"]) is not int or spec["max_game_steps"] < 1:
        raise ValueError("max_game_steps must be positive")
    if "forecast" in spec:
        config = spec["forecast"]
        if (not isinstance(config, dict) or set(config) != {"stride"}
                or type(config["stride"]) is not int or config["stride"] < 1):
            raise ValueError("forecast requires a positive integer stride")
    return spec


def read(path):
    packet = json.loads(path.read_text())
    if packet["sha256"] != digest(packet["payload"]):
        raise ValueError(f"artifact digest mismatch: {path}")
    return packet["payload"]


def publish(path, payload, *, reuse_block=False):
    """Publish once; concurrent writers must agree exactly."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps({"payload": payload, "sha256": digest(payload)}, sort_keys=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data.encode())
        stream.flush()
        os.fsync(stream.fileno())
    try:
        try:
            os.link(temporary, path)
        except FileExistsError:
            existing = read(path)
            if reuse_block:
                check_block(existing, payload["binding"])
                payload = existing
            elif existing != payload:
                raise ValueError(f"conflicting frozen artifact: {path}") from None
    finally:
        temporary.unlink(missing_ok=True)
    return payload


def _init_worker():
    scope = warm_compact256()
    scope.__enter__()
    Finalize(None, scope.__exit__, args=(None, None, None), exitpriority=1)


def _worker(task):
    import torch

    from .evaluation import evaluate_blocks

    key, binding = task
    players = [*binding["opponents"], binding["policy"]]
    if "colonist_live" in binding["identity"]:
        players.append(PANEL_POLICIES[0])
    if COMPACT256_NATIVE in binding["identity"]:
        players.append(COMPACT256_NATIVE)
    if _lineup_identity(players) != binding["identity"]:
        raise ValueError("worker runtime/source differs from frozen panel")
    neural = binding["policy"] == POLICY_ID
    if neural and _neural_identity() != binding.get("neural_policy"):
        raise ValueError("neural assets or ordinary prior differ from the frozen panel")
    torch.set_num_threads(1)
    rows = []
    collection = nullcontext(None)
    if "forecast" in binding:
        from .hand_forecast_collect import collect_forecasts

        collection = collect_forecasts(binding["forecast"])
    with collection as tapes:
        evaluate_blocks(
            board_seeds=[binding["board"]], candidate=binding["policy"],
            opponent_lineup=binding["opponents"], max_game_steps=binding["max_game_steps"],
            corrected_topology=True, on_game_end=rows.append,
            **({"public_counter_market": True} if "market_rules" in binding else {}),
        )
    if _lineup_identity(players) != binding["identity"]:
        raise ValueError("source changed during gameplay")
    if neural and _neural_identity() != binding["neural_policy"]:
        raise ValueError("neural assets or ordinary prior changed during gameplay")
    block = {"binding": binding, "rows": rows}
    if tapes is not None:
        block["forecast_tapes"] = tapes
    return key, block


def check_block(block, binding):
    rows = block["rows"]
    if (block["binding"] != binding or len(rows) != 4
            or {r["seat"] for r in rows} != set(range(4))
            or any(r["board_seed"] != binding["board"] for r in rows)):
        raise ValueError("cached block does not match its frozen assignment")
    if "market_rules" in binding and any(
        row.get(key) != binding[key] for row in rows for key in PUBLIC_COUNTER_TABLE
    ):
        raise ValueError("cached block does not match its frozen public counteroffer table")


def summarize(spec, blocks):
    comparisons = {}
    reference = spec["reference"]
    for arm in spec["arms"]:
        if arm == reference:
            continue
        pairs = []
        for board in spec["boards"]:
            left = {r["seat"]: r for r in blocks[reference, board]["rows"]}
            right = {r["seat"]: r for r in blocks[arm, board]["rows"]}
            pairs.extend((left[s], right[s]) for s in range(4))
        resolved = all(type(r.get("won")) is bool and r.get("terminated") is True
                       and r.get("truncated") is False for pair in pairs for r in pair)
        comparisons[arm] = {
            "assignments": len(pairs), "resolved": resolved,
            "unresolved_pairs": sum(any(type(r.get("won")) is not bool
                                        or not r.get("terminated") or r.get("truncated")
                                        for r in pair) for pair in pairs),
            "wins_gained": sum(not a["won"] and b["won"] for a, b in pairs)
            if resolved else None,
            "wins_lost": sum(a["won"] and not b["won"] for a, b in pairs)
            if resolved else None,
            "win_rate_difference": sum(int(b["won"]) - int(a["won"]) for a, b in pairs)
            / len(pairs) if resolved else None,
        }
        if resolved and all(spec["arms"][key] in PANEL_POLICIES for key in (reference, arm)):
            for index, key in enumerate((reference, arm)):
                rows = [pair[index] for pair in pairs]
                offers = sum(r["focal_offers"] for r in rows)
                paid = sum(r["focal_offers_accepted"] for r in rows)
                comparisons[arm].setdefault("invitations", {})[key] = {
                    "posted": offers, "paid": paid, "conversion": paid / offers if offers else None,
                    "turns_with_purchase_after_deal": sum(
                        r["focal_deal_turns_with_later_purchase"] for r in rows
                    ),
                    "stranded_rolls": sum(r["stranded_rolls_before_third_site"] for r in rows),
                    "scorer_unavailable": sum(
                        r["colonist_receipt"]["buyer_reviews"].get("model_unavailable", 0) for r in rows
                    ),
                }
    return {"comparisons": comparisons,
            "note": "Descriptive paired outcomes; no automatic promotion or significance claim."}


@warm_compact256()
def run(spec, output, *, cache, workers=1):
    validate(spec)
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be positive")
    output, cache = Path(output), Path(cache)
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        players = spec["opponent_lineup"] + list(spec["arms"].values())
        frozen = _lineup_identity(players)
        neural = _neural_identity() if POLICY_ID in spec["arms"].values() else None
        manifest = {"spec": spec, "identity": frozen}
        if neural is not None:
            manifest["neural_policy"] = neural
        publish(output / "manifest.json", manifest)
        tasks, aliases, blocks = {}, {}, {}
        reused = 0
        # Pair the board blocks in wall time and rotate which policy starts first.
        # An arm-sized run of cold or busy workers would bias latency comparisons.
        arms = list(spec["arms"].items())
        for i, board in enumerate(spec["boards"]):
            offset = i % len(arms)
            for arm, policy in arms[offset:] + arms[:offset]:
                binding = {"identity": frozen, "board": board, "policy": policy,
                           "opponents": spec["opponent_lineup"],
                           "max_game_steps": spec["max_game_steps"]}
                if "market_rules" in spec:
                    binding.update({key: spec[key] for key in PUBLIC_COUNTER_TABLE})
                if policy == POLICY_ID:
                    binding["neural_policy"] = neural
                if "forecast" in spec:
                    binding["forecast"] = spec["forecast"]
                key = digest(binding)
                aliases.setdefault(key, []).append((arm, board))
                path = cache / f"{key}.json"
                if path.exists():
                    block = read(path)
                    check_block(block, binding)
                    blocks[arm, board] = block
                    reused += 1
                else:
                    tasks[key] = binding

        def save(result):
            key, block = result
            check_block(block, tasks[key])
            block = publish(cache / f"{key}.json", block, reuse_block=True)
            for assignment in aliases[key]:
                blocks[assignment] = block
            print(f"saved {len(blocks)}/{len(spec['arms']) * len(spec['boards'])} blocks",
                  flush=True)

        if workers == 1:
            for task in tasks.items():
                save(_worker(task))
        else:
            with ProcessPoolExecutor(
                workers, mp_context=get_context("spawn"), initializer=_init_worker,
            ) as pool:
                for future in as_completed([pool.submit(_worker, t) for t in tasks.items()]):
                    save(future.result())
        if _lineup_identity(players) != frozen:
            raise ValueError("source changed during panel")
        if neural is not None and _neural_identity() != neural:
            raise ValueError("neural assets or ordinary prior changed during panel")
        report = {**summarize(spec, blocks), "cached_arm_blocks": reused,
                  "computed_blocks": len(tasks),
                  "artifacts": {f"{arm}/{board}": digest(block["binding"])
                                for (arm, board), block in blocks.items()}}
        # The immutable result excludes invocation-specific cache accounting.
        publish(output / "results.json", {k: v for k, v in report.items()
                                          if k not in {"cached_arm_blocks", "computed_blocks"}})
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    print(json.dumps(run(json.loads(args.manifest.read_text()), args.output,
                         cache=args.cache, workers=args.workers), indent=2))


if __name__ == "__main__":
    main()
