"""Explain the first winning and losing override using one matched continuation each."""

import json
from pathlib import Path
from runpy import run_path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
panel = run_path(str(HERE / "study.py"))
matched = panel["matched"]


def trace_case(root, slot, pair, kind):
    reproduced, checkpoint = panel["capture"](slot)
    assert panel["encode"](reproduced) == panel["encode"](root)
    seat = slot["seat"]
    driver, focal = checkpoint["state"]
    actions = []

    class TraceTape(matched.original_tape):
        def step(self, driver, view, action):
            before = driver.env._actual_vp()
            chosen = action.kind
            card = (
                driver.env.game.state.development_listdeck[-1]
                if chosen == "BUY_DEVELOPMENT_CARD" and view.player_id == seat
                else None
            )
            result = super().step(driver, view, action)
            after = driver.env._actual_vp()
            if before != after or (
                view.player_id == seat
                and (chosen.startswith(("BUILD_", "PLAY_")) or card is not None)
            ):
                event = {
                    "turn": view.context.turn_number,
                    "actor": view.player_id,
                    "action": chosen,
                    "target": action.target,
                    "total_vp": list(after),
                }
                if card is not None:
                    event["focal_draw"] = card
                actions.append(event)
            return result

    with patch.dict(matched.parent.arena, {"ChanceTape": TraceTape}):
        arm = "settlement" if kind == matched.parent.SETTLE else "card"
        replay = matched.original_continuation(
            driver, focal, pair["seed"], checkpoint[kind], root["target"]
        )
    recorded = pair[arm]
    assert panel["encode"](replay) == panel["encode"]({k: recorded[k] for k in replay})
    return {"winner": replay["winner"], "points": replay["points"], "events": actions}


def main():
    screen, _ = panel["read_rows"](HERE / "screen.jsonl.gz")
    paired, _ = panel["read_rows"](HERE / "pairs.jsonl.gz")
    schedules = {r["board"]: r for r in json.loads((HERE / "freeze.json").read_bytes())["schedule"]}
    roots = {r["board"]: r for r in screen}
    futures = {r["board"]: r["futures"] for r in paired}
    labels = json.loads((HERE / "summary.json").read_bytes())["examples"]
    output = {}
    for label, board in labels.items():
        want_card = label in ("override_gain", "missed_card_gain")
        seat = schedules[board]["seat"]
        pair = next(
            p
            for p in futures[board]
            if (p["card"]["winner"] == seat) == want_card
            and (p["settlement"]["winner"] == seat) != want_card
        )
        output[label] = {
            "board": board,
            "seat": seat,
            "target": roots[board]["target"],
            "seed": pair["seed"],
            **{
                arm: trace_case(roots[board], schedules[board], pair, kind)
                for arm, kind in (
                    ("settlement", matched.parent.SETTLE),
                    ("card", matched.parent.CARD),
                )
            },
        }
    panel["dump"](HERE / "cases.json", output)
    print("Replayed and matched the full outcomes of", len(output), "illustrative pairs.")


if __name__ == "__main__":
    main()
