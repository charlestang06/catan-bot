"""Recover the deployment criterion from terminal winners and repeat four native games."""

from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
sys.path.insert(0, str(STUDY / "games"))
from official_smoke import ordinary_dispatch
from run import checked_lock, native


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify():
    selected = read(STUDY / "primary-verdict.json")["provisional_policy"]
    assert selected in ("learned", "candidate")
    summary = read(HERE / "summary.json")
    assignments = read(HERE / "boards.json")["boards"]
    assert summary["adopted_policy"] == selected
    assert digest(HERE / "cases.jsonl.gz") == summary["cases_sha256"]
    assert digest(HERE / "boards.json") == summary["identity"]["board_book"]
    assert summary["identity"]["policy_lock"] == checked_lock(selected)
    assert summary["identity"]["default_lock"] == checked_lock("default")
    with gzip.open(HERE / "cases.jsonl.gz", "rt") as stream:
        rows = list(map(json.loads, stream))
    by_key = {(r["board"], r["seat"]): r for r in rows}
    assert len(rows) == len(by_key) == 384
    assert len(assignments) == len({b["layout"] for b in assignments}) == 96
    primary_layouts = {b["layout"] for b in read(STUDY / "games/boards.json")["boards"].values()}
    assert all(b["layout"] not in primary_layouts for b in assignments)
    wins = np.empty((96, 4, 2), dtype=int)
    changed = 0
    first = None
    for i, b in enumerate(assignments):
        assert b["board"] == 199204000 + i
        assert sorted(s["seat"] for s in b["slots"]) == list(range(4))
        for s in b["slots"]:
            seat = s["seat"]
            row = by_key[b["board"], seat]
            assert (row["chance"], row["layout"]) == (s["chance"], b["layout"])
            a, c = row["arms"][selected], row["arms"]["default"]
            assert a["winner"] in range(4) and c["winner"] in range(4)
            assert a["setup"] == c["setup"] and len(a["setup"]) == 16
            shared = min(len(a["rolls"]), len(c["rolls"]))
            assert shared and a["rolls"][:shared] == c["rolls"][:shared]
            wins[i, seat] = [a["winner"] == seat, c["winner"] == seat]
            if a["trace"] == c["trace"]:
                assert a == c
                continue
            matched = []
            for left, right in zip(a["windows"], c["windows"]):
                assert left[:2] == right[:2]
                if left[2] != right[2]:
                    assert left[2] is not None and right[2] is None
                    if first is None:
                        first = dict(board=b["board"], seat=seat, turn=left[0], trace=left[1],
                                     offer=left[2], selected_winner=a["winner"], default_winner=c["winner"])
                    matched.append(True)
                    break
            assert matched == [True], "different histories need a first different proposal"
            changed += 1
    discordant = Counter(tuple(pair) for pair in wins.reshape((-1, 2)))
    boots = np.random.default_rng(199204997).integers(0, 96, (20000, 96))
    block_delta = (wins[:, :, 0] - wins[:, :, 1]).mean(axis=1)
    intervals = np.quantile(block_delta[boots].mean(axis=1), [.025, .975]).tolist()
    recovered = {
        "wins": {selected: int(wins[:,:,0].sum()), "default": int(wins[:,:,1].sum())},
        "paired": dict(winner_only=discordant[1,0], default_only=discordant[0,1], both=discordant[1,1],
                       neither=discordant[0,0], changed=changed),
        "delta": float(block_delta.mean()), "ci95": intervals, "deployment_criterion_met": intervals[0] > -.04,
    }
    assert all(value == summary[key] for key, value in recovered.items())
    replays = []
    sample = [(199204000, 0), (199204001, 1)]
    for board,seat in sample:
        row = by_key[board, seat]
        for arm in ("default", selected):
            real = ordinary_dispatch(row, arm, rivals=lambda: native(selected))
            saved = row["arms"][arm]
            assert real["trace"] == saved["trace"] and real["winner"] == saved["winner"]
            assert real["sent"] == saved["offers"] and real["accepted"] == saved["accepted"]
            replays.append(real)
    result = dict(
        policy=selected, complete_boards=96, matched_slots=384, terminal_games=768,
        raw_cases_sha256=summary["cases_sha256"], summary_sha256=digest(HERE / "summary.json"),
        verification_sources_sha256={"independent.py": digest(Path(__file__).resolve()),
                                    "official_smoke.py": digest(STUDY/"games/official_smoke.py")},
        recovered=recovered, first_changed_offer=first, ordinary_dispatch_replays=replays,
    )
    (HERE / "independent-verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(recovered), "and four native trajectories verified", flush=True)


if __name__ == "__main__":
    verify()
