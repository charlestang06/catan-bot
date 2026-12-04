"""Transfer a spectator-safe rival forecast and a frozen calibration design to new human boards."""

import argparse
import hashlib
import json
import runpy
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.board import RulesConfig
from colonist_rl.contracts import ZERO, Building, DecisionContext, Observation, PublicPlayer, Road
from colonist_rl.planner.race_to_ten import _trail_length
from colonist_rl.race_ssl import public_forecast_view

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
DATA = ROOT / "datasets/stac-gameplay-v1"
NATIVE = ROOT / "datasets/stac-decisions-v1"
PREV = HERE.parents[1] / "v8-strategic-continuations/forecast"
HUMAN = runpy.run_path(str(PREV / "human_transfer.py"))
CAP = HUMAN["CAPTURE"]
FIT = HUMAN["SCORE"]
DECODE = runpy.run_path(str(HERE.parents[1] / "second-tournament-replay/stac_board.py"))[
    "decode_board"
]
read = HUMAN["read"]
RULES = RulesConfig()


def native_rows():
    rows = {}
    games = set()
    for split in ("development", "holdout"):
        ids = {
            r["id"]
            for r in read(NATIVE / split / "labels.jsonl.gz")
            if r.get("human_action_kind") == "END_TURN"
        }
        for r in read(NATIVE / split / "decisions.jsonl.gz"):
            if r["id"] in ids:
                games.add(r["game_id"])
                rows[r["game_id"], r["sql_action"]] = (r["observation"], r["after_implicit_robber"])
    assert len(rows) == 756 and len(games) == 12
    return rows, games


def outcome_labels(events, states):
    wins = [a for a in events if a["kind"] == "win_marker"]
    if len(wins) != 1 or wins[0] != events[-1] or not wins[0]["after_present"]:
        return None, "missing unique terminal win and state"
    last = states[wins[0]["after_state_id"]]
    winner = last["source_current_seat"]
    public, held = last["players"][winner][1], last["players"][winner][3]
    if last["phase"] != 1000 or public + (held or 0) < 10:
        return None, "terminal seat or winning score not verifiable"
    turns = []
    for a in events:
        if a["kind"] != "turn_boundary":
            continue
        # The SQL setup begins with a marker with no preceding state. Its
        # recorded destination is a setup phase, outside all forecast windows.
        if a["after_present"] and states[a["after_state_id"]]["phase"] != 15:
            continue
        if not a["before_present"] or not a["after_present"]:
            return None, "missing state at a turn boundary"
        before = states[a["before_state_id"]]
        if (
            states[a["after_state_id"]]["source_current_seat"]
            != (before["source_current_seat"] + 1) % 4
        ):
            return None, "nonrotating normal turn boundary"
        turns.append((a["action_id"], before))
    if not turns:
        return None, "no normal turns"
    actors = [s["source_current_seat"] for _, s in turns]
    if any(b != (a + 1) % 4 for a, b in pairwise(actors)) or winner != (actors[-1] + 1) % 4:
        return None, "turn rotation and final marker disagree"
    return [
        (action, s, ((winner - actor) % 4 if len(turns) - i - 1 < 3 else 0))
        for i, ((action, s), actor) in enumerate(zip(turns, actors, strict=True))
    ], None


def from_source(decode, state):
    board, nodes, edges, hexes = decode
    buildings = tuple(
        Building(nodes[loc], owner, kind) for kind, loc, owner in state["pieces"] if kind
    )
    roads = tuple(Road(edges[loc], owner) for kind, loc, owner in state["pieces"] if kind == 0)
    players = []
    for seat, score, resources, cards, knights, army, longest, rs, ss, cs in state["players"]:
        length = _trail_length(
            tuple(board.edges[r.edge] for r in roads if r.owner == seat),
            frozenset(b.vertex for b in buildings if b.owner != seat),
        )
        players.append(
            PublicPlayer(
                seat,
                score,
                resources,
                cards,
                rs,
                ss,
                cs,
                length,
                knights,
                bool(longest),
                bool(army),
            )
        )
    actor = state["source_current_seat"]
    view = Observation(
        actor,
        board,
        RULES,
        DecisionContext("PLAY_TURN", actor, actor, state["state_id"], has_rolled=True),
        tuple(players),
        ZERO,
        ZERO,
        buildings,
        roads,
        hexes[state["robber_hex"]],
        (),
    )
    knights = sum(p.played_knights for p in players)
    non_knights_spent = (
        25 - state["deck_size"] - sum(p.development_count for p in players) - knights
    )
    assert 0 <= non_knights_spent <= 6 and 0 <= knights <= 14
    return view, (5, 14 - knights, 6 - non_knights_spent)


