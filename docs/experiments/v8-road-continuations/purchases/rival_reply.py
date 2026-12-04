"""First differing rival decision and exact terminal purchase on the changed award game."""

import argparse
import json
from collections import Counter
from dataclasses import asdict
from unittest.mock import patch

from chooser import PurchaseActor
from experiment import HERE, ROADS

from colonist_rl.contracts import DEVELOPMENT_CARDS
from colonist_rl.planner import PlannerPolicy


def semantic(payload):
    return {
        k: v
        for k, v in payload.items()
        if k != "offer_id" and v is not None and (k not in ("give", "receive") or any(v))
    }


def state(view):
    return {
        "seat": view.player_id,
        "hand": list(view.hand),
        "public_scores": [p.victory_points for p in view.players],
        "actual_own_score": view.own_victory_points,
        "own_development": dict(zip(DEVELOPMENT_CARDS, view.development, strict=True)),
        "award_holder": next((p.player_id for p in view.players if p.has_longest_road), None),
    }


def one(slot, root, active, expected):
    contexts = {}
    purchases = []
    terminal = {}
    rival_points = []

    class Observe(ROADS.ARENA["ChanceTape"]):
        def step(self, driver, view, action):
            inspect = view.context.version >= root
            if inspect:
                contexts[view.context.version] = {
                    "state": state(view),
                    "played": semantic(asdict(action)),
                    "kind": view.context.kind,
                    "legal": [semantic(asdict(a)) for a in view.legal_actions],
                }
            before = state(view) if action.kind == "BUY_DEVELOPMENT_CARD" or inspect else None
            initial_points = driver.env._actual_vp()[0] if inspect else None
            result = super().step(driver, view, action)
            if inspect and view.context.turn_number <= 70:
                actual = driver.env._actual_vp()[0]
                if initial_points != actual:
                    rival_points.append(
                        {
                            "turn": view.context.turn_number,
                            "version": view.context.version,
                            "actor": view.player_id,
                            "action": semantic(asdict(action)),
                            "before": initial_points,
                            "after": actual,
                            "visible_before": view.players[0].victory_points,
                            "visible_after": result.observation.players[0].victory_points,
                        }
                    )

            if action.kind == "BUY_DEVELOPMENT_CARD":
                after = state(driver.env.observe(view.player_id))
                before_cards = Counter(before["own_development"])
                after_cards = Counter(after["own_development"])
                delta = after_cards - before_cards
                assert sum(delta.values()) == 1
                purchases.append(
                    {
                        "turn": view.context.turn_number,
                        "seat": view.player_id,
                        "draw_index": len(purchases) + 1,
                        "card": next(iter(delta)),
                        "score_before": before["actual_own_score"],
                        "score_after": after["actual_own_score"],
                    }
                )
            if result.terminated:
                terminal.update(
                    {
                        "turn": view.context.turn_number,
                        "version": view.context.version,
                        "action": semantic(asdict(action)),
                        "before": before,
                        "after": state(driver.env.observe(view.player_id)),
                    }
                )
            return result

    actor = PurchaseActor() if active else PlannerPolicy()
    with patch.dict(ROADS.ARENA, {"ChanceTape": Observe}):
        end, events, _ = ROADS.game(slot, actor, native_stock=not active)
    assert ROADS.result(end) == expected
    return events, contexts, purchases, terminal, end, rival_points


def annotated(event, contexts, other):
    version, turn, seat, tag, payload = event
    ctx = contexts.get(version if tag == "act" else version + 1)
    out = {
        "version": version,
        "turn": turn,
        "seat": seat,
        "event": tag,
        "decision": semantic(payload),
    }
    if ctx:
        out["observed_at"] = ctx["kind"]
        out["acting_view_before_action"] = ctx["state"]
        if tag == "offer":
            out["recipient_response"] = ctx["played"]
        if tag == "act" and other[3] == "act" and seat == other[2]:
            out["other_choice_also_legal"] = semantic(other[4]) in ctx["legal"]
    return out


def reconstruct():
    row = next(
        r for r in ROADS.read_rows(HERE / "screen-games.jsonl.gz") if r["board"] == 811352005
    )
    slot = {k: row[k] for k in ROADS.SLOT}
    v = row["root"]["version"]
    seat = slot["seat"]
    histories = [one(slot, v, arm == "candidate", row[arm]) for arm in ("stock", "candidate")]
    left, right = histories
    assert left[4]["deck"] == right[4]["deck"] and all(
        a == b for a, b in zip(left[4]["rolls"], right[4]["rolls"])
    )
    assert [e for e in left[0] if e[0] < v] == [e for e in right[0] if e[0] < v]
    streams = [[e for e in h[0] if e[0] > v and e[2] != seat] for h in histories]
    normalized = lambda e: (*e[1:4], semantic(e[4]))
    i = next(j for j, (a, b) in enumerate(zip(*streams)) if normalized(a) != normalized(b))
    a, b = streams[0][i], streams[1][i]
    diff = {
        "matching_rival_decisions_before": i,
        "stock": annotated(a, left[1], b),
        "candidate": annotated(b, right[1], a),
    }
    material = [
        [
            e
            for e in events
            if e[3] == "act" and e[4]["kind"] not in {"END_TURN", "ROLL", "REJECT_TRADE"}
        ]
        for events in streams
    ]
    j = next(j for j, (a, b) in enumerate(zip(*material)) if normalized(a) != normalized(b))
    ma, mb = material[0][j], material[1][j]
    material_diff = {
        "matching_rival_material_actions_before": j,
        "stock": annotated(ma, left[1], mb),
        "candidate": annotated(mb, right[1], ma),
    }
    # Index labels are a postgame check on who took faces of the same initial shuffled deck.
    for a, b in zip(left[2], right[2]):
        assert a["draw_index"] == b["draw_index"] and a["card"] == b["card"]
    last = right[2][-1]
    assert (
        right[3]["action"]["kind"] == "BUY_DEVELOPMENT_CARD"
        and right[3]["before"]["seat"] == right[4]["winner"]
    )
    assert last["turn"] == right[3]["turn"] == 70 and last["card"] == "VICTORY_POINT"
    common_deck_event = next((c for c in left[2] if c["draw_index"] == last["draw_index"]), None)
    return {
        **slot,
        "root_version": v,
        "matched_deck": left[4]["deck"],
        "common_rolls": min(len(h[4]["rolls"]) for h in histories),
        "first_different_rival_event": diff,
        "first_different_rival_material_action": material_diff,
        "seat_zero_score_changes_through_turn70": {"stock": left[5], "candidate": right[5]},
        "stock_terminal": left[3],
        "candidate_terminal": right[3],
        "finishing_card_draw": last,
        "same_deck_index_in_stock": common_deck_event,
        "stock_purchases_from_decision": [p for p in left[2] if p["turn"] >= row["root"]["turn"]],
        "candidate_purchases_from_decision": [
            p for p in right[2] if p["turn"] >= row["root"]["turn"]
        ],
        "stock_trace": left[4]["trace"],
        "candidate_trace": right[4]["trace"],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    result = reconstruct()
    path = HERE / "rival-reply.json"
    if args.mode == "run":
        ROADS.dump(path, result)
    else:
        assert ROADS.encode(result) == ROADS.encode(json.loads(path.read_bytes()))
    print(result["first_different_rival_event"], result["finishing_card_draw"], flush=True)


if __name__ == "__main__":
    main()
