import json
from io import StringIO

from tools.audit_ranked_offers import posts, summarize

TERMS = {"give": [0, 1, 0, 0, 0], "receive": [0, 0, 0, 1, 0]}
PICK = {"kind": "policy_selected", "version": 7, "action": {"kind": "OFFER_TRADE", **TERMS}}
MENU = {
    "kind": "native_request",
    "payload": {
        "game_id": "g",
        "n": 3,
        "legal": [["cancel"], ["confirm", {"partner": 1}]],
        "state": {"offer": {"give": {"brick": 1}, "get": {"grain": 1}}},
    },
}
SALE = {
    "kind": "execution",
    "status": "committed",
    "action": {"kind": "FINALIZE_TRADE", "offer_id": "a", **TERMS},
}


def _ledger(willing=True, **extra):
    offer = {
        "proposer": "blue",
        "row_id": "a",
        **TERMS,
        "willing": [["red", [1, 2]]] if willing else [],
        **extra,
    }
    return {
        "kind": "visible_ledger",
        "ledger": {"players": [{"color": "blue", "guest": True}], "offers": [offer]},
    }


def _audit(*rows):
    timeline = iter(
        [
            {"url": "test"},
            {"kind": "worker", "worker": "w", "policy": "v13"},
            *({"worker": "w", **r} for r in rows),
        ]
    )
    details = StringIO()
    counts = summarize(posts(timeline), details)
    return counts, [json.loads(line) for line in details.getvalue().splitlines()]


def test_counts_once_per_post_with_retries_and_transient_willingness():
    confirm = {"kind": "native_reply", "payload": {"game_id": "g", "n": 3, "action": ["confirm"]}}
    counts, details = _audit(
        PICK,
        _ledger(),
        _ledger(False),
        MENU,
        confirm,
        MENU,
        confirm,
        {"kind": "policy_selected", "action": SALE["action"]},
        SALE,
        SALE,
        PICK,
        _ledger(),
        _ledger(False),
    )
    assert (
        counts["1:1"]
        == counts["total"]
        == {
            "posted": 2,
            "willing": 2,
            "menu": 1,
            "confirm": 1,
            "sale": 1,
            "revised_sale": 0,
            "cancel": 0,
        }
    )
    assert details[0]["sale"] and not details[1]["menu"]


def test_excludes_unposted_unrelated_rows_and_revised_prices():
    counts, _ = _audit(
        PICK,
        _ledger(proposer="red"),
        _ledger(give=[1, 0, 0, 0, 0]),
        PICK,
        _ledger(False),
        _ledger(row_id="b"),
        {**SALE, "action": {**SALE["action"], "give": [1, 0, 0, 0, 0]}},
        {**SALE, "action": {**SALE["action"], "offer_id": "b"}},
        {"kind": "worker", "policy": "v13.1"},
        PICK,
        _ledger(),
    )
    assert counts["total"]["posted"] == 1
    assert counts["total"]["willing"] == counts["total"]["sale"] == 0


def test_cancel_bound_to_native_request_does_not_imply_exchange():
    counts, _ = _audit(
        PICK,
        _ledger(),
        MENU,
        {"kind": "native_reply", "payload": {"game_id": "g", "n": 4, "action": ["confirm"]}},
        {"kind": "native_reply", "payload": {"game_id": "g", "n": 3, "action": ["cancel"]}},
        {**SALE, "status": "pending"},
    )
    assert counts["total"]["menu"] == counts["total"]["cancel"] == 1
    assert counts["total"]["confirm"] == counts["total"]["sale"] == 0


def test_revised_payment_requires_selected_worker_and_bound_price():
    counter = {"offer_id": "new", "proposer": 1, "give": TERMS["receive"], "receive": [0, 2, 0, 0, 0]}
    review = {"kind": "buyer_menu", "quote_id": "a", "counters": [counter]}
    action = {
        "kind": "ACCEPT_COUNTER_TRADE", "offer_id": "new", "partner": 1,
        "give": counter["receive"], "receive": counter["give"],
    }
    for fields in ({}, {"partner": 3}, {"offer_id": "other"}, {"give": TERMS["give"]}):
        selected = {**action, **fields}
        timeline = [
            {"url": "test"},
            {"kind": "worker", "worker": "w", "policy": "v13.1"},
            *({"worker": "w", **row} for row in (
                PICK, _ledger(), review, {"kind": "policy_selected", "action": selected},
                {**SALE, "action": selected},
            )),
        ]
        assert not list(posts(iter(timeline)))
        (post,) = posts(iter(timeline), policy="v13.1")
        assert post["revised_sale"] == (not fields)
        assert not post["sale"]
