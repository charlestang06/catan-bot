"""Verify projected pricing receipts and recompute paired board statistics."""

import argparse
import gzip
import hashlib
import itertools
import json
from collections import Counter
from pathlib import Path

import numpy as np

CLOCKS = ("opening", "ordinary", "reply", "quote", "through_move", "startup", "gameplay")
WORKER_FAULTS = ("lost", "fallbacks", "rebuilds", "resyncs", "resyncs_asked")
RULES = ("clockwise_trade_replies", "public_counter_terms", "public_bank_and_discards")


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def checked_payload(packet):
    payload = packet["payload"]
    assert digest(payload) == packet["sha256"], "invalid receipt checksum"
    return payload


def place(row):
    winner, seat, scores = row["winner"], row["seat"], row["scores"]
    if winner == seat:
        return 1
    peers = [score for index, score in enumerate(scores) if index not in (seat, winner)]
    return 2 + sum(score > scores[seat] for score in peers) + sum(
        score == scores[seat] for score in peers
    ) / 2


def board_interval(draws, board_totals, board_counts):
    totals, counts = np.array(board_totals), np.array(board_counts)
    if not counts.sum():
        return None
    numerator, denominator = totals[draws].sum(axis=1), counts[draws].sum(axis=1)
    valid = denominator > 0
    return {
        "mean": totals.sum() / counts.sum(),
        "board95": np.percentile(numerator[valid] / denominator[valid], [2.5, 97.5]).tolist(),
    }


def paired(board_rows, draws, *, strict):
    unresolved = sum(
        left["won"] is None or right["won"] is None
        for pairs in board_rows for left, right in pairs
    )
    selected = [
        [(left, right) for left, right in pairs
         if left["won"] is not None and right["won"] is not None
         and (not strict or not (left["faults"] or right["faults"]))]
        for pairs in board_rows
    ]
    flat = list(itertools.chain.from_iterable(selected))
    counts = [len(pairs) for pairs in selected]
    win_totals = [sum(int(right["won"]) - int(left["won"]) for left, right in pairs)
                  for pairs in selected]
    left_place = [sum(place(left) for left, _ in pairs) for pairs in selected]
    right_place = [sum(place(right) for _, right in pairs) for pairs in selected]
    place_totals = [right - left for left, right in zip(left_place, right_place, strict=True)]
    baseline_finish = board_interval(draws, left_place, counts)
    candidate_finish = board_interval(draws, right_place, counts)
    win = board_interval(draws, win_totals, counts)
    finish = board_interval(draws, place_totals, counts)
    if unresolved and not strict:
        for metric in (win, finish, baseline_finish, candidate_finish):
            if metric is not None:
                metric["board95"] = None
    summary = {
        "matched": len(flat),
        "unresolved_pairs": unresolved,
        "wins_baseline": sum(left["won"] for left, _ in flat),
        "wins_candidate": sum(right["won"] for _, right in flat),
        "gains": sum(right["won"] and not left["won"] for left, right in flat),
        "reversals": sum(left["won"] and not right["won"] for left, right in flat),
        "better_places": sum(place(right) < place(left) for left, right in flat),
        "equal_places": sum(place(right) == place(left) for left, right in flat),
        "worse_places": sum(place(right) > place(left) for left, right in flat),
        "win_difference": win,
        "place_baseline": baseline_finish,
        "place_candidate": candidate_finish,
        "place_difference": finish,
    }
    exact_p = None
    if not unresolved:
        signs = np.array(list(itertools.product((-1, 1), repeat=len(counts))), dtype=np.int8)
        exact_p = float(np.mean(np.abs(signs @ win_totals) >= abs(sum(win_totals))))
    return summary, exact_p


