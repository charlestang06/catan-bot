import json
from collections import Counter
from dataclasses import asdict, replace
from io import StringIO

from catan_bot.adapters.observation_io import observation_to_dict
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import (
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    Road,
)
from tools import audit_v13_1_replays as audit

OFFER = Action("OFFER_TRADE", give=(1, 0, 0, 0, 0), receive=(0, 0, 0, 0, 1))
END = Action("END_TURN")


def _view(*actions):
    return Observation(
        0,
        BoardSpec.from_hexes([(0, 0)], ["WHEAT"], [8]),
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 5, has_rolled=True, eligible_partners=(1, 2, 3)),
        tuple(PublicPlayer(i, 4, n, 0) for i, n in enumerate((6, 4, 0, 0))),
        (2, 2, 1, 1, 0),
        ZERO,
        (Building(0, 0), Building(4, 1)),
        (Road(0, 0), Road(2, 1)),
        0,
        (*actions, END),
    )


def _rows(view, action):
    return (
        {"kind": "policy_observation", "worker": "w", "observation": observation_to_dict(view)},
        {
            "kind": "policy_selected",
            "worker": "w",
            "version": view.context.version,
            "action": asdict(action),
        },
    )


def _audit(*rows):
    counts = Counter()
    details = StringIO()
    header = {"url": "example"}
    worker = {"kind": "worker", "policy": "v13", "worker": "w"}
    audit.audit(iter((header, worker, *rows)), counts, details)
    return counts, [json.loads(line) for line in details.getvalue().splitlines()]


def test_play_and_urgent_offer_are_separate_archived_decisions():
    road = Action("BUILD_ROAD", 1)
    view = _view(road, OFFER)
    counts, changes = _audit(*_rows(view, OFFER), *_rows(_view(road), END))
    assert counts["offer_changed"] == counts["play_changed"] == 1
    assert [row["route"] for row in changes] == ["urgent_road", "play"]
    assert all(row["candidate"] == json.loads(json.dumps(asdict(road))) for row in changes)
    assert all(row["worker"] == "w" and row["version"] == 5 for row in changes)


def test_only_verified_original_prices_enter_future_history(monkeypatch):
    observed = []

    def refine(view, history, native):
        assert OFFER not in view.legal_actions
        observed.append(history)

    monkeypatch.setattr(audit, "select_quote", refine)
    view = _view(OFFER)
    receipt = {"kind": "execution", "version": 5, "worker": "w", "action": asdict(OFFER)}
    counts, details = _audit(
        *_rows(view, OFFER),
        {**receipt, "evidence": []},
        *_rows(view, OFFER),
        {**receipt, "evidence": ["visible offer row-1"]},
        *_rows(view, OFFER),
    )
    assert counts["verified_posts"] == 1
    assert [history.remaining for history in observed] == [3, 3, 2]
    assert (1, OFFER.give, OFFER.receive) in observed[-1].attempted
    assert all(r["candidate"] is None for r in details)


def test_proven_routes_and_unmatched_versions_are_not_candidates():
    menu, selection = _rows(_view(Action("BUILD_ROAD", 1)), END)
    counts, details = _audit(
        menu,
        {**selection, "version": 4},
        menu,
        {"kind": "proven_finish", "worker": "w", "version": 5},
        selection,
        {"kind": "worker", "worker": "w", "policy": "v13.1"},
        menu,
        selection,
    )
    assert not details
    assert counts == {"unmatched": 1, "protected_finish": 1}


def test_opening_comparison_preserves_original_selection():
    native = Action("BUILD_ROAD", 0)
    view = replace(
        _view(native),
        context=DecisionContext("BUILD_INITIAL_ROAD", 0, 0, 1),
        legal_actions=(native,),
    )
    counts, details = _audit(*_rows(view, native))
    assert counts == {"opening_compared": 1}
    assert not details
