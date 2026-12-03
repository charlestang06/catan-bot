"""Replay a shared native recipient divergence and each player's genuine reply."""

import argparse
import gzip
import json
import math

from run import DATA, HERE, filename, game, screen, seats, simulate, stamp

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.planner.learned_trade import LearnedTradePlanner


def choose(rows):
    first = None
    for r in rows:
        d = r["arms"]["partner"]
        for w in d["windows"]:
            if w["learned_original"] != w["sent"]:
                if first is None:
                    first = (r, w)
                if w["accepted"]:
                    return r, w
                break
    return first or (None, None)


def case(panel):
    from partner.policy import candidates, features, model

    screen()
    archive = HERE / panel / "cases.jsonl.gz"
    if archive.is_file():
        with gzip.open(archive, "rt") as stream:
            rows = sorted(map(json.loads, stream), key=lambda r: (r["board"], r["seat"]))
    else:
        assert panel == "smoke", "Wait for the complete held-out case archive"
        # The R arm may still await the independent primary verdict. Its policy
        # cannot affect this two-board diagnostic on the complete D smoke records.
        rows = []
        for b, slot in seats(panel):
            saved = game.read(filename(b, slot["seat"], "partner"))
            assert saved["stamp"] == stamp(b, slot, "partner")
            rows.append({"board": b, "seat": slot["seat"], "arms": {"partner": saved["run"]}})
    row, first = choose(rows)
    if row is None:
        return {"panel": panel, "observed_reroutes": 0}
    board, seat, turn = row["board"], row["seat"], first["turn"]
    slot = next(s for s in DATA[str(board)]["slots"] if s["seat"] == seat)
    shared = None
    branches = {}
    for arm in ("partner", "learned"):
        captured = {}

        def examine(view, policy, window, captured=captured):
            if window["turn"] != turn:
                return
            assert window["prefix"] == first["prefix"]
            original = LearnedTradePlanner.propose(policy, view)
            assert game.terms(original) == first["learned_original"]
            menu = candidates(view, original)
            coeff = model()
            choices = []
            for offer in menu:
                x = features(view, offer)
                score = coeff["intercept"] + math.fsum(
                    (v - mu) / sd * beta
                    for v, mu, sd, beta in zip(
                        x, coeff["center"], coeff["scale"], coeff["slope"], strict=True
                    )
                )
                probability = 1 / (1 + math.exp(-max(-40, min(40, score))))
                choices.append({"offer": game.terms(offer), "x": x, "p_accept": probability})
            best = max(choices, key=lambda c: c["p_accept"])
            incumbent = next(c for c in choices if c["offer"] == first["learned_original"])
            assert (
                best["offer"] == first["sent"] and best["p_accept"] >= incumbent["p_accept"] + 0.10
            )
            captured.update(view=observation_to_dict(view), choices=choices)

        result = simulate(board, slot, arm, observer=examine)
        if arm in row["arms"]:
            assert result["trace"] == row["arms"][arm]["trace"]
        window = next(w for w in result["windows"] if w["turn"] == turn)
        assert window["sent"] == first["sent" if arm == "partner" else "learned_original"]
        if shared is None:
            shared = captured
        else:
            assert captured == shared
        branches[arm] = {
            k: window.get(k) for k in ("sent", "accepted", "first_paid", "first_paid_target")
        }
        branches[arm].update(trace=result["trace"], winner=result["winner"])
    return {
        "panel": panel,
        "board": board,
        "seat": seat,
        "turn": turn,
        "selection": "earliest accepted first reroute, else earliest first reroute",
        "common_prefix": first["prefix"],
        "snapshot": shared,
        "arms": branches,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("panel", choices=["smoke", "pilot", "confirmation", "adoption"])
    args = ap.parse_args()
    out = case(args.panel)
    game.write_file(
        HERE / args.panel / "first-reroute.json",
        (json.dumps(out, indent=2, allow_nan=False) + "\n").encode(),
    )
    print(out.get("board"), out.get("turn"))
