"""Public marginal point-affordance encoding and opt-in actor contracts."""

from copy import deepcopy
from dataclasses import replace

import pytest
import torch
from torch.nn import functional as F

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import Action, Building, DecisionContext, Observation, PublicPlayer, Road


def point_view(*, hand=(5, 1, 1, 0, 0), roads=None, buildings=()):
    if roads is None:
        roads = (Road(0, 10),)
    return Observation(
        10,
        BoardSpec.from_hexes(((0, 0),)),
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 10, 10, 1, has_rolled=True),
        tuple(PublicPlayer(i, 0, 0, 0) for i in (10, 20, 30, 40)),
        hand,
        (0, 0, 0, 0, 0),
        buildings,
        roads,
        0,
        (
            Action("MARITIME_TRADE", give=(4, 0, 0, 0, 0), receive=(0, 0, 0, 1, 0)),
            Action("END_TURN"),
        ),
    )


def feature(view, index=0):
    from colonist_rl.point_affordance import point_affordance_feature

    return point_affordance_feature(view, view.legal_actions[index])


def test_trade_completing_connected_settlement_has_full_marginal_affordance():
    observation = point_view()
    assert feature(observation).tolist() == [1.0]
    assert feature(observation, 1).tolist() == [0.0]


def test_partial_gap_reduction_uses_fraction_of_missing_cards():
    observation = point_view(hand=(5, 0, 0, 0, 0))
    assert feature(observation)[0].item() == pytest.approx(1 / 3)
    no_progress = replace(
        observation,
        legal_actions=(
            replace(observation.legal_actions[0], receive=(0, 0, 0, 0, 1)),
            observation.legal_actions[1],
        ),
    )
    assert feature(no_progress).tolist() == [0.0]
    already_affordable = replace(observation, hand=(5, 1, 1, 1, 0))
    assert feature(already_affordable).tolist() == [0.0]


def test_city_gap_counts_only_an_owned_upgrade_site_with_city_piece():
    observation = point_view(hand=(4, 0, 0, 2, 2), roads=(), buildings=(Building(0, 10),))
    city_trade = replace(observation.legal_actions[0], receive=(0, 0, 0, 0, 1))
    observation = replace(observation, legal_actions=(city_trade, observation.legal_actions[1]))
    assert feature(observation).tolist() == [1.0]
    exhausted = replace(
        observation,
        players=(replace(observation.players[0], cities_left=0), *observation.players[1:]),
    )
    assert feature(exhausted).tolist() == [0.0]
    foreign_site = replace(observation, buildings=(Building(0, 20),))
    assert feature(foreign_site).tolist() == [0.0]


def test_settlement_requires_public_site_piece_and_own_post_roll_turn():
    observation = point_view()
    assert feature(replace(observation, roads=(Road(0, 20),))).tolist() == [0.0]
    assert feature(replace(observation, buildings=(Building(0, 20),))).tolist() == [0.0]
    no_piece = replace(
        observation,
        players=(replace(observation.players[0], settlements_left=0), *observation.players[1:]),
    )
    assert feature(no_piece).tolist() == [0.0]
    for context in (
        replace(observation.context, has_rolled=False),
        replace(observation.context, kind="TRADE_RESPONSE"),
        replace(observation.context, actor=20),
        replace(observation.context, turn_owner=20),
    ):
        assert feature(replace(observation, context=context)).tolist() == [0.0]


def test_present_exchange_handles_unknown_bank_without_mutation_and_rejects_bad_menu():
    observation = point_view()
    original = deepcopy(observation)
    assert feature(replace(observation, bank=(0, 0, 0, 0, 0))).tolist() == [1.0]
    assert observation == original
    from colonist_rl.point_affordance import point_affordance_feature

    with pytest.raises(ValueError, match="legal"):
        point_affordance_feature(observation, Action("ACCEPT_TRADE"))
    overspend = replace(
        observation,
        legal_actions=(
            replace(observation.legal_actions[0], give=(6, 0, 0, 0, 0)),
            observation.legal_actions[1],
        ),
    )
    with pytest.raises(ValueError, match="spend"):
        feature(overspend)


def test_equal_but_distinct_action_is_not_the_original_legal_root():
    from colonist_rl.point_affordance import point_affordance_feature

    observation = point_view()
    clone = replace(observation.legal_actions[0])
    assert clone == observation.legal_actions[0]
    assert clone is not observation.legal_actions[0]
    with pytest.raises(ValueError, match="legal"):
        point_affordance_feature(observation, clone)