def verify_arm(rows, summary):
    flat = list(itertools.chain.from_iterable(rows.values()))
    assert len(flat) == summary["assignments"]
    assert sum(row["won"] is True for row in flat) == summary["wins"]
    assert sum(row["won"] is False for row in flat) == summary["losses"]
    assert sum(row["won"] is None for row in flat) == len(summary["unresolved"])
    assert sum(row["patches"] for row in flat) == summary["routine_patches"]
    assert Counter(fault for row in flat for fault in row["faults"]) == summary["faults"]
    for key in ("counter_counts", "market_totals"):
        if key in summary:
            aggregate = Counter()
            for row in flat:
                aggregate.update(row[key])
            assert aggregate == summary[key], key
    for phase in CLOCKS:
        samples = [time for row in flat for time in row["clocks"].get(phase, ())]
        median, p95 = np.percentile(samples, [50, 95]) if samples else (None, None)
        assert {"n": len(samples), "p50": median, "p95": p95} == summary["timings_ms"][phase]


def verify_field(name, field, registration, bootstrap_seed):
    manifest = checked_payload(field["manifest"])
    results = checked_payload(field["results"])
    analysis = checked_payload(field["analysis"])
    spec, identity = manifest["spec"], manifest["identity"]
    assert all(spec[key] is True for key in RULES) and spec["market_rules"] == "counteroffers-v1"
    assert spec["max_game_steps"] == 4000
    assert identity == registration["runtime"], name
    boards = spec["boards"]
    expected = {f"{arm}/{board}" for arm in spec["arms"] for board in boards}
    assert set(results["artifacts"]) == expected == set(field["blocks"])
    arms = {}
    for arm, policy in spec["arms"].items():
        arms[arm] = {}
        for board in boards:
            name_key = f"{arm}/{board}"
            block = field["blocks"][name_key]
            binding = block["binding"]
            assert len(block["original_receipt_sha256"]) == 64
            assert digest(dict(binding, identity=identity)) == results["artifacts"][name_key]
            assert (binding["board"], binding["policy"], binding["opponents"]) == (
                board, policy, spec["opponent_lineup"]
            )
            assert all(binding[key] == spec[key] for key in (*RULES, "market_rules", "max_game_steps"))
            rows = block["rows"]
            assert [row["seat"] for row in rows] == list(range(4))
            for row in rows:
                if row["won"] is not None:
                    assert row["winner"] in range(4)
                    assert row["won"] is (row["winner"] == row["seat"])
                assert 0 < row["steps"] <= spec["max_game_steps"]
                assert len(row["scores"]) == 4
            arms[arm][board] = rows
        verify_arm(arms[arm], analysis["arms"][arm])

    draws = np.random.default_rng(bootstrap_seed).integers(len(boards), size=(30_000, len(boards)))
    if "rescue_exposure" in analysis:
        receipts = analysis["rescue_exposure"]
        assert all(value == sum(row["market_totals"][key]
                                for bundle in arms["rescue"].values() for row in bundle)
                   for key, value in receipts.items())
    matchups = analysis.get("comparisons")
    if matchups is None:
        matchups = {"rescue_vs_native": {**analysis["paired"],
                                         "board_sign_flip_p": analysis["board_sign_flip_p"]}}
    for matchup, summary in matchups.items():
        challenger, control = matchup.split("_vs_")
        board_rows = [list(zip(arms[control][board], arms[challenger][board], strict=True)) for board in boards]
        for label in ("all", "strict"):
            actual, p = paired(board_rows, draws, strict=label == "strict")
            assert all(actual[key] == summary[label][key] for key in actual), (name, matchup, label)
            if label == "all":
                assert p == summary["board_sign_flip_p"], (name, matchup, p)
        win = summary["all"]["win_difference"]
        if win and win["board95"]:
            gain = 100 * win["mean"]
            lo, hi = (100 * limit for limit in win["board95"])
            exact_p = summary["board_sign_flip_p"]
            print(f"{name} {matchup}: {gain:+.2f} pp [{lo:+.2f}, {hi:+.2f}] "
                  f"on {len(boards)} boards, exact p={exact_p:.6f}")
    return spec, analysis


