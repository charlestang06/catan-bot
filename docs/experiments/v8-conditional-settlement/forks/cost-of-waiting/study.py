"""Audit actual site payouts and card plays while exactly reproducing three archived positions."""

import gzip
import json
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from colonist_rl.contracts import DEVELOPMENT_CARDS, RESOURCES

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import study as forks

PLAY = {"PLAY_KNIGHT_CARD": "KNIGHT", "PLAY_ROAD_BUILDING": "ROAD_BUILDING",
        "PLAY_YEAR_OF_PLENTY": "YEAR_OF_PLENTY", "PLAY_MONOPOLY": "MONOPOLY"}
BaseTape = forks.arena["ChanceTape"]


def payout(view, number, site, bank, before, after):
    """The native engine drops all payouts of a resource when the bank cannot cover it."""
    paid = [Counter() for _ in range(4)]
    at_site = Counter()
    buildings = {b.vertex: b for b in view.buildings}
    for idx, (tile, vertices) in enumerate(zip(view.board.tiles, view.board.tile_vertices, strict=True)):
        if idx == view.robber_tile or tile.number != number or not tile.resource:
            continue
        for vertex in vertices:
            b = buildings.get(vertex)
            if b:
                paid[b.owner][tile.resource] += b.level
                if vertex == site:
                    at_site[tile.resource] += b.level
    blocked = {r for r, available in zip(RESOURCES, bank, strict=True) if sum(p[r] for p in paid) > available}
    for seat in range(4):
        expected = [paid[seat][r] if r not in blocked else 0 for r in RESOURCES]
        actual = [a-b for a, b in zip(after[seat], before[seat], strict=True)]
        assert actual == expected, (view.context.turn_number, number, expected, actual)
    return {"paid": {r: n for r, n in at_site.items() if r not in blocked},
            "short": {r: n for r, n in at_site.items() if r in blocked},
            "level": buildings[site].level}


def audit(row, slot):
    seat, target = row["seat"], row["target"]
    start = row["observation"]["observation"]["context"]["turn_number"]
    tapes = {}

    class ReplayTape(BaseTape):
        def __init__(self, seed, driver, **kwargs):
            super().__init__(seed, driver, **kwargs)
            self.arm = None
            self.trace = {"rolls": [], "actions": []}
            self.tracked = seed != slot["chance"]

        def step(self, driver, view, action):
            if not self.tracked:
                return super().step(driver, view, action)
            if self.arm is None:
                self.arm = "card" if action.kind == forks.CARD else "settlement"
                if self.arm == "settlement":
                    assert action.kind == forks.SETTLE and action.target == target
                tapes[(self.seed, self.arm)] = self.trace
            turn = view.context.turn_number
            early = turn <= start + 8
            roll = action.kind == "ROLL" and early
            purchase = self.arm == "card" and action.kind == forks.CARD and view.player_id == seat and early
            if roll and self.arm == "settlement":
                before = [driver.env._hand(i) for i in range(4)]
                bank = tuple(driver.env.game.state.resource_freqdeck)
                assert view.bank is None or view.bank == bank
            if purchase:
                deck = tuple(driver.env.game.state.development_listdeck)
            result = super().step(driver, view, action)
            if roll:
                roll_turn, number = self.rolls[-1]
                assert roll_turn == turn
                event = {"turn": turn, "number": number}
                if self.arm == "settlement":
                    after = [driver.env._hand(i) for i in range(4)]
                    event.update(payout(view, number, target, bank, before, after))
                self.trace["rolls"].append(event)
            if purchase:
                assert tuple(driver.env.game.state.development_listdeck) == deck[:-1]
                card = deck[-1]
                self.trace["actions"].append({"version": view.context.version, "turn": turn, "act": "buy",
                    "type": card, "prior_copies": view.development[DEVELOPMENT_CARDS.index(card)]})
            if self.arm == "card" and view.player_id == seat and early:
                if action.kind in PLAY:
                    self.trace["actions"].append({"version": view.context.version, "turn": turn,
                                                  "act": "play", "type": PLAY[action.kind]})
                elif action.kind == forks.SETTLE and action.target == target:
                    self.trace["actions"].append({"version": view.context.version, "turn": turn,
                                                  "act": "target"})
            if result.terminated:
                self.trace["end"] = turn
            return result

    with patch.dict(forks.arena, {"ChanceTape": ReplayTape}):
        reproduced = forks.collect(slot)
    assert forks.encode(reproduced) == forks.encode(row)
    futures = []
    for f in row["futures"]:
        seed = f["seed"]
        a, b = [tapes[(seed, arm)] for arm in ("settlement", "card")]
        actions = b["actions"]
        acquired = next((e for e in actions if e["act"] == "target"), None)
        site = f["card"]["site"]
        acquired_by_two = bool(site and site["status"] == "exact_focal" and site["turn"] <= start + 8)
        assert bool(acquired) == acquired_by_two
        if acquired:
            assert acquired["turn"] == site["turn"]
        stop = min(start + 8, a["end"], b["end"], acquired["turn"] if acquired else start + 8)
        common = [(r["turn"], r["number"]) for r in b["rolls"] if r["turn"] <= stop]
        rolls = [r for r in a["rolls"] if (r["turn"], r["number"]) in common and r["turn"] <= stop]
        eligible = []
        for action in actions:
            if action["turn"] > stop or action["act"] == "target":
                break
            # Beyond a divergent stock finish, same-turn action ordering is incomparable.
            if action["turn"] == a["end"]:
                break
            eligible.append(action)
        bought = eligible[0]
        assert bought["act"] == "buy" and bought["turn"] == start
        same = [e for e in eligible[1:] if e["type"] == bought["type"]]
        plays = [e for e in same if e["act"] == "play"]
        # Preserve ambiguity over the identity of copies of a type. The newly bought
        # copy cannot be played on its purchase turn. Exhaustion proves it was used.
        remaining_others = bought["prior_copies"]
        definitely_played = False
        for event in same:
            if event["act"] == "buy":
                remaining_others += 1
            else:
                remaining_others -= 1
                if remaining_others < 0:
                    assert event["turn"] > start
                    definitely_played = True
        matched_after_root = any(e["turn"] > start for e in plays)
        if bought["type"] == "VICTORY_POINT":
            use = "passive_point"
        elif definitely_played:
            use = "definite"
        elif matched_after_root:
            use = "ambiguous"
        elif plays:
            use = "old_copy_only"
        else:
            use = "no_matching_play"
        futures.append({
            "seed": seed, "stop_turn": stop, "card": bought["type"], "prior_copies": bought["prior_copies"],
            "card_actions_before_settlement": eligible[1:], "matching_play_status": use,
            "card_acquired_target_by_two": acquired_by_two, "acquired_turn": acquired["turn"] if acquired else None,
            "stock_site_rolls": rolls, "winners": {arm: f[arm]["winner"] for arm in forks.ARMS},
        })
    return {"board": row["board"], "seat": seat, "target": target, "start": start, "futures": futures}


