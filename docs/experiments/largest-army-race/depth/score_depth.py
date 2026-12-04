"""Score the additional 24 pairs first and join the original eight only for the full depth."""

import argparse
import importlib
import json
from collections import Counter
from statistics import median

import collect
import numpy as np

shared = importlib.import_module("score")
HERE, FRESH, panel = collect.HERE, collect.FRESH, collect.panel
RNG_SEED = 998614732


def checks(pairs, q, start):
    assert pairs
    for i, pair in enumerate(pairs, start):
        assert pair["seed"] == collect.forks.parent.arena["_key"](
            collect.DOMAIN, q["board"], q["seat"], i, 1
        )
        a, b = pair["settlement"], pair["card"]
        assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
        assert (a["site"]["vertex"], a["site"]["turn"]) == (q["target"], q["turn"])
        assert a["first_card"] is None and b["first_card"]
        assert all(x["points"][x["winner"]] >= 10 for x in (a, b))


def metric(arm, q):
    m = shared.measure(arm, q)
    d = dict(zip(shared.FIELDS, m["flags"], strict=True))
    deadline = q["turn"] + 16
    d["knights_played_by_four"] = sum(
        turn <= deadline and actor == q["seat"] and kind == "PLAY_KNIGHT_CARD"
        for turn, actor, kind, _, _ in arm["events"]
    )
    d["focal_won_by_four"] = int(bool(d["won"]) and arm["turn"] <= deadline)
    return d, m


def one_position(pairs, q):
    if not pairs:
        return {"pairs": 0}
    candidate, released = ("card", "settlement") if q["candidate"] else ("settlement", "card")
    assert q["released"] != q["candidate"]
    counts, first_delays = {}, {}
    raw = {}
    for label, action in (("candidate", candidate), ("released", released)):
        scored = [metric(f[action], q) for f in pairs]
        counts[label] = {k: sum(v[0][k] for v in scored) for k in scored[0][0]}
        first_delays[label] = {}
        for k in ("turns_until_claim", "turns_until_city", "rival_finish_turns"):
            delays = [v[1][k] for v in scored if v[1][k] is not None]
            first_delays[label][k] = {
                "events": len(delays),
                "median_table_turns": median(delays) if delays else None,
            }
        raw[label] = np.asarray([v[0]["won"] for v in scored], dtype=int)
    delta = raw["candidate"] - raw["released"]
    return {
        "pairs": len(pairs),
        "candidate_action": candidate,
        "released_action": released,
        "first_card_faces": dict(Counter(f["card"]["first_card"] for f in pairs)),
        "candidate": counts["candidate"],
        "released": counts["released"],
        "event_timing": first_delays,
        "win_change": contrast([delta]),
    }


def contrast(per_root):
    rng = np.random.default_rng(RNG_SEED)
    assert all(len(d) > 0 for d in per_root)
    replicates = sum(rng.choice(d, size=(20000, len(d))).mean(axis=1) for d in per_root) / len(
        per_root
    )
    merged = np.concatenate(per_root)
    return {
        "candidate_only": int((merged > 0).sum()),
        "released_only": int((merged < 0).sum()),
        "delta_pp": 100 * float(np.mean([d.mean() for d in per_root])),
        "fixed_position_ci95_pp": np.quantile(replicates * 100, [0.025, 0.975]).tolist(),
    }


def summarize(rows, qs):
    by_board = {}
    differences = []
    combined = {"candidate": Counter(), "released": Counter()}
    faces = Counter()
    for r in rows:
        q = qs[r["board"]]
        pairs = r["futures"]
        stats = one_position(pairs, q)
        for a, counts in combined.items():
            counts.update(stats[a])
        faces.update(stats["first_card_faces"])
        stats["actual_knight_pairs"] = one_position(
            [p for p in pairs if p["card"]["first_card"] == "KNIGHT"], q
        )
        stats["public_position"] = {
            k: q[k]
            for k in (
                "field",
                "seat",
                "turn",
                "target",
                "root_holder",
                "played",
                "held_knights",
                "points",
                "max_rival_points",
            )
        }
        by_board[str(q["board"])] = stats
        sign = int(q["candidate"]) - int(q["released"])
        differences.append(
            np.asarray(
                [
                    sign
                    * (
                        int(p["card"]["winner"] == q["seat"])
                        - int(p["settlement"]["winner"] == q["seat"])
                    )
                    for p in pairs
                ]
            )
        )
    assert len(set(map(len, differences))) == 1 and len(differences) == 2
    return {
        "positions": len(by_board),
        "pairs": sum(s["pairs"] for s in by_board.values()),
        "first_card_faces": dict(faces),
        "candidate": dict(combined["candidate"]),
        "released": dict(combined["released"]),
        "win_change": contrast(differences),
        "by_board": by_board,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("score", "verify"))
    args = parser.parse_args()
    inputs, raw_tasks = collect.assignments()
    assert inputs == json.loads((HERE / "freeze.json").read_bytes())
    qs = {q["board"]: q for _, _, q in raw_tasks}
    new, digest = panel.read_rows(HERE / "extra.jsonl.gz")
    for r in new:
        assert len(r["futures"]) == 24
        checks(r["futures"], qs[r["board"]], 8)
    extra = summarize(new, qs)
    original, original_sha = panel.read_rows(FRESH / "pairs.jsonl.gz")
    old = [r for r in original if r["board"] in qs]
    both = []
    for a, b in zip(old, new, strict=True):
        assert a["board"] == b["board"] and len(a["futures"]) == 8
        checks(a["futures"], qs[a["board"]], 0)
        pairs = a["futures"] + b["futures"]
        assert len({p["seed"] for p in pairs}) == 32
        both.append({"board": a["board"], "futures": pairs})
    output = {
        "freeze_sha256": panel.sha((HERE / "freeze.json").read_bytes()),
        "extra_pairs_sha256": digest,
        "original_pairs_sha256": original_sha,
        "index_8_to_31": extra,
        "index_0_to_31": summarize(both, qs),
        "index_0_to_7": summarize(old, qs),
    }
    path = HERE / "results.json"
    if args.phase == "score":
        panel.dump(path, output)
    else:
        assert output == json.loads(path.read_bytes())
    for part in ("index_8_to_31", "index_0_to_31"):
        print(part, output[part]["win_change"], flush=True)


if __name__ == "__main__":
    main()
