from dataclasses import replace
from types import SimpleNamespace

from catan_bot.adapters.colonist.v13_live import LiveV13, _repeat_ask_exclusions
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import ZERO, Action, DecisionContext, Observation, PublicPlayer
from catan_bot.dynamic_market import QuoteRequest, TurnLedger

WOOD = (1, 0, 0, 0, 0)
BRICK = (0, 1, 0, 0, 0)
ORE_PAIR = (0, 0, 0, 0, 2)


def _position():
    return Observation(
        player_id=0, board=BoardSpec.standard(), rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 0, 0, 1, has_rolled=True, eligible_partners=(1, 2)),
        players=tuple(PublicPlayer(seat, 0, 2, 0) for seat in range(4)),
        hand=(1, 1, 0, 0, 0), development=ZERO, buildings=(), roads=(), robber_tile=0,
        legal_actions=(Action("END_TURN"),), bank=(18, 18, 18, 19, 18),
        development_cards_remaining=25,
    )


def test_exact_worker_reranks_instead_of_asking_twice_for_two_cards():
    view = _position()
    ledger = TurnLedger()
    ledger.submitted(view, QuoteRequest((1, 2), WOOD, ORE_PAIR))
    history = ledger.history_for(view)
    policy = LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None), None, None, None, None,
                     exact_offers=True, version="v13.1")
    policy._menu = lambda _: [["end_turn"]]
    requests = []
    replies = iter(({"ore": 1}, {"ore": 1, "grain": 1}))

    def request(*args, **kwargs):
        requests.append(kwargs["trades"]["offer"])
        return ["offer", {"to": [1, 2], "give": {"brick": 1}, "get": next(replies)}]

    policy._request = request
    assert policy._native_quote(view, history) == QuoteRequest((1, 2), BRICK, (0, 0, 0, 0, 1))
    assert requests[0]["left"] == 2
    blocked = requests[0]["attempted"]
    assert len(blocked) == 20
    assert {"to": [1, 2], "give": {"brick": 1}, "get": {"ore": 2}} in blocked
    assert all(sum(price["give"].values()) == 1 and sum(price["get"].values()) == 2
               for price in blocked)
    assert policy._native_quote(view, history) is None
    assert ledger.history_for(view) == history


def test_offer_limit_follows_position_and_turn_and_does_not_block_first_ask():
    view = _position()
    ledger = TurnLedger()
    ledger.submitted(view, QuoteRequest((1,), WOOD, BRICK))
    assert not _repeat_ask_exclusions(view, ledger.history_for(view))
    ledger.submitted(view, QuoteRequest((1,), WOOD, ORE_PAIR))
    refreshed = replace(view, context=replace(view.context, version=2))
    assert _repeat_ask_exclusions(refreshed, ledger.history_for(refreshed))
    changed = replace(view, hand=(0, 2, 0, 0, 0))
    assert not _repeat_ask_exclusions(changed, ledger.history_for(changed))
    later = replace(view, context=replace(view.context, turn_number=4))
    assert not _repeat_ask_exclusions(later, ledger.history_for(later))
