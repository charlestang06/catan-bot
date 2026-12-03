"""Freeze board IDs from public starting maps before inspecting any policy outcomes."""

import json
from pathlib import Path

from colonist_rl.simulator import FourPlayerGame


def supplies(board):
    return {resource: sum(6 - abs(7 - tile.number) for tile in board.tiles
                          if tile.resource == resource and tile.number)
            for resource in ("WHEAT", "ORE")}


def freeze():
    game = FourPlayerGame(corrected_topology=True)
    cohorts = {"tournament_supply": [], "scarce": []}
    for board in range(198809000, 198809128):
        pips = supplies(game.reset(seed=board).board)
        wheat, ore = pips["WHEAT"], pips["ORE"]
        group = None
        if 12 <= wheat <= 14 and 9 <= ore <= 12:
            group = "tournament_supply"
        elif wheat < 12 or ore < 9:
            group = "scarce"
        if group and len(cohorts[group]) < 8:
            cohorts[group].append(board)
        if all(len(group) == 8 for group in cohorts.values()):
            break
    assert all(len(group) == 8 for group in cohorts.values())
    return {
        "baseline": "d8ce45fa", "engine": "ecf931181b9a65bb4116a2153fb78c16f1438e00",
        "seats": [0, 1, 2, 3], "chance_domain": 198807,
        "smoke_boards": [198806997, 198806998], "fresh_boards": list(range(198807000, 198807032)),
        "stratified_boards": sorted(sum(cohorts.values(), [])), "cohorts": cohorts,
        "confirmation_boards": list(range(198808000, 198808064)),
        "table": "hybrid",
        "design": "Exact original recipe (recipe); common fallback scorer among the original four (slate4); same scorer on four plus the next remaining ordinary recipe site (recipe5); same scorer on four plus the fallback nominee (fallback5). All arms share the physical-road/return policy, seat-four grant reorder and guarded midgame. Tie-break inside existing four before the extra site.",
        "primary_contrast": ["fallback5", "slate4"],
        "planned_comparisons": [["fallback5","recipe5"],["recipe5","slate4"],["slate4","recipe"],["fallback5","recipe"]],
        "endpoints": "Terminal wins paired on each of four seats, resample whole boards. Report new nominee usage, real returned pair, first spend, first and second post-setup point builds, target harbor settlement/use, decision wall time. Main 32 boards unselected. Secondary 8+8 selected only by initial public resource supply and reported separately.",
        "gate": "Run the disjoint 64-board confirmation if fallback5 chooses its extra site at least eight times on the 128 primary assignments, gains at least two net wins over slate4 and beats recipe5 as well as recipe in primary win count. Promote only if independent confirmation has positive lower 95% whole-board bound for fallback5 versus both slate4 and incumbent recipe. Treat professional fixtures and supply-stratified challenge as diagnostics only.",
        "tournament": {"roots": ["brazil-25","brazil-42","d1-1","d1-2","d1-3","d1-4"],
                       "initial_seeds": [198810000,198810001,198810002], "domains": [198810,198811],
                       "usage": "Both possible first-player prefixes on a single Brazilian board; each observed D1 first-pick prefix. Force just moves before the decision. Compare human-site inclusion and selections to original recipe; simulate matched continuations with three hybrid rotations and two chance tapes per root."},
    }


if __name__ == "__main__":
    print(json.dumps(freeze(), indent=2))
