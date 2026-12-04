from collections import Counter
from dataclasses import replace
from types import SimpleNamespace

from colonist_rl import v9_research
from colonist_rl.adapters import lanzenbrecher
from colonist_rl.contracts import Action, DecisionContext, TradeOffer
from colonist_rl.dynamic_market import Quote, QuoteRequest, TurnHistory
from colonist_rl.evaluation import evaluate_blocks
from colonist_rl.simulator import corrected_game


WOOD = (1, 0, 0, 0, 0)
ORE = (0, 0, 0, 0, 1)


def test_external_policy_uses_production_evaluator_and_closes_each_game(monkeypatch):
    from colonist_rl import v9_matches

    class Policy:
        def act(self, view):
            return view.legal_actions[0]

    seated, closed = [], []

    class Worker:
        def __init__(self, env, seed):
            self.env = env

        def seat(self, seat):
            seated.append(seat)
            self.player = seat
            return Policy()

        def state(self):
            return self.env.version

        def ordinary_step(self, before, action):
            assert self.env.version == before + 1

        def close(self, winner):
            closed.append(winner)
            return {str(self.player): {"decisions": 2}}

    monkeypatch.setattr(v9_matches, "LanzenTable", Worker)
    report = evaluate_blocks(board_seeds=[932418310], candidate="heuristic", max_game_steps=5,
                             opponent_lineup=["lanzenbrecher", "heuristic", "heuristic"])
    assert seated == [1, 2, 3, 0]
    assert closed == [None] * 4
    assert report["unresolved_games"] == 4
    assert all(str(p) in row["lanzenbrecher"] for p, row in zip(seated, report["outcomes"], strict=True))


def test_native_quote_maps_resources_and_respects_explicit_refusals(monkeypatch):
    env = corrected_game()
    setup = env.reset(seed=932418311)
    view = replace(setup, hand=WOOD,
                   context=DecisionContext("PLAY_TURN", 0, 0, 16, has_rolled=True, eligible_partners=(1, 2, 3)))
    replies = iter(([
        "offer", {"to": [1, 2], "give": {"lumber": 1}, "get": {"ore": 1}},
    ], ["confirm", {"partner": 2}]))
    calls = []

    def ask(seat, legal, **kwargs):
        calls.append((seat, legal, kwargs))
        return next(replies)

    player = lanzenbrecher.LanzenPlayer(SimpleNamespace(ask=ask, market_counts={0: Counter()}), 0)
    monkeypatch.setattr(player, "_menu", lambda: [(["end_turn"], Action("END_TURN"))])
    assert player.propose_quote(view, TurnHistory(2, declined=frozenset({(1, WOOD, ORE)}))) == QuoteRequest(
        (2,), WOOD, ORE
    )
    assert calls[0][2] == {"trades": {"offer": {"to": (1, 2, 3), "left": 2}}}
    quote = Quote("match", 16, 0, 0, (2,), WOOD, ORE)
    assert player.choose_partner(view, quote, (2,)) == 2
    assert calls[1][2]["pending"]["answers"] == {"2": "accept"}


def test_settlement_mirrors_one_trade_and_preserves_original_card_directions(monkeypatch):
    table = object.__new__(lanzenbrecher.LanzenTable)
    table.market_counts = {0: Counter(), 1: Counter()}
    sent = []
    monkeypatch.setattr(table, "_step", lambda seat, move, **kw: sent.append((seat, move, kw)))
    table.deal({"offer": None}, TradeOffer("trade", 0, 1, WOOD, ORE))
    assert sent == [
        (0, ["offer", {"to": [1], "give": {"lumber": 1}, "get": {"ore": 1}}], {"before": {"offer": None}}),
        (1, ["respond", {"accept": True}], {}),
        (0, ["confirm", {"partner": 1}], {}),
    ]
    assert table.market_counts == {0: {"settled_as_proposer": 1}, 1: {"settled_as_partner": 1}}


def test_shared_cache_binds_external_model_configuration_only_when_seated(monkeypatch):
    monkeypatch.setattr(v9_research, "identity", lambda: {"source": "adapter"})
    monkeypatch.setattr(lanzenbrecher, "identity", lambda: {"iterations": 16, "model": "pinned"})
    assert v9_research._lineup_identity(["v9"] * 3) == {"source": "adapter"}
    assert v9_research._lineup_identity(["v9", "lanzenbrecher", "v9"]) == {
        "source": "adapter", "lanzenbrecher": {"iterations": 16, "model": "pinned"},
    }
