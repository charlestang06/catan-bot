"""Purchase, timing and public information checks on prior recorded menus."""

import gzip
import json
import runpy
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import RESOURCES, Road
from colonist_rl.planner import PlannerPolicy

HERE = Path(__file__).resolve().parent
POLICY = runpy.run_path(str(HERE / "candidate.py"))
selective = POLICY["ConditionalCardPlanner"]
forecast = POLICY["forecast"]


@pytest.fixture(scope="module")
def positions():
    archive = HERE.parents[1] / "v8-expansion-choice/card-forks/boards.jsonl.gz"
    with gzip.open(archive, "rt") as stream:
        rows = [json.loads(line) for line in stream]
    return {
        r["board"]: (view_from_dict(r["observation"]), r["settlement_vertex"])
        for r in rows
        if "observation" in r
    }


@pytest.mark.parametrize(("board", "accept"), [(997431000, True), (997431006, False)])
def test_one_original_menu_action_per_opportunity_including_repeated_calls(
    positions, board, accept
):
    view, target = positions[board]
    player = selective()
    stock = PlannerPolicy()
    assert player.trade_identity == stock.trade_identity
    assert player.propose(view) == stock.propose(view)
    decision = player.act(view)
    assert any(decision is move for move in view.legal_actions)
    assert (decision.kind == "BUY_DEVELOPMENT_CARD") == accept
    assert len(player.opportunities) == player.stats["eligible"] == 1
    assert player.opportunities[0]["forecast"]["target"] == target
    assert player.stats["fired"] == len(player.decisions) == int(accept)
    same = replace(view, legal_actions=tuple(replace(move) for move in view.legal_actions))
    assert player.act(same) is next(move for move in same.legal_actions if move == decision)
    assert len(player.opportunities) == player.stats["eligible"] == 1


def test_first_veto_consumes_opportunity_and_certified_win_preserves_it(positions, monkeypatch):
    slow, slow_site = positions[997431006]
    quick, quick_site = positions[997431000]

    def settlement(view, site):
        return next(
            a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT" and a.target == site
        )

    def stock(policy, view):
        move = settlement(view, slow_site if view is slow else quick_site)
        policy._finisher.certified_action = move if certify else None
        return move

    monkeypatch.setattr(PlannerPolicy, "act", stock)
    certify = True
    player = selective()
    assert player.act(slow) is settlement(slow, slow_site)
    assert not player.opportunities and player.stats["protected_win"] == 1
    certify = False
    assert player.act(slow) is settlement(slow, slow_site)
    assert player.opportunities[0]["forecast"]["reason"] == "slow_recovery"
    assert forecast(quick, quick_site)["accept"]
    assert player.act(quick) is settlement(quick, quick_site)
    assert len(player.opportunities) == 1 and not player.decisions


def test_public_one_road_race_and_immediate_denial(positions):
    view, site = positions[997431013]
    initial = forecast(view, site)
    assert initial["accept"] and initial["safe_by_two"] * 2 == initial["paths"]
    assert initial["one_road_rivals"] == [2] and not initial["direct_rivals"]
    # Disclose a feasible road + settlement for seat 2. Its turn precedes our next one.
    hand = (2, 2, 1, 1, 0)
    players = tuple(
        replace(p, resource_count=sum(hand)) if p.player_id == 2 else p for p in view.players
    )
    beliefs = tuple(
        replace(b, lower=hand, upper=hand, expected=hand, exact=True, variance=(0,) * 5)
        if b.player_id == 2
        else b
        for b in view.beliefs
    )
    projected = replace(view, players=players, beliefs=beliefs)
    funded = forecast(projected, site)
    assert funded["pay_by_two"] == initial["pay_by_two"]
    assert funded["reason"] == "one_road_race" and funded["safe_by_two"] == 0
    inconsistent = tuple(
        replace(p, resource_count=sum(hand) + 1) if p.player_id == 2 else p for p in players
    )
    unknown = forecast(replace(projected, players=inconsistent), site)
    assert unknown["reason"] == "unknown_rival_hand" and unknown["unknown_hand_rivals"] == [2]
    direct = forecast(replace(view, roads=(*view.roads, Road(36, 2))), site)
    assert direct["reason"] == "direct_rival" and direct["direct_rivals"] == [2]
    exhausted = tuple(
        replace(p, settlements_left=0) if p.player_id == 2 else p for p in projected.players
    )
    assert forecast(replace(projected, players=exhausted), site)["accept"]


def test_ports_require_ownership_and_blocked_production_respects_city_level(positions):
    view, site = positions[997431013]
    # Vertex 40 already gives 2:1 brick. The 2:1 sheep port at target 28 is unowned.
    assert forecast(replace(view, hand=(1, 3, 2, 1, 1)), site)["pay_now"] == 32
    assert forecast(replace(view, hand=(1, 1, 4, 1, 1)), site)["pay_now"] == 0
    city = next(b for b in view.buildings if b.level == 2)
    index = next(
        i
        for i, tile in enumerate(view.board.tiles)
        if tile.number and city.vertex in view.board.tile_vertices[i]
    )
    desert = next(i for i, tile in enumerate(view.board.tiles) if not tile.number)
    board = POLICY["board_production"](view.board)
    tile = view.board.tiles[index]
    clear, _ = POLICY["_economy"](replace(view, robber_tile=desert), board, city.owner)
    blocked, _ = POLICY["_economy"](replace(view, robber_tile=index), board, city.owner)
    units = sum(
        b.level
        for b in view.buildings
        if b.owner == city.owner and b.vertex in view.board.tile_vertices[index]
    )
    hits = np.cumsum(POLICY["ROLLS"][:, :8] == tile.number, axis=1)
    assert hits.any() and units >= 2
    expected = np.zeros_like(blocked)
    expected[:, 1:, RESOURCES.index(tile.resource)] = units * hits
    np.testing.assert_array_equal(clear - blocked, expected)