def check_supplier_gate(analysis, selected):
    arms = analysis["arms"]
    arm = arms[selected]
    comparison = analysis["comparisons"][f"{selected}_vs_native"]
    all_pairs, strict = comparison["all"], comparison["strict"]
    resolved = all(not field["unresolved"] for field in arms.values())
    counters = arm["counter_counts"]
    timing = arm["timings_ms"]
    checks = {
        "resolved": resolved,
        "at_least_60_healthy_pairs": strict["matched"] >= 60,
        "positive_lower_interval": bool(resolved and all_pairs["win_difference"]["board95"][0] > 0),
        "sign_flip_p_at_most_05": bool(resolved and comparison["board_sign_flip_p"] <= 0.05),
        "positive_strict_win_gain": strict["gains"] > strict["reversals"],
        "placement_no_worse": bool(resolved and all_pairs["place_difference"]["mean"] <= 0),
        "wins_at_least_pricing": arm["wins"] >= arms["pricing"]["wins"],
        "warm_latency": all(timing[phase]["p95"] is not None and timing[phase]["p95"] <= limit
                            for phase, limit in (("opening", 250), ("ordinary", 100),
                                                 ("through_move", 100))),
        "paid_both_counter_roles": (counters["focal_counters_taken_by_owner"] > 0
                                    and counters["focal_counters_taken_as_owner"] > 0),
    }
    assert checks == analysis["promotion_checks"]
    assert all(checks.values()) is analysis["promote"]


def check_rescue_gate(name, analysis):
    paired, exposure = analysis["paired"], analysis["rescue_exposure"]
    main, healthy = paired["all"], paired["strict"]
    assert exposure["rescue_posts"] == exposure["rescue_payments"] + exposure["rescue_unpaid"]
    if name == "development":
        gate = (not main["unresolved_pairs"] and healthy["matched"] >= 14
                and main["wins_candidate"] >= main["wins_baseline"]
                and main["place_difference"]["mean"] <= 0.25
                and exposure["rescue_scoring_builds"] >= 2)
    else:
        gate = (not main["unresolved_pairs"] and healthy["matched"] >= 45
                and healthy["gains"] > healthy["reversals"]
                and main["place_difference"]["mean"] <= 0
                and main["win_difference"]["board95"][0] > 0
                and analysis["board_sign_flip_p"] <= 0.025)
    assert gate is analysis["gate_passed"]


def verify(path):
    bundle = checked_payload(json.loads(gzip.decompress(path.read_bytes())))
    assert bundle["version"] == 1
    registration = checked_payload(bundle["registration"])
    fields = bundle["fields"]
    reserve = set()
    development = checked_payload(fields["development"]["analysis"])
    selected = development.get("selected")
    if "stages" in registration:
        assert ("confirmation" in fields) is development["gate_passed"]
    for name, field in fields.items():
        spec, analysis = verify_field(name, field, registration, bundle["bootstrap_seed"])
        assert len(spec["boards"]) == len(set(spec["boards"])) and not reserve.intersection(spec["boards"])
        reserve.update(spec["boards"])
        if "stages" in registration:
            assert spec == registration["stages"][name]
            check_rescue_gate(name, analysis)
        else:
            enrolled = (registration["development"] if name == "development"
                        else registration["eligible_continuations"][selected][name])
            assert spec == enrolled
            if name == "confirmation":
                check_supplier_gate(analysis, selected)
    supplier_confirmation = None
    if "eligible_continuations" in registration and "confirmation" in fields:
        original_packet = json.dumps(fields["confirmation"]["analysis"], sort_keys=True).encode()
        supplier_confirmation = hashlib.sha256(original_packet).hexdigest()
    return reserve, supplier_confirmation, registration.get("previous_confirmation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", nargs="*", type=Path)
    args = parser.parse_args()
    paths = args.receipt or sorted(Path(__file__).parent.glob("pricing-*-results.json.gz"))
    if not paths:
        parser.error("No pricing study receipts were found.")
    used, confirmations, required = set(), set(), set()
    for path in paths:
        boards, confirmation, prior = verify(path)
        assert not used.intersection(boards), "independent studies reused boards"
        used.update(boards)
        if confirmation:
            confirmations.add(confirmation)
        if prior:
            required.add(prior)
    if confirmations:
        assert required <= confirmations, "rescue references a different supplier confirmation"
