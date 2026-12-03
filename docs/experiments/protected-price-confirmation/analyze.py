"""Archive or verify the frozen panel by rechecking every matched game triple."""

import argparse
import gzip
import hashlib
import io
import json
import random
import statistics
import subprocess
from collections import Counter
from contextlib import ExitStack
from itertools import islice, product, zip_longest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARMS = ("goal", "priced", "protected")
COMPARISONS = (("protected", "goal"), ("protected", "priced"), ("priced", "goal"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def terms(trade):
    return tuple(trade[k] for k in ("proposer", "recipient", "give", "receive"))


def fiscal_steps(row):
    accepted = {e["version"] + 1: terms(e["trade"]) for e in row["events"] if e["accepted"]}
    for version, actor, action in row["trace"]:
        if action["kind"] == "ACCEPT_TRADE":
            yield "exchange", accepted[version]
        elif action["kind"] != "REJECT_TRADE":
            yield "action", actor, action


def pair_info(candidate, control):
    def focal_offers(row):
        return [
            (e["version"], terms(e["trade"]))
            for e in row["events"]
            if e["trade"]["proposer"] == row["seat"]
        ]

    first = "identical"
    for left, right in zip_longest(fiscal_steps(candidate), fiscal_steps(control)):
        if left != right:
            first = (
                "exchange"
                if any(step and step[0] == "exchange" for step in (left, right))
                else "action"
            )
            break
    return {
        "pair": f"{int(candidate['won'])}{int(control['won'])}",
        "delta": int(candidate["won"]) - int(control["won"]),
        "different_offers": focal_offers(candidate) != focal_offers(control),
        "first_economic_difference": first,
    }


def game_info(row):
    own = [e for e in row["events"] if e["trade"]["proposer"] == row["seat"]]
    accepted = [e for e in own if e["accepted"]]
    points = {"BUILD_CITY", "BUILD_SETTLEMENT"}
    return {
        "counts": {
            "games": 1,
            "wins": int(row["won"]),
            "offers": len(own),
            "accepted": len(accepted),
            "accepted_two_card_offers": sum(sum(e["trade"]["give"]) == 2 for e in accepted),
            "accepted_with_proposer_point_build": sum(
                bool(points.intersection(e["proposer_builds"])) for e in accepted
            ),
            "vetoes": len(row["vetoes"]),
            "games_with_veto": int(bool(row["vetoes"])),
            "won_on_veto_turn": sum(
                row["won"] and v["turn"] == row["winning_turn"] for v in row["vetoes"]
            ),
            "shared_paths": int(row["priced_trajectory_shared"]),
        },
        "action_ms": row["action_ms"],
        "proposal_ms": row["proposal_ms"],
    }


def latency(values):
    return {
        "n": len(values),
        "median": statistics.median(values),
        "p95": statistics.quantiles(values, n=100, method="inclusive")[94],
    }


def aggregate(blocks, boards, per_board):
    result = {}
    for name in ARMS:
        rows = [b["arms"][name] for b in blocks]
        counts = Counter()
        for row in rows:
            counts.update(row["counts"])
        result[name] = {
            **counts,
            **{
                field: latency([v for r in rows for v in r[field]])
                for field in ("proposal_ms", "action_ms")
            },
        }
    for name, control in COMPARISONS:
        key = f"{name}_vs_{control}"
        rows = [b["pairs"][key] for b in blocks]
        deltas = Counter()
        for block, row in zip(blocks, rows, strict=True):
            deltas[block["board"]] += row["delta"]
        differences = [deltas[b] for b in boards]
        if len(blocks) != per_board * len(boards):
            raise ValueError("unbalanced bootstrap units")
        ci, loo = None, None
        if len(boards) > 1:
            rng = random.Random(20261202)
            bootstrap = sorted(
                sum(rng.choices(differences, k=len(boards))) * 100 / len(blocks)
                for _ in range(20_000)
            )
            ci = [bootstrap[499], bootstrap[19500]]
            loo = [
                (sum(differences) - d) * 100 / (len(blocks) - per_board)
                for d in (max(differences), min(differences))
            ]
        result[key] = {
            "pairs": len(rows),
            "paired_wins": Counter(row["pair"] for row in rows),
            "win_rate_delta_pp": 100 * sum(differences) / len(blocks),
            "board_95pct_pp": ci,
            "board_win_deltas": differences,
            "leave_one_board_out_pp": loo,
            "different_offers": sum(r["different_offers"] for r in rows),
            "first_economic_difference": Counter(r["first_economic_difference"] for r in rows),
        }
    return result


def inspect_block(rows, key):
    board, seat, lineup = key
    for arm, row in zip(ARMS, rows, strict=True):
        if (row["board"], row["seat"], row["lineup"], row["arm"]) != (*key, arm):
            raise ValueError(f"unexpected assignment {key}")
        if row["winner"] not in range(4) or row["won"] != (seat == row["winner"]):
            raise ValueError("invalid terminal result")
        if (row["chance"], row["clockwise_opponents"]) != (
            rows[0]["chance"],
            rows[0]["clockwise_opponents"],
        ):
            raise ValueError("chance or lineup mismatch")
    for rolls in zip(*(r["rolls"] for r in rows)):
        if not all(v == rolls[0] for v in rolls):
            raise ValueError("roll mismatch")
    _, priced, protected = rows
    if protected["priced_trajectory_shared"]:
        if protected["vetoes"] or not priced["priced_trajectory_shared"]:
            raise ValueError("unexpected shared path")
        if any(protected[k] != priced[k] for k in ("trace", "events", "rolls", "winner")):
            raise ValueError("shared history mismatch")
    by_arm = {r["arm"]: r for r in rows}
    block = {
        "board": board,
        "lineup": lineup,
        "arms": {a: game_info(r) for a, r in by_arm.items()},
        "pairs": {f"{a}_vs_{b}": pair_info(by_arm[a], by_arm[b]) for a, b in COMPARISONS},
    }
    audit = None
    if protected["vetoes"]:
        first = protected["vetoes"][0]
        old = next(e for e in priced["events"] if e["version"] == first["version"])
        if old["trade"] != first["old_offer"]:
            raise ValueError("first changed proposal mismatch")
        actions = [a for v, p, a in protected["trace"] if v >= first["version"] and p == seat]
        audit = {
            "board": board,
            "seat": seat,
            "lineup": lineup,
            **first,
            "old_offer_accepted": old["accepted"],
            "protected_winner": protected["winner"],
            "old_winner": priced["winner"],
            "protected_winning_turn": protected["winning_turn"],
            "executed_proof_actions": actions[: len(first["route"])] == first["route"],
        }
    return block, audit


def run(role, source):
    protocol = json.loads((HERE / "protocol.json").read_text())
    boards, lineups = protocol[role], protocol["lineups"]
    seats = protocol["smoke_seats" if role == "smoke" else "seats"]
    target = HERE / ("smoke" if role == "smoke" else "")
    target.mkdir(exist_ok=True)
    journal, manifest, summary = (
        target / name for name in ("games.jsonl.gz", "identity.json", "summary.json")
    )
    keys = list(product(boards, seats, lineups))
    blocks, vetoes = [], []
    with ExitStack() as stack:
        if source is None:
            identity = json.loads(manifest.read_text())
            if identity["games_gzip_sha256"] != digest(journal):
                raise ValueError("archive digest mismatch")
            stream = stack.enter_context(gzip.open(journal, "rb"))
        else:
            identity = json.loads((source / "identity.json").read_text())
            expected = {f"{b}-{s}-{l}.jsonl.gz" for b, s, l in keys}
            if {p.name for p in source.glob("*.jsonl.gz")} != expected:
                raise ValueError("incomplete raw assignments")
            pending = journal.with_suffix(".pending")
            output = stack.enter_context(pending.open("wb"))
            stream = stack.enter_context(
                gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0, compresslevel=6)
            )
        if (
            identity["role"] != role
            or digest(HERE / "protocol.json")
            != identity["source_sha256"][
                "docs/experiments/protected-price-confirmation/protocol.json"
            ]
        ):
            raise ValueError("protocol or role mismatch")
        for key in keys:
            if source is None:
                rows = [json.loads(line) for line in islice(stream, 3)]
            else:
                data = gzip.decompress(
                    (source / f"{key[0]}-{key[1]}-{key[2]}.jsonl.gz").read_bytes()
                )
                rows = [json.loads(line) for line in data.splitlines()]
                stream.write(data)
            block, audit = inspect_block(rows, key)
            blocks.append(block)
            if audit:
                vetoes.append(audit)
        if source is None and stream.read(1):
            raise ValueError("extra archived rows")
    groups = {
        **{c: [c] for c in lineups},
        "guarded": [c for c in lineups if c.endswith("-guarded")],
        "incentive": [c for c in lineups if c.endswith("-incentive")],
        "pooled": lineups,
    }
    result = {
        g: aggregate(
            [b for b in blocks if b["lineup"] in members], boards, len(members) * len(seats)
        )
        for g, members in groups.items()
    }
    result["veto_first_roots"] = vetoes
    if role == "panel":
        bounds = protocol["gate"]
        protected = "protected_vs_goal"
        primary = result["pooled"][protected]
        result["gameplay_gates"] = {
            "pooled_minimum_gain": primary["win_rate_delta_pp"]
            >= bounds["min_protected_vs_goal_pooled_pp"],
            "pooled_lower_bound": primary["board_95pct_pp"][0]
            > bounds["protected_vs_goal_pooled_95pct_lower_strictly_above_pp"],
            "cell_floor": all(
                result[c][protected]["win_rate_delta_pp"]
                >= bounds["min_protected_vs_goal_each_cell_pp"]
                for c in lineups
            ),
            "guarded_floor": result["guarded"][protected]["win_rate_delta_pp"]
            >= bounds["min_protected_vs_goal_pooled_guarded_pp"],
            "old_priced_floor": result["pooled"]["protected_vs_priced"]["win_rate_delta_pp"]
            >= bounds["min_protected_vs_old_priced_pooled_pp"],
            "complete_matched_panel": len(blocks) == len(keys),
        }
        witness_file = HERE.parent / "finish-protected-pricing/witness-result.json"
        witness = json.loads(witness_file.read_text())
        guarded = witness["branches"]["protected"]
        old = witness["branches"]["incentive"]
        result["witness_gate"] = {
            "sha256": digest(witness_file),
            "archived_finish_witness_protected": (
                not guarded["submitted"]
                and guarded["winner_at_turn_end"] == witness["seat"]
                and old["submitted"]
                and old["response"] == "ACCEPT_TRADE"
                and old["winner_at_turn_end"] is None
            ),
        }
    if source:
        pending.replace(journal)
        identity["games_gzip_sha256"] = digest(journal)
        identity["matched_triples"] = len(blocks)
        identity["source_overlay_sha256"] = digest(HERE / "source-overlay.patch")
        manifest.write_text(json.dumps(identity, indent=2) + "\n")
        summary.write_text(json.dumps(result, indent=2) + "\n")
    elif json.loads(summary.read_text()) != result or identity["source_overlay_sha256"] != digest(
        HERE / "source-overlay.patch"
    ):
        raise ValueError("archived analysis or source overlay differs")
    print(
        f"{role}: verified {len(keys) * 3} terminal outcomes; {len(vetoes)} changed priced/protected assignments"
    )


def replay_original_controls():
    """Verify the 8 original goal and priced histories for the first archived seat."""
    from tools.protected_price_study import play

    protocol = json.loads((HERE / "protocol.json").read_text())
    path = "docs/experiments/trade-price-promotion/games.jsonl.gz"
    blob = subprocess.check_output(
        ["git", "-C", str(HERE), "show", f"{protocol['original_study']}:{path}"]
    )
    keys = ("trace", "events", "rolls", "chance", "clockwise_opponents", "winner", "won")
    checks = []
    with gzip.open(io.BytesIO(blob), "rt") as stream:
        for text in stream:
            row = json.loads(text)
            if row["board"] != 198724200 or row["seat"] != 0:
                break
            if row["arm"] not in ("goal", "priced"):
                continue
            match = (row["board"], row["seat"], row["lineup"], row["arm"])
            current = json.loads(json.dumps(play((*match, protocol["chance_domain"]))))
            if any(current[k] != row[k] for k in keys):
                raise ValueError(f"archived control history changed at {match}")
            checks.append(
                {"assignment": match, "winner": row["winner"], "actions": len(row["trace"])}
            )
    if len(checks) != 8:
        raise ValueError("incomplete archived-control validation")
    output = {
        "original_study": protocol["original_study"],
        "archive": path,
        "archive_sha256": hashlib.sha256(blob).hexdigest(),
        "exact_match_fields": keys,
        "checks": checks,
    }
    result = HERE / "control-replay.json"
    serialized = json.dumps(output, indent=2) + "\n"
    if result.exists() and result.read_text() != serialized:
        raise ValueError("archived control validation changed")
    if not result.exists():
        result.write_text(serialized)
    print("8 full original control histories reproduced exactly")


def check_source(role, root):
    manifest = HERE / ("smoke" if role == "smoke" else "") / "identity.json"
    entries = json.loads(manifest.read_text())["source_sha256"]
    for relative, expected in entries.items():
        if digest(root / relative) != expected:
            raise ValueError(f"source mismatch at {relative}")
    print(f"verified {len(entries)} frozen source hashes under {root}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("role", choices=("smoke", "panel"))
    cli.add_argument(
        "--archive-run", type=Path, help="assemble artifacts from the raw per-triple journals"
    )
    cli.add_argument(
        "--check-source",
        type=Path,
        help="check a restored source directory against the run manifest",
    )
    cli.add_argument(
        "--replay-original-controls",
        action="store_true",
        help="replay eight controls from the original archive; requires the frozen source and simulator",
    )
    args = cli.parse_args()
    run(args.role, args.archive_run)
    if args.replay_original_controls:
        replay_original_controls()
    if args.check_source:
        check_source(args.role, args.check_source)
