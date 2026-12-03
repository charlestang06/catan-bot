"""Analyze matched Knight-enabled and original planner outcomes across the same boards."""

import argparse
import gzip
import json
import random
import runpy
from collections import Counter
from itertools import islice, product, zip_longest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRIMARY = HERE.parent
COMMON = runpy.run_path(str(PRIMARY / "analyze.py"))
digest = COMMON["digest"]


def archive(raw, keys, journal):
    names = [f"{b}-{s}-{c}.jsonl.gz" for b, s, c in keys]
    assert set(names) == {p.name for p in raw.glob("*.jsonl.gz")}
    pending = journal.with_suffix(".pending")
    with (
        pending.open("wb") as file,
        gzip.GzipFile(filename="", mode="wb", fileobj=file, mtime=0) as target,
    ):
        for name in names:
            target.write(gzip.decompress((raw / name).read_bytes()))
    pending.replace(journal)


def paired_change(rows, boards):
    sums = Counter()
    for board, delta in rows:
        sums[board] += delta
    differences = [sums[b] for b in boards]
    counts = Counter(board for board, _ in rows)
    assert set(counts) == set(boards) and len(set(counts.values())) == 1
    rng = random.Random(20261202)
    replicates = sorted(
        100 * sum(rng.choices(differences, k=len(boards))) / len(rows) for _ in range(20_000)
    )
    return {
        "matched_assignments": len(rows),
        "delta_pp": 100 * sum(differences) / len(rows),
        "board_95pct_pp": [replicates[499], replicates[19500]],
        "board_win_deltas": differences,
        "assignment_delta_counts": dict(sorted(Counter(str(delta) for _, delta in rows).items())),
    }


def analyze(raw=None):
    protocol = json.loads((HERE / "protocol.json").read_text())
    primary_protocol = json.loads((PRIMARY / "protocol.json").read_text())
    assert all(
        protocol[k] == primary_protocol[k]
        for k in ("panel", "seats", "lineups", "arms", "chance_domain")
    )
    assert protocol["primary_protocol_sha256"] == digest(PRIMARY / "protocol.json")
    assert protocol["primary_journal_sha256"] == digest(PRIMARY / "games.jsonl.gz")
    primary_identity = json.loads((PRIMARY / "identity.json").read_text())
    assert primary_identity["base"] == protocol["control_base"]
    assert primary_identity["games_gzip_sha256"] == protocol["primary_journal_sha256"]
    boards, seats, cells, arms = (protocol[k] for k in ("panel", "seats", "lineups", "arms"))
    keys = list(product(boards, seats, cells))
    journal, manifest = HERE / "games.jsonl.gz", HERE / "identity.json"
    identity = json.loads(((raw if raw is not None else HERE) / "identity.json").read_text())
    assert identity["base"] == protocol["base"] and identity["role"] == "panel"
    assert identity["engine"] == primary_identity["engine"]
    prices = identity["source_sha256"]
    protocol_key = "docs/experiments/protected-price-confirmation/protocol.json"
    assert prices[protocol_key] == digest(HERE / "protocol.json")
    assert protocol["overlay_sha256"] == digest(PRIMARY / "source-overlay.patch")
    assert prices["tools/protected_price_study.py"] == protocol["runner_sha256"]
    knight_fresh = json.loads((PRIMARY / "knight-default/identity.json").read_text())[
        "source_sha256"
    ]
    assert prices.keys() == knight_fresh.keys() == primary_identity["source_sha256"].keys()
    assert {k for k in prices if prices[k] != knight_fresh[k]} == {protocol_key}
    assert {k for k in prices if prices[k] != primary_identity["source_sha256"][k]} == {
        protocol_key,
        "src/colonist_rl/planner/policy.py",
    }
    if raw is not None:
        archive(raw, keys, journal)
    else:
        assert digest(journal) == identity["games_gzip_sha256"]

    blocks, changes, vetoes = [], [], []
    first_changes = {arm: Counter() for arm in arms}
    with (
        gzip.open(journal, "rt") as current,
        gzip.open(PRIMARY / "games.jsonl.gz", "rt") as original,
    ):
        for key in keys:
            rows = [json.loads(line) for line in islice(current, len(arms))]
            controls = [json.loads(line) for line in islice(original, len(arms))]
            block, veto = COMMON["inspect_block"](rows, key)
            blocks.append(block)
            if veto:
                vetoes.append(veto)
            deltas = {}
            for arm, row, old in zip(arms, rows, controls, strict=True):
                for field in ("board", "seat", "lineup", "arm", "chance", "clockwise_opponents"):
                    assert row[field] == old[field], (key, field)
                assert all(a == b for a, b in zip(row["rolls"], old["rolls"])), key
                deltas[arm] = int(row["won"]) - int(old["won"])
                first = next(
                    ((a, b) for a, b in zip_longest(old["trace"], row["trace"]) if a != b), None
                )
                if first:
                    before, after = first
                    if before is None or after is None:
                        change = "one trace ended"
                    else:
                        who = "focal" if after[1] == row["seat"] else "opponent"
                        change = f"{who} {before[2]['kind']} to {after[2]['kind']}"
                else:
                    change = "identical trace"
                first_changes[arm][change] += 1
            deltas["pricing_interaction"] = deltas["protected"] - deltas["goal"]
            changes.append((key, deltas))
        assert not current.read(1) and not original.read(1)

    groups = {
        **{cell: [cell] for cell in cells},
        "guarded": [c for c in cells if c.endswith("-guarded")],
        "pooled": cells,
    }
    results = {}
    for name, members in groups.items():
        group = COMMON["aggregate"](
            [b for b in blocks if b["lineup"] in members], boards, len(members) * len(seats)
        )
        group["knight_minus_original"] = {
            endpoint: paired_change(
                [(key[0], delta[endpoint]) for key, delta in changes if key[2] in members], boards
            )
            for endpoint in (*arms, "pricing_interaction")
        }
        results[name] = group
    results["changed_proposal_roots"] = vetoes
    results["first_action_difference_across_bases"] = first_changes
    bindings = {
        "games_gzip_sha256": digest(journal),
        "base_games_gzip_sha256": protocol["primary_journal_sha256"],
        "analysis_sha256": digest(Path(__file__).resolve()),
        "primary_analysis_sha256": digest(PRIMARY / "analyze.py"),
        "source_overlay_sha256": protocol["overlay_sha256"],
        "latest_base_witness_sha256": digest(PRIMARY / "knight-default/witness-result.json"),
        "matched_triples": len(keys),
    }
    result_file = HERE / "summary.json"
    if raw is None:
        assert all(identity[k] == v for k, v in bindings.items())
        assert json.loads(result_file.read_text()) == results
    else:
        manifest.write_text(json.dumps({**identity, **bindings}, indent=2) + "\n")
        result_file.write_text(json.dumps(results, indent=2) + "\n")
    print(
        f"Verified {len(keys)} six-way matched assignments and {len(vetoes)} diverging Knight-enabled priced trajectories."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--archive-run", type=Path, help="per-triple output from the frozen Knight snapshot"
    )
    analyze(parser.parse_args().archive_run)
