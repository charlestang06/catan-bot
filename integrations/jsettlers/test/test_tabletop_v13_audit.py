import json
from copy import deepcopy
from pathlib import Path

import pytest
from check_tabletop_run import counts, native_worker_stats
from check_tabletop_v13 import RESOURCES, V13, review_outcome, verify, verify_market_action


def price_state():
    players = [{"seat": seat, "hand": dict.fromkeys(RESOURCES, 0), "development": {"knight": seat}, "vp": seat}
               for seat in range(4)]
    players[2]["hand"]["ore"] = 3
    players[0]["hand"]["grain"] = 1
    players[3]["hand"]["lumber"] = 1
    return {"players": players, "bank": {"ore": 16, "grain": 18, "lumber": 18, "wool": 19, "brick": 19},
            "prompt": "pick_partner", "on_turn": 2, "current": 2,
            "offer": {"from": 2, "give": {"ore": 1}, "get": {"grain": 1}, "to": [0, 3],
                      "answers": {"0": "accept", "3": "counter"},
                      "counters": {"3": {"give": {"ore": 2}, "get": {"lumber": 1}}}}}


def test_scored_revision_matches_four_wallets():
    before = price_state()
    after = deepcopy(before) | {"offer": None, "prompt": "main"}
    after["players"][2]["hand"].update({"ore": 1, "lumber": 1})
    after["players"][3]["hand"].update({"ore": 2, "lumber": 0})
    original, revised = ["confirm", {"partner": 0}], ["confirm", {"partner": 3}]
    menu = {"state": before, "legal": [original, revised, ["cancel"]]}
    review = {"native": original, "selected": revised, "status": "selected_v11", "rows": 6}
    actual = {"action": revised}
    assert review_outcome(review, menu, actual, after) == "revised"
    bad = deepcopy(after)
    bad["players"][1]["hand"]["ore"] += 1
    with pytest.raises(ValueError, match="changes a bystander"):
        review_outcome(review, menu, actual, bad)
    with pytest.raises(ValueError, match="factual referee decision"):
        review_outcome(review, menu, {"action": ["cancel"]}, after)