def shared_features(native, x):
    view = public_forecast_view(view_from_dict(native[0]))
    public_pool = (5, 14 - sum(p.played_knights for p in view.players), 6)
    native_common = [
        CAP["public_rival"](view, view.players[(view.player_id + d) % 4], d, public_pool)[0][:9]
        for d in (1, 2, 3)
    ]
    expected = np.asarray(native_common)
    actual = np.asarray(x)[:, :9]
    differing = np.flatnonzero(~np.isclose(expected, actual).all(axis=0)).tolist()
    if differing:
        assert native[1] and differing == [4], (
            view.player_id,
            native[1],
            differing,
            native_common,
            x,
        )
    return bool(differing)


def capture():
    native, old = native_rows()
    states, events = defaultdict(dict), defaultdict(list)
    for s in read(DATA / "public-states.jsonl.gz"):
        states[s["game_id"]][s["state_id"]] = s
    for a in read(DATA / "actions.jsonl.gz"):
        events[a["game_id"]].append(a)
    boards = []
    coverage = []
    overlap = 0
    combined_robber = 0
    for g in read(DATA / "games.jsonl.gz"):
        if g["seats"] != [0, 1, 2, 3]:
            continue
        gid = g["game_id"]
        slug = g["wire_archive_id"]
        labels, issue = outcome_labels(events[gid], states[gid])
        report = {
            "id": gid,
            "slug": slug,
            "group": "calibration" if slug in old else "test",
            "reason": issue,
        }
        coverage.append(report)
        if issue:
            continue
        decode = DECODE(g["hex_layout"], g["number_layout"], numbers="dice")
        ends = []
        null = 0
        missing_pos = 0
        for act, s, y in labels:
            if any(p[3] is None for p in s["players"]):
                null += 1
                missing_pos += int(y > 0)
                continue
            view, unseen = from_source(decode, s)
            actor = view.player_id
            x = [
                CAP["public_rival"](view, view.players[(actor + d) % 4], d, unseen)[0]
                for d in (1, 2, 3)
            ]
            counterpart = native.get((slug, act))
            if counterpart is not None:
                combined_robber += shared_features(counterpart, x)
                overlap += 1
            ends.append({"action": act, "actor": actor, "y": y, "x": x})
        report.update(
            normal=len(labels), scored=len(ends), missing_dev=null, missed_positives=missing_pos
        )
        if ends:
            boards.append({**report, "ends": ends})
    assert len(coverage) == 25 and len({b["id"] for b in boards}) == len(boards)
    assert overlap >= 740, (
        overlap,
        [(r["id"], r["group"], r["reason"], r.get("missing_dev")) for r in coverage],
    )
    return boards, coverage, overlap, combined_robber


def predictions(x):
    raw = json.loads((PREV / "results.json").read_bytes())["models"]
    out = {name: FIT["fitted"](raw[name], x, name) for name in ("resources_order", "routes")}
    d = np.minimum(x[:, :, 1].astype(int), 3)
    v = np.minimum(x[:, :, 0].astype(int), 9)
    out["championship"] = FIT["joint"](HUMAN["CHAMPIONSHIP"][v, d])
    out["equal_mix"] = (out["routes"] + out["championship"]) / 2
    return out


def unpack(boards):
    x = np.array([e["x"] for b in boards for e in b["ends"]])
    y = np.array([e["y"] for b in boards for e in b["ends"]])
    group = np.repeat(np.arange(len(boards)), [len(b["ends"]) for b in boards])
    return x, y, group


def logits(p):
    risk = np.clip(1 - p[:, 0], 1e-9, 1 - 1e-9)
    return np.column_stack((np.ones(len(risk)), np.log(risk / (1 - risk))))


