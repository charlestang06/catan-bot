"""Create balanced physical-board schedules using the frozen four-player v8 arena."""

import runpy
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARENA = runpy.run_path(str(HERE.parent / "v8-expansion-choice/arena.py"))


def schedule(domain, count):
    if domain <= 0 or count <= 0 or count % 8 or count > 1000:
        raise ValueError(
            "Use a positive domain and a panel of 8 to 1000 boards balanced over eight cells"
        )
    environment = ARENA["corrected_game"]()
    slots = []
    for i in range(count):
        board = domain * 1000 + i
        seat = i // 2 % 4
        slots.append(
            {
                "board": board,
                "field": ("peers", "mixed")[i % 2],
                "seat": seat,
                "chance": ARENA["_key"](board, domain, seat),
                "layout": ARENA["layout"](environment.reset(board).board),
            }
        )
    assert len({s["layout"] for s in slots}) == count
    assert set(Counter((s["seat"], s["field"]) for s in slots).values()) == {count // 8}
    return slots
