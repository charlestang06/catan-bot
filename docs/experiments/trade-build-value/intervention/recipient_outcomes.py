"""Follow the proposed recipient on identical send/pass futures at frozen roots."""

import gzip
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def rows(name):
    with gzip.open(HERE / f"{name}.jsonl.gz", "rt") as stream:
        return [json.loads(line) for line in stream]


def comparison(cases, roots, scorer, accepted):
    # Each board keeps all its selected seats and all four paired future tapes.
    by_board = defaultdict(lambda: np.zeros(6, dtype=int))
    for case in cases:
        key = case["board"], case["seat"]
        recipient = roots[key]["offers"][scorer]["recipient"]
        tapes = case["tapes"]
        responses = {t["arms"][scorer]["accepted"] for t in tapes}
        assert len(tapes) == 4 and len(responses) == 1 and recipient != case["seat"]
        if accepted is not None and accepted not in responses:
            continue
        counts = by_board[case["board"]]
        for tape in tapes:
            send = tape["arms"][scorer]["winner"]
            passed = tape["arms"]["abstain"]["winner"]
            counts += (1, send == case["seat"], passed == case["seat"],
                       send == recipient, passed == recipient, send == passed)
    data = np.asarray([by_board[board] for board in sorted(by_board)])
    total = data.sum(axis=0)
    rng = np.random.default_rng(198969021)
    draws = rng.integers(len(data), size=(20000, len(data)))
    bootstrap = data[draws].sum(axis=1)

    def outcomes(index):
        mean = (total[index] - total[index + 1]) / total[0]
        samples = (bootstrap[:, index] - bootstrap[:, index + 1]) / bootstrap[:, 0]
        return dict(send=int(total[index]), passed=int(total[index + 1]),
                    send_minus_pass=float(mean), board_ci95=np.quantile(samples, [.025, .975]).tolist())

    return dict(boards=len(data), roots=int(total[0] // 4), futures=int(total[0]),
                same_winner=int(total[5]), focal_wins=outcomes(1), intended_recipient_wins=outcomes(3))


if __name__ == "__main__":
    roots = {(r["board"], r["seat"]): r for r in rows("roots") if r["qualified"]}
    cases = rows("cases")
    assert len(roots) == len(cases) == 39 and roots.keys() == {(r["board"], r["seat"]) for r in cases}
    output = {scorer: {name: comparison(cases, roots, scorer, accepted)
                        for name, accepted in (("all", None), ("accepted", True), ("declined", False))}
              for scorer in ("full", "learned")}
    (HERE / "recipient-outcomes.json").write_text(json.dumps(output, indent=2) + "\n")