def aggregate(row):
    counts, cards, used, resources = Counter(), Counter(), Counter(), Counter()
    for f in row["futures"]:
        cards[f["card"]] += 1
        used[f["matching_play_status"]] += 1
        counts["acquired_by_two"] += f["card_acquired_target_by_two"]
        counts["stock_wins"] += f["winners"]["settlement"] == row["seat"]
        counts["card_wins"] += f["winners"]["card"] == row["seat"]
        counts["at_least_one_paid"] += any(r["paid"] for r in f["stock_site_rolls"])
        counts["common_rolls"] += len(f["stock_site_rolls"])
        counts["paid_rolls"] += sum(bool(r["paid"]) for r in f["stock_site_rolls"])
        counts["short_cards"] += sum(sum(r["short"].values()) for r in f["stock_site_rolls"])
        for r in f["stock_site_rolls"]:
            resources.update(r["paid"])
    return {"board": row["board"], **counts, "cards": dict(cards), "use": dict(used), "paid_resources": dict(resources)}


def main():
    lock = json.loads((HERE.parent / "freeze.json").read_bytes())
    assert lock["identity"] == forks.identity()
    assignments = {s["board"]: s for s in lock["schedule"]}
    source = json.loads((HERE.parent / "summary.json").read_bytes())
    raw = gzip.decompress((HERE.parent / "boards.jsonl.gz").read_bytes())
    assert source["journal_sha256"] == forks.sha(raw)
    selected = set(source["examples"].values())
    assert len(selected) == 3
    forks._configure_worker()
    rows = []
    for row in map(json.loads, raw.splitlines()):
        if row["board"] in selected:
            rows.append(audit(row, assignments[row["board"]]))
    results = {"parent_journal_sha256": forks.sha(raw), "examples": source["examples"],
               "by_board": [aggregate(r) for r in rows], "traces": rows}
    out = HERE / "results.json"
    if out.exists():
        assert json.loads(out.read_bytes()) == results
    else:
        forks.dump(out, results)
    print(results["by_board"])


if __name__ == "__main__":
    main()
