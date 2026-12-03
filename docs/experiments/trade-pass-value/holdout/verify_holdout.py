"""Verify the complete held-out intervention panel directly from branch winners."""

from collections import Counter, defaultdict
from dataclasses import asdict
import gzip
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
MODEL = HERE.parent / "model"
sys.path.insert(0, str(MODEL))
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer
from pass_model import features

POLICIES = ("always_send", "always_pass", "gate", "proposer_sign_only", "recipient_sign_only")
PLAYERS = ("proposer", "recipient")
SEED = 199108934


def read_rows(name):
    with gzip.open(HERE / name, "rt") as stream:
        return [json.loads(line) for line in stream]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encoded_sha(value):
    payload = json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()
    return hashlib.sha256(payload).hexdigest()


def public_layout(board):
    tiles = sorted((t.q, t.r, t.resource, t.number) for t in board.tiles)
    ports = sorted((sorted(board.vertices[v] for v in p.vertices), p.resource or "ANY", p.ratio)
                   for p in board.ports)
    return encoded_sha([tiles, ports])


def close(a, b):
    np.testing.assert_allclose(a, b, rtol=1e-12, atol=1e-12)


def block_draws(n, seed):
    """Turn whole-board resampling indices into frequency vectors."""
    indices = np.random.default_rng(seed).integers(n, size=(20000, n))
    frequencies = np.zeros_like(indices)
    np.add.at(frequencies, (np.arange(len(indices))[:, None], indices), 1)
    return frequencies


def rates(multiplicities, board_weights, veto_weights, board_wins):
    """Calculate each policy's win rate before taking any paired contrasts."""
    weight = multiplicities @ board_weights
    assert np.all(weight > 0)
    q = (multiplicities @ veto_weights) / weight
    totals = {name: (multiplicities @ board_wins[:, i, :]) / weight[:, None]
              for i, name in enumerate(POLICIES)}
    totals["matched_random"] = (1-q[:, None]) * totals["always_send"] + q[:, None] * totals["always_pass"]
    return totals


