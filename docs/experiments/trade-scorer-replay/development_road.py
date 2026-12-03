"""Check what frozen v5 does immediately after a road offer on five development games."""
from collections import Counter
import gzip
import json
from pathlib import Path
import pickle
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "second-tournament-replay"
sys.path.insert(0, str(OLD))

from colonist_rl.settlement_sites import connected_settlement_sites
from road_trade import RoadTradePolicy
from stac_native import evaluate, load_games
from trade_eval import _offer_record


def run():
    with gzip.open(OLD / "stac-planner-actions.jsonl.gz", "rt") as source:
        original = {r["id"]:r for r in map(json.loads, source)}
    expected = {(g,r["event_index"]):r for g,record in original.items()
                for r in record["trades"] if r["deployment_window"]}
    counts, details = Counter(), []
    seen = set()

    def visit(game, index, state, env, start, policies):
        key = (game, index)
        if key not in expected:
            return
        assert key not in seen
        seen.add(key)
        row = expected[key]
        view = env.observe()
        seat = view.player_id
        offer = RoadTradePolicy.propose(policies[seat], view)
        counts["first_windows"] += 1
        if row["primary_proposal"] is not None:
            assert _offer_record(offer) == row["primary_proposal"]
            counts["incumbent_preserved"] += 1
            return
        if offer is None:
            return
        counts["additional_offers"] += 1
        human = row["human_deal"]
        result = {"game":game, "event":index, "seat":seat, "offer":_offer_record(offer),
                  "human_completed":human, "conditional_follow_up":None}
        details.append(result)
        counts["extra_at_human_deal"] += human is not None
        counts["extra_matching_human_deal"] += human is not None and human == _offer_record(offer)
        # All actions and player-visible information in this sensitivity come
        # from a private copy; neither scorer nor continuation sees other hands.
        clone, actors = pickle.loads(pickle.dumps((env, policies)))
        recipient = clone.offer_trade(offer)
        response = actors[recipient.player_id].act(recipient)
        assert response in recipient.legal_actions
        accepts = [a for a in recipient.legal_actions if a.kind == "ACCEPT_TRADE"]
        result["ordinary_v5_recipient"] = response.kind
        counts["ordinary_v5_recipient_accepts"] += response.kind == "ACCEPT_TRADE"
        if not accepts:
            return
        counts["funded"] += 1
        clone.step(accepts[0])
        own_view = clone.observe()
        assert own_view.player_id == seat
        assert any(a.kind == "BUILD_ROAD" for a in own_view.legal_actions)
        action = actors[seat].act(own_view)
        assert action in own_view.legal_actions
        counts["first_"+action.kind] += 1
        result["conditional_follow_up"] = action.kind
        if action.kind == "BUILD_ROAD":
            clone.step(action)
            after = clone.observe(seat)
            connected = connected_settlement_sites(after.board, after.buildings, after.roads, seat)
            productive = sorted(v for v in connected if any(
                t.number and v in vertices for t,vertices in zip(after.board.tiles, after.board.tile_vertices)))
            result.update(edge=action.target, new_productive_sites=productive)
            counts["immediate_road_opens_productive_site"] += bool(productive)

    for game, record in load_games(sorted(original)).items():
        played = evaluate(game, record, None, visit=visit)
        assert played["stop_index"] == original[game]["stop_index"]
    assert seen == set(expected)
    return {"partition":"Previously scored five STAC Season 2 League 5 development games.",
            "interpretation":"Single decision and immediate next-action checks in copied native positions. "
            "Hypothetically execute affordable additional offers, including ones the simulated recipient rejected. "
            "Every historical score and outcome is excluded from the proposer.",
            "counts":dict(counts), "additional_offers":details}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