def test_bank_menu_computes_site_eligibility_once_per_observation(monkeypatch):
    from colonist_rl import point_affordance
    from colonist_rl.policy import (
        GraphPolicy,
        consequence_from_legacy,
        point_affordance_from_consequence,
    )

    observation = point_view()
    legal = observation.legal_actions
    observation = replace(
        observation,
        legal_actions=(
            legal[0],
            replace(legal[0], receive=(0, 1, 0, 0, 0)),
            replace(legal[0], receive=(0, 0, 1, 0, 0)),
            legal[1],
        ),
    )
    original_count = point_affordance.connected_settlement_site_count
    counts = []

    def counted(view):
        counts.append(1)
        return original_count(view)

    monkeypatch.setattr(point_affordance, "connected_settlement_site_count", counted)
    parent = consequence_from_legacy(GraphPolicy(16))
    variant = point_affordance_from_consequence(parent)
    with torch.no_grad():
        variant.point_affordance.weight.fill_(1)
    before = parent(observation)
    after = variant(observation)
    torch.testing.assert_close(after.logits - before.logits, torch.tensor([1.0, 0.0, 0.0, 0.0]))
    assert len(counts) == 1


def test_point_branch_matches_batched_forward_and_receives_first_gradient():
    from colonist_rl.policy import (
        GraphPolicy,
        consequence_from_legacy,
        point_affordance_from_consequence,
    )

    variant = point_affordance_from_consequence(consequence_from_legacy(GraphPolicy(16)))
    views = (point_view(), point_view(hand=(5, 0, 0, 0, 0)), point_view(roads=()))
    memories = (None, torch.linspace(-0.1, 0.1, 16), None)
    batched = variant.forward_many(views, memories)
    for view, memory, result in zip(views, memories, batched):
        scalar = variant(view, memory)
        torch.testing.assert_close(result.logits, scalar.logits)
        torch.testing.assert_close(result.memory, scalar.memory)
        torch.testing.assert_close(result.value, scalar.value)
    loss = F.cross_entropy(variant(views[0]).logits[None], torch.tensor([0]))
    loss.backward()
    gradient = variant.point_affordance.weight.grad
    assert gradient is not None and torch.isfinite(gradient).all()
    assert gradient.abs().sum().item() > 0


def test_zero_start_scalar_branch_copies_parent_and_changes_only_bank_logits():
    from colonist_rl.policy import (
        GraphPolicy,
        consequence_from_legacy,
        point_affordance_from_consequence,
    )

    torch.manual_seed(17)
    parent = consequence_from_legacy(GraphPolicy(16)).eval()
    with torch.no_grad():
        parent.consequence.weight.copy_(torch.linspace(-0.4, 0.4, 34)[None])
    rng = torch.get_rng_state().clone()
    variant = point_affordance_from_consequence(parent)
    assert torch.equal(rng, torch.get_rng_state())
    assert not variant.training
    assert torch.count_nonzero(variant.point_affordance.weight) == 0
    for name, original in parent.named_parameters():
        copied = dict(variant.named_parameters())[name]
        assert torch.equal(original, copied)
        assert original.data_ptr() != copied.data_ptr()

    observation = point_view()
    before, after = parent(observation), variant(observation)
    for field in ("logits", "memory", "value"):
        assert torch.equal(getattr(before, field), getattr(after, field))
    with torch.no_grad():
        variant.point_affordance.weight.fill_(2)
    shifted = variant(observation)
    torch.testing.assert_close(shifted.logits - before.logits, torch.tensor([2.0, 0.0]))
    assert torch.equal(shifted.memory, before.memory)
    assert torch.equal(shifted.value, before.value)


def test_strict_point_affordance_architecture_and_checkpoint_roundtrip(tmp_path):
    from colonist_rl.policy import (
        GraphPolicy,
        consequence_from_legacy,
        point_affordance_from_consequence,
        policy_architecture,
        policy_from_architecture,
    )
    from colonist_rl.training import load_checkpoint, save_checkpoint

    parent = consequence_from_legacy(GraphPolicy(16))
    variant = point_affordance_from_consequence(parent)
    architecture = {
        "kind": "graph_consequence_point_affordance_v1",
        "hidden_size": 16,
        "feature_schema": "public-consequence-v1",
        "feature_set": "hand_recipe",
        "point_affordance_schema": "public-point-affordance-v1",
    }
    assert policy_architecture(variant) == architecture
    assert type(policy_from_architecture(architecture)) is type(variant)
    for malformed in (
        {**architecture, "point_affordance_schema": "future"},
        {**architecture, "feature_set": "hand_recipe_and_connectivity"},
        {**architecture, "extra": 1},
        {key: value for key, value in architecture.items() if key != "point_affordance_schema"},
    ):
        with pytest.raises(ValueError, match="architecture|schema|feature"):
            policy_from_architecture(malformed)
    with pytest.raises(ValueError, match="hand_recipe"):
        point_affordance_from_consequence(
            consequence_from_legacy(GraphPolicy(16), feature_set="hand_recipe_and_connectivity")
        )
    path = tmp_path / "point.pt"
    save_checkpoint(path, variant, steps=0)
    loaded, state = load_checkpoint(path)
    assert policy_architecture(loaded) == architecture == state["architecture"]
    assert all(
        torch.equal(value, loaded.state_dict()[key]) for key, value in variant.state_dict().items()
    )
    del state["policy_state"]["point_affordance.weight"]
    torch.save(state, path)
    with pytest.raises(RuntimeError, match="point_affordance.weight"):
        load_checkpoint(path)