def verify():
    # Run only after both primary and component analyses have been published.
    summary = json.loads((HERE / "summary.json").read_bytes())
    components = json.loads((HERE / "component-results.json").read_bytes())
    cases = read_rows("cases.jsonl.gz")
    predictions = read_rows("predictions.jsonl.gz")
    lock = json.loads((HERE / "inference-lock.json").read_bytes())
    manifest = json.loads((HERE / "boards.json").read_bytes())
    model = json.loads((MODEL / "coefficients.json").read_bytes())
    assert [b["job"] for b in cases] == lock["jobs"] and len(cases) == len(manifest["boards"]) == 64
    locked_paths = {"holdout_boards": HERE/"boards.json", "training_boards": MODEL/"boards.json",
                    "coefficients": MODEL/"coefficients.json", "holdout_driver": HERE/"run.py", "scoring": HERE/"score.py"}
    assert lock["inputs"] == {k:sha(p) for k,p in locked_paths.items()}
    assert sha(MODEL/"development.jsonl.gz") == model["development_sha256"]
    assert sha(HERE.parent/"protocol.json") == manifest["protocol_sha256"]
    assert sha(HERE / "cases.jsonl.gz") == summary["cases_sha256"]
    assert sha(HERE / "predictions.jsonl.gz") == components["source_sha256"]
    key = lambda r: (r["board"], r["seat"], r["turn"])
    keyed = {key(r):r for r in predictions}
    assert len(keyed) == len(predictions)
    w = np.zeros(64)
    veto_w = np.zeros(64)
    wins = np.zeros((64, len(POLICIES), 2))
    groups = defaultdict(Counter)
    group_boards = defaultdict(set)
    signs = defaultdict(Counter)
    sign_sums = defaultdict(lambda: np.zeros(2))
    refused = changed_after_refusal = paired = common_rolls = 0
    for i, case in enumerate(cases):
        board, actor = case["board"], case["seat"]
        assert board == 199108000 + i and actor == i % 4
        assert manifest["boards"][i] == {"board":board, "seat":actor, "layout":case["job"]["layout"]}
        roots = case["roots"]
        assert len(roots) == len({r["stratum"] for r in roots})
        assert sum(r["sampling_weight"] for r in roots) == sum(case["eligible_counts"].values())
        pool = "all_v5" if board % 2 == 0 else "mixed"
        assert (case["job"]["clockwise"].count("planner") == 3) == (pool == "all_v5")
        groups[pool]["boards"] += 1
        groups[f"seat_{actor+1}"]["boards"] += 1
        if roots:
            groups["all"]["boards_with_opportunities"] += 1
        for r in roots:
            rec = keyed.pop((board, actor, r["turn"]))
            recipient = r["offer"]["recipient"]
            assert actor != recipient and rec["offer"] == r["offer"]
            assert rec["stratum"] == r["stratum"] and (r["offer"] != r["championship_offer"]) == (r["stratum"] == "disagree")
            weight = r["sampling_weight"]
            assert weight > 0 and weight == case["eligible_counts"][r["stratum"]] == rec["weight"]
            view = view_from_dict(r["view"])
            assert (view.player_id, view.context.turn_number) == (actor, r["turn"])
            assert encoded_sha(asdict(view)) == r["view_sha256"]
            assert public_layout(view.board) == case["job"]["layout"]
            assert 1 <= r["ordinal_in_stratum"] <= weight
            assert int(encoded_sha([199103982, board, actor, r["turn"], r["stratum"]])[:16], 16) == r["priority"]
            offer = TradeOffer("holdout-independent", actor, recipient, r["offer"]["give"], r["offer"]["receive"])
            x = features(view, offer)
            close(x, r["features"])
            z = [(v-c)/s for v, c, s in zip(x, model["center"], model["scale"], strict=True)]
            pred = [a + sum(v*beta[j] for v,beta in zip(z, model["slopes"], strict=True))
                    for j,a in enumerate(model["intercepts"])]
            close(pred, rec["predicted"])
            own_harm, other_gain = pred[0] < 0, pred[1] > 0
            veto = own_harm and other_gain
            assert veto == rec["veto"]
            tapes = r["tapes"]
            assert len(tapes) == 2 and [t["seed"] for t in tapes] == case["job"]["future_tapes"]
            assert {t["send"]["accepted"] for t in tapes} == {rec["accepted"]}
            paired += len(tapes)
            for t in tapes:
                refused += not t["send"]["accepted"]
                changed_after_refusal += bool(not t["send"]["accepted"] and t["send"]["winner"] != t["pass"]["winner"])
                common_rolls += t["common_rolls"]
                for branch in ("send", "pass"):
                    assert t[branch]["winner"] in range(4) and t[branch]["won"] == (t[branch]["winner"] == actor)
            returns = {branch: np.array([sum(t[branch]["winner"] == p for t in tapes)/len(tapes)
                                         for p in (actor, recipient)]) for branch in ("send", "pass")}
            delta = returns["send"] - returns["pass"]
            close(delta, rec["observed"])
            w[i] += weight
            veto_w[i] += weight * veto
            for j, passing in enumerate((False,True,veto,own_harm,other_gain)):
                wins[i,j] += weight * returns["pass" if passing else "send"]
            for group in ("all", "veto" if veto else "send", pool, f"seat_{actor+1}", r["stratum"]):
                g = groups[group]
                g["roots"] += 1
                g["weighted_opportunities"] += weight
                g["accepted_roots"] += int(rec["accepted"])
                g["veto_roots"] += veto
                g["weighted_veto_opportunities"] += weight * veto
                group_boards[group].add(board)
                for label, target in (("proposer", actor), ("recipient", recipient)):
                    g[label + "_send_only_tapes"] += sum(t["send"]["winner"] == target and t["pass"]["winner"] != target for t in tapes)
                    g[label + "_pass_only_tapes"] += sum(t["send"]["winner"] != target and t["pass"]["winner"] == target for t in tapes)
            joint = f"own_predicted_harm={own_harm},recipient_predicted_gain={other_gain}"
            signs[joint]["roots"] += 1
            signs[joint]["weighted_opportunities"] += weight
            sign_sums[joint] += weight * delta
    for group, seen in group_boards.items():
        groups[group]['boards_with_roots'] = len(seen)
    assert not keyed
    assert summary["paired_futures"] == paired and summary["terminal_games"] == 2*paired
    assert summary["declined_futures"] == refused and summary["declined_different_winner"] == changed_after_refusal
    assert summary["boards_with_offers"] == groups["all"]["boards_with_opportunities"]
    close(summary["weighted_veto_rate"], veto_w.sum() / w.sum())
    for group in ("veto","send","all"):
        assert all(groups[group][name] == summary["diagnostics"][group][name] for name in ("roots","weighted_opportunities"))
    assert signs.keys() == components["groups"].keys()
    for name, counts in signs.items():
        assert all(n == components["groups"][name][k] for k, n in counts.items())
        close(sign_sums[name] / counts["weighted_opportunities"], components["groups"][name]["mean_send_minus_pass"])

    point = rates(np.ones((1, 64)), w, veto_w, wins)
    boot = rates(block_draws(64, SEED), w, veto_w, wins)
    component_boot = rates(block_draws(64, SEED + 1), w, veto_w, wins)
    comparisons = {}
    absolute = {}
    for j, player in enumerate(PLAYERS):
        absolute[player] = {policy: {"win_rate": float(matrix[0,j]),
                                    "whole_board_ci95": np.quantile(boot[policy][:,j], [.025,.975]).tolist()}
                            for policy,matrix in point.items()}
        comparisons[player] = {}
        for name, policy in (("gate_minus_send","always_send"), ("gate_minus_pass","always_pass"),
                             ("gate_minus_random","matched_random"), ("joint_rule_minus_proposer_sign_only","proposer_sign_only"),
                             ("joint_rule_minus_recipient_sign_only","recipient_sign_only")):
            primary = name.startswith("gate_minus")
            reported = summary["contrasts"][player][name] if primary else components["contrasts"][name][player]
            draws = boot if primary else component_boot
            difference = float(point["gate"][0,j] - point[policy][0,j])
            interval = np.quantile(draws["gate"][:,j] - draws[policy][:,j], [.025,.975])
            close(difference, reported["difference"])
            close(interval, reported["whole_board_ci95"])
            comparisons[player][name] = {"win_rate_difference": difference, "whole_board_ci95": interval.tolist()}
    paths = [HERE / n for n in ("boards.json","inference-lock.json","cases.jsonl.gz","predictions.jsonl.gz",
                                "summary.json","component-results.json","score.py","components.py","verify_holdout.py")]
    return {"boards":64, "paired_futures":paired, "terminal_continuations":2*paired, "common_roll_checks":common_rolls,
            "refused_futures":refused, "refused_different_winner":changed_after_refusal, "coverage":groups,
            "sign_groups":signs, "weighted_veto_rate":float(veto_w.sum()/w.sum()), "weighted_win_rates":absolute,
            "paired_contrasts":comparisons, "sha256":{p.name:sha(p) for p in paths}}


if __name__ == "__main__":
    result = verify()
    (HERE / "verification.json").write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")
    print(result["coverage"]["all"], result["paired_contrasts"]["proposer"])