def test_only_unaffordable_counters_keep_native_without_a_review(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from tabletop_worker import score_choice

    state = price_state()
    state["offer"]["counters"]["3"]["give"] = {"ore": 4}
    native = ["confirm", {"partner": 0}]
    decision = {"state": state, "legal": [native, ["cancel"]]}
    assert score_choice(None, decision, native, None) == (native, None)


def test_changed_withdrawal_does_not_pay_and_original_exact():
    before = price_state()
    after = deepcopy(before) | {"offer": None, "prompt": "main"}
    original, revised = ["confirm", {"partner": 0}], ["confirm", {"partner": 3}]
    menu = {"state": before, "legal": [original, revised, ["cancel"]]}
    review = {"native": revised, "selected": ["cancel"], "status": "selected_v11", "rows": 4}
    assert review_outcome(review, menu, {"action": ["cancel"]}, after) == "unpaid"
    after["players"][2]["hand"].update({"ore": 2, "grain": 1})
    after["players"][0]["hand"].update({"ore": 1, "grain": 0})
    assert verify_market_action(original, before, after) == "original"
    with pytest.raises(ValueError, match="withdrawal moved cards"):
        review_outcome(review, menu, {"action": ["cancel"]}, after)


def test_completed_referee_and_worker_pin_each_changed_step():
    before = price_state()
    after = deepcopy(before) | {"offer": None, "prompt": "main"}
    for state in (before, after):
        for p in state["players"]:
            p["hand_size"] = sum(p["hand"].values())
    cancel = ["cancel"]
    legal = [["confirm", {"partner": 0}], ["confirm", {"partner": 3}], cancel]
    seats = [{"seat": seat, "agent": V13 if seat == 2 else "native",
              "decisions": 1, "fallbacks": 0, "resyncs": 0, "expired_trades": 0, "failures": [],
              "needs": "truth", "observe": True, "lean": False} for seat in range(4)]
    result = {"seats": seats, "moves": 1}
    game = {"game_id": "test"}
    final = game | {"type": "after", "winner": 2, "vp": [6, 6, 10, 4], "state": after,
                    "result": result, "truncated": False, "final_resource_totals": counts(after)}
    records = [game | {"type": "before", "ruleset": {"bank_shortage": "rulebook", "player_trading": "rulebook",
                        "offer_limit": None, "counteroffers": True}, "players": 4, "state": before},
               game | {"type": "decide", "n": 0, "seat": 2, "legal": legal, "state": before},
               game | {"type": "step", "n": 0, "seat": 2, "action": cancel}, final]
    receipts = [final | {"type": "osp-result", "gaps": 0},
                game | {"type": "stats", "seat": 2, "fair": True, "lost": False, "decisions": 1, "searches": 1,
                        "iterations": 256, "patches": 0, "fallbacks": 0, "rebuilds": 0,
                        "resyncs": 0, "resyncs_asked": 0},
                game | {"type": "v13-tabletop-review", "n": 0, "seat": 2, "native": legal[1], "selected": cancel,
                        "status": "selected_v11", "rows": 4},
                game | {"type": "v13-tabletop-stats", "seat": 2, "finished": True, "selected_v11": 1, "value_rows": 4}]
    text = "\n".join(map(json.dumps, receipts))
    result = verify(records, text, expected_v13=1)
    assert result["changed_actual_closures"] == {"unpaid": 1} and result["scored_rows"] == 4
    with pytest.raises(ValueError, match="duplicate scored"):
        verify(records, text + "\n" + json.dumps(receipts[2]), expected_v13=1)


def test_native_stats_bind_health_iterations_and_bridge_decisions():
    seats = [{"seat": 2, "decisions": 10}]
    stats = {"game_id": "closed", "seat": 2, "decisions": 10, "searches": 3, "iterations": 768,
             "fair": True, "lost": False, "fallbacks": 0, "patches": 0, "rebuilds": 0, "resyncs": 0, "resyncs_asked": 0}
    assert native_worker_stats([stats], seats, "closed") == [
        {"seat": 2, "decisions": 10, "searches": 3, "iterations": 768}
    ]
    for change in ({"game_id": "foreign"}, {"iterations": 767}, {"fallbacks": 1}, {"decisions": 9}, {"fair": False}):
        with pytest.raises(ValueError, match="healthy fair"):
            native_worker_stats([stats | change], seats, "closed")
    with pytest.raises(ValueError, match="repeated"):
        native_worker_stats([stats, stats], seats, "closed")


@pytest.fixture
def observer_module(monkeypatch):
    root = Path(__file__).resolve().parents[3]
    monkeypatch.syspath_prepend(str(root / "integrations/lanzenbrecher"))
    monkeypatch.syspath_prepend(str(root / "integrations/jsettlers"))
    import tabletop_observer

    return tabletop_observer


def test_actor_projection_is_invariant_to_private_rival_wallets(observer_module):
    baseline = price_state()
    altered = deepcopy(baseline)
    for p in altered["players"]:
        if p["seat"] != 2:
            p.update(hand={"lumber": 15}, development={"monopoly": 2}, vp=88)
    a = observer_module.seat_state(baseline, 2)
    b = observer_module.seat_state(altered, 2)
    assert a == b
    assert a["players"][2]["hand"] == baseline["players"][2]["hand"]
    assert a["bank"] == baseline["bank"] and a["offer"] == baseline["offer"]
    assert all(p["hand"] is p["development"] is p["vp"] is None for p in a["players"] if p["seat"] != 2)


def test_observer_reconstructs_without_bystander_steal_or_purchase_type(observer_module, monkeypatch):
    captured = []
    monkeypatch.setattr(observer_module.Session, "step", lambda self, msg: captured.append(msg))
    observer = observer_module.PublicTable.__new__(observer_module.PublicTable)
    observer.seat = 2
    observer.step({"n": 10, "seat": 1, "action": ["move_robber", {"hex": [0, 0], "victim": 0}],
                   "result": {"stolen": "ore"}, "state": price_state()})
    observer.step({"n": 11, "seat": 1, "action": ["buy_development"],
                   "result": {"card": "knight"}, "state": price_state()})
    observer.step({"n": 12, "seat": 2, "action": ["buy_development"], "result": {"card": "victory_point"}})
    assert all("state" not in raw for raw in captured)
    assert captured[0]["result"] == {"stolen": "unknown"}
    assert captured[1]["result"] == {}
    assert captured[2]["result"] == {"card": "victory_point"}
