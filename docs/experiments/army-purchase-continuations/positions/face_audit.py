"""Explain forecast errors using the sealed deck only after the matched outcomes exist."""

import json
from collections import Counter, defaultdict

import panel


def main():
    study = panel.HERE
    summary = json.loads((study / "summary.json").read_bytes())
    pairs, digest = panel.forks.read_rows(study / "pairs.jsonl.gz")
    assert digest == summary["pairs_sha256"]
    outcomes = {r["board"]: r for r in pairs}
    quotes, _ = panel.forks.read_rows(study / "quotes.jsonl.gz")
    screens, _ = panel.forks.read_rows(study / "screen.jsonl.gz")
    source = {row["board"]: row for row in screens}
    assignments = json.loads((study / "freeze.json").read_bytes())["schedule"]
    slots = {r["board"]: r for r in assignments}
    rows = []
    for q in quotes:
        forecast = q["rollout_price"]
        if not forecast["evaluated"]:
            continue
        board, seat = q["board"], q["seat"]
        observed, capture = panel.capture(slots[board])
        assert panel.forks.encode(observed) == panel.forks.encode(source[board])
        driver, _ = capture["state"]
        deck = list(driver.env.game.state.development_listdeck)
        actual = defaultdict(lambda: Counter(futures=0, card=0, settlement=0))
        for pair in outcomes[board]["futures"]:
            face = pair["card"]["first_card"]
            assert face in deck
            actual[face]["futures"] += 1
            for arm in panel.forks.ARMS:
                actual[face][arm] += int(pair[arm]["winner"] == seat)
        rows.append(
            {
                "board": board,
                "target": q["target"],
                "seat": seat,
                "public_face_probabilities": forecast["draw_probabilities"],
                "actual_cards_remaining": dict(Counter(deck)),
                "public_focal_win_given_face": {
                    face: {a: line["win_by_seat"][seat] for a, line in arms.items()}
                    for face, arms in forecast["by_face"].items()
                },
                "actual_focal_wins_given_face": actual,
            }
        )
    panel.forks.dump(
        study / "face-audit.json", {"post_hoc": True, "pairs_sha256": digest, "positions": rows}
    )
    print("Audited remaining decks for", len(rows), "priced roots")


if __name__ == "__main__":
    main()
