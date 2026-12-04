from dataclasses import replace

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import (
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    Road,
)
from colonist_rl.dynamic_play import dynamic_v9_player
from colonist_rl.planner.contested_sites import LearnedContest, contests, denial_probability, model

END = Action("END_TURN")
SETTLE = Action("BUILD_SETTLEMENT", target=2)
ROAD = Action("BUILD_ROAD", target=1)
TRADE = Action("MARITIME_TRADE", give=(0, 0, 0, 0, 4), receive=(1, 0, 0, 0, 0))


def view(hand, actions, roads):
    return Observation(
        0,
        BoardSpec.from_hexes([(0, 0)], ["WHEAT"], [6]),
        RulesConfig(),
        DecisionContext("PLAY_TURN", 0, 0, 44, 14, True),
        (PublicPlayer(0, 3, sum(hand), 0), PublicPlayer(1, 4, 10, 0)),
        hand,
        ZERO,
        (),
        roads,
        0,
        (END, *actions),
    )


def test_prioritizes_affordable_road_and_then_completes_the_settlement():
    policy = LearnedContest()
    root = view((2, 2, 1, 1, 0), [ROAD], (Road(0, 0), Road(2, 1)))
    assert policy.choose(root, END) == ROAD
    follow = replace(root, roads=(*root.roads, Road(1, 0)), legal_actions=(END, SETTLE))
    assert policy.choose(follow, END) == SETTLE
    scarce = replace(root, hand=(1, 1, 1, 1, 0))
    assert policy.choose(scarce, END) == END
    assert policy.choose(replace(root, roads=(Road(0, 0),)), END) == END


def test_learned_risk_uses_public_rival_strength_and_excludes_blocked_or_exhausted_seats():
    root = view((1, 1, 1, 1, 0), [SETTLE], (Road(1, 0), Road(2, 1)))
    rich = contests(root, {2})[0]
    own, rival = root.players
    poor = contests(replace(root, players=(own, replace(rival, resource_count=0))), {2})[0]
    assert (
        denial_probability(rich.features)
        > model()["action_threshold"]
        > denial_probability(poor.features)
    )
    assert rich.direct_threat and rich.roads_needed == 0
    assert contests(replace(root, players=(own, replace(rival, settlements_left=0))), {2}) == []
    assert contests(replace(root, buildings=(Building(3, 1),)), {2}) == []


def test_prefers_the_equally_productive_site_a_rival_can_block_from_next_door():
    spare = Action("BUILD_SETTLEMENT", target=0)
    threatened = Action("BUILD_SETTLEMENT", target=1)
    root = view((1, 1, 1, 1, 0), [spare, threatened], (Road(0, 0), Road(2, 1)))
    assert not contests(root, {0})[0].direct_threat
    assert contests(root, {1})[0].direct_threat
    assert LearnedContest().choose(root, spare) == threatened


def test_bank_claim_expires_and_proven_wins_remain_protected(monkeypatch):
    root = view((0, 1, 1, 1, 4), [TRADE], (Road(1, 0), Road(2, 1)))
    policy = LearnedContest()
    assert policy.choose(root, END) == TRADE
    later = replace(
        root,
        context=replace(root.context, turn_number=18),
        roads=(Road(1, 0),),
        legal_actions=(END, SETTLE),
    )
    assert policy.choose(later, END) == END
    actor = dynamic_v9_player("v9-learned-contest").stock
    monkeypatch.setattr("colonist_rl.planner.v9.V9Policy.act", lambda self, view: END)
    monkeypatch.setattr(actor, "_safe", lambda view: True)
    assert actor.act(root) == END
    assert actor.contest.pending is None
    assert not actor.research_changes


def test_contest_presets_use_classic_moves_and_the_production_market():
    from colonist_rl.evaluation import evaluate_blocks
    from colonist_rl.planner.v9_presets import CONTEST_PRESETS, HUMAN_PROXY
    from colonist_rl.v9_research import validate

    for preset in CONTEST_PRESETS:
        lineup = [HUMAN_PROXY, "v9-direct-price", "v9-direct-price"]
        validate(
            {
                "version": 1,
                "role": "smoke",
                "hypothesis": "Verify classic settlement races",
                "reference": "stock",
                "arms": {"stock": "v9-direct-price", "test": preset},
                "boards": [901],
                "opponent_lineup": lineup,
                "max_game_steps": 18,
            }
        )
        rows = []
        report = evaluate_blocks(
            board_seeds=[901],
            candidate=preset,
            opponent_lineup=lineup,
            max_game_steps=18,
            on_game_end=rows.append,
        )
        assert report["candidate_identity"] == f"public-planner-v9+{preset}+purchase-market-v1"
        assert report["opponent_lineup_identities"][0] == HUMAN_PROXY
        assert len(rows) == 4
        assert all(
            {"settlement_claims", "research_changes", "focal_multi_recipient_offers"} <= row.keys()
            for row in rows
        )