def calibrator(pr, y, group):
    z = logits(pr)
    target = (y > 0).astype(float)
    # Weight so each physical game contributes the same as an average-length game.
    weights = len(y) / len(np.unique(group)) / np.bincount(group)[group]
    center = np.array((0.0, 1.0))
    coef = center.copy()
    ridge = 4.0
    for _ in range(50):
        h = 1 / (1 + np.exp(-(z @ coef)))
        gradient = z.T @ (weights * (h - target)) + ridge * (coef - center)
        hessian = z.T @ (z * (weights * h * (1 - h))[:, None]) + ridge * np.eye(2)
        step = np.linalg.solve(hessian, gradient)
        coef -= step
        if max(abs(step)) < 1e-9:
            break
    else:
        raise AssertionError("logistic calibration failed to converge")
    return coef


def adjusted(probs, coef):
    risk = 1 / (1 + np.exp(-(logits(probs) @ coef)))
    rivals = probs[:, 1:] / probs[:, 1:].sum(axis=1)[:, None]
    return np.column_stack((1 - risk, rivals * risk[:, None]))


def evaluate(boards, coef):
    x, y, group = unpack(boards)
    p = predictions(x)
    p["recalibrated"] = adjusted(p["routes"], coef)
    assert np.array_equal(
        p["routes"][:, 1:].argmax(axis=1), p["recalibrated"][:, 1:].argmax(axis=1)
    )
    res = HUMAN["summarize"](x, y, group, p, [str(b["id"]) for b in boards])
    rng = np.random.default_rng(811286)
    sample = rng.integers(0, len(boards), (20000, len(boards)))
    for name in res:
        base = FIT["losses"](p["routes"], y, group, len(boards))
        diff = FIT["losses"](p[name], y, group, len(boards)) - base
        res[name]["paired_ci95_vs_routes"] = np.quantile(
            diff[sample].mean(axis=1), [0.025, 0.975], axis=0
        ).tolist()
    return res


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["run", "check"])
    args = p.parse_args()
    boards, coverage, overlap, combined_robber = capture()
    cal = [b for b in boards if b["group"] == "calibration"]
    test = [b for b in boards if b["group"] == "test"]
    x, y, g = unpack(cal)
    coef = calibrator(predictions(x)["routes"], y, g)
    outputs = {}
    inputs = [
        PREV / name for name in ("results.json", "score.py", "capture.py", "human_transfer.py")
    ]
    inputs.extend(DATA / (name + ".jsonl.gz") for name in ("games", "actions", "public-states"))
    inputs.extend(
        NATIVE / split / (name + ".jsonl.gz")
        for split in ("development", "holdout")
        for name in ("decisions", "labels")
    )
    result = {
        "coverage": coverage,
        "inputs_sha256": {
            str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs
        },
        "config_sha256": hashlib.sha256((HERE / "PROTOCOL.md").read_bytes()).hexdigest(),
        "overlap_geometry_checks": overlap,
        "combined_robber_yield_differences": combined_robber,
        "risk_intercept_slope": coef.tolist(),
        "groups": outputs,
    }
    for name, part in (("calibration", cal), ("test", test)):
        inputs, y, _ = unpack(part)
        outputs[name] = {
            "boards": len(part),
            "turns": len(inputs),
            "positive_windows": int(sum(y > 0)),
            "endings_with_positives": sum(any(e["y"] for e in b["ends"]) for b in part),
            "models": evaluate(part, coef),
        }
    matches = {str(b["id"]): [b["slug"], len(b["ends"])] for b in test}
    print("Test boards", matches, flush=True)
    for k, o in outputs.items():
        print(
            k,
            o["boards"],
            o["turns"],
            o["positive_windows"],
            {
                n: [
                    round(m["game_mean_logloss"], 5),
                    round(m["game_mean_brier_any_rival"], 5),
                    m["winning_rival_credit"],
                ]
                for n, m in o["models"].items()
            },
        )
    raw = json.dumps(result, indent=2, allow_nan=False) + "\n"
    out = HERE / "results.json"
    if args.mode == "run":
        out.write_text(raw)
    else:
        assert out.read_text() == raw


if __name__ == "__main__":
    main()
