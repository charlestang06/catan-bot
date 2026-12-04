from dataclasses import replace

import pytest

from colonist_rl.contracts import Action, HandPosterior
from colonist_rl.dynamic_counteroffers import CounterMarket
from colonist_rl.dynamic_market import Market
from colonist_rl.hand_forecast import ForecastLedger
from colonist_rl.hand_forecast_benchmark import apply
from colonist_rl.hand_forecast_collect import collect_forecasts
from colonist_rl.opponents import HeuristicPolicy, public_recipe_goals
from colonist_rl.simulator import FourPlayerGame

WOOD = (1, 0, 0, 0, 0)
BRICK = (0, 1, 0, 0, 0)
SHEEP = (0, 0, 1, 0, 0)
WHEAT = (0, 0, 0, 1, 0)
ORE = (0, 0, 0, 0, 1)


def market_game(seats=()):
    game = FourPlayerGame(corrected_topology=True, cache_observations=True)
    view = game.reset(0, forecast_seats=seats)
    for _ in range(18):
        action = next((a for a in view.legal_actions if a.kind in ("ROLL", "END_TURN")),
                      view.legal_actions[0])
        view = game.step(action).observation
    return game


def test_weighted_posterior_conditioning_and_correlated_union():
    posterior = HandPosterior((2, 7), ((WOOD, BRICK), (BRICK, WOOD)), (.2, .8))
    assert posterior.marginal(2) == ((WOOD, .2), (BRICK, .8))
    assert posterior.marginal(2, WOOD) == ((WOOD, 1.),)
    assert posterior.marginal(2, SHEEP) == ()
    assert posterior.supply_probability([7], WOOD) == .8
    assert posterior.supply_probability([7, 2], WOOD) == 1.


def test_optional_observers_keep_stock_summaries_and_explicit_reply_counts():
    stock = market_game()
    game = market_game([0, 2])
    for p in range(4):
        view = game.observe(p)
        assert replace(view, hand_posterior=None) == stock.observe(p)
        assert (view.hand_posterior is not None) == (p in (0, 2))
    market = Market(game, profile="first_accept")
    quote = market.post(0, game.version, (2, 3), SHEEP, ORE)
    market.respond(quote, 2, Action("ACCEPT_TRADE", offer_id=quote.quote_id))
    # Immediate settlement converts the accepted quote into engine moves, without
    # generating a second post/reply or interpreting the silent invitee as a refusal.
    assert game.forecast_metrics()["public_posts"] == 1
    assert game.forecast_metrics()["explicit_replies"] == 1
    for ledger in game._hand_forecasts.ledgers.values():
        assert ledger.willingness[2] == [3., 2.]
        assert ledger.willingness[3] == [2., 2.]
    game.reset(0)
    assert game.forecast_metrics() == {} and game.observe().hand_posterior is None


def test_direct_offers_record_a_single_post_and_reply():
    from colonist_rl.contracts import TradeOffer
    game = market_game([1])
    game.offer_trade(TradeOffer("direct", 0, 1, WOOD, WHEAT))
    game.step(Action("REJECT_TRADE", offer_id="direct"))
    metrics = game.forecast_metrics()
    assert (metrics["public_posts"], metrics["explicit_replies"]) == (1, 1)


def test_private_counter_evidence_stays_between_sender_and_owner():
    game = market_game(range(4))
    market = CounterMarket(game)
    quote = market.post(0, game.version, (2, 3), SHEEP, ORE)
    # A different legal price from seat 2 that owner 0 can fund.
    counter = market.counter(quote, 2, ORE, WOOD)
    market.reject_counter(quote, 0, counter)
    ledgers = game._hand_forecasts.ledgers
    for p in (1, 3):
        assert ledgers[p].willingness[0] == [2., 2.]
    for p in (0, 2):
        assert ledgers[p].willingness[0][1] > 2.


def test_live_tracks_the_frozen_replay_after_hidden_card_events():
    # Compare with the independent offline update path on a single cost-limited
    # prefix. The stock policy selects actions, including hidden discards and steals.
    seed, observer = 873412903, 0
    stock_player = [HeuristicPolicy(p) for p in range(4)]
    reference = ForecastLedger(player_count=4, seed=seed, disclosure=True,
                               strategic=True, behavior=True)
    hidden_discards = concealed_steals = 0
    with collect_forecasts({"stride": 25}) as tapes:
        game = FourPlayerGame(corrected_topology=True, cache_observations=True)
        game.reset(seed, forecast_seats=[observer])
        for _ in range(240):
            pre = game.observe()
            action = stock_player[pre.player_id].act(pre)
            result = game.step(action)
            row = tapes[0]["rows"][-1]
            goals = [public_recipe_goals(pre.players, pre.buildings, p) for p in range(4)]
            apply(reference, row, observer, goals)
            posterior = game.observe(observer).hand_posterior
            assert posterior.states == reference._states
            assert posterior.weights == pytest.approx(reference.weights)
            hidden_discards += sum(e["kind"] == "DISCARD" and e["resource"] is None
                                   for e in row["events"][observer])
            concealed_steals += sum(e["kind"] == "STEAL" and e["resource"] is None
                                    for e in row["events"][observer])
            if hidden_discards and concealed_steals:
                break
            if result.terminated:
                break
    assert hidden_discards and concealed_steals


@pytest.mark.parametrize(("policy", "opponents", "forecast_offsets"), [
    ("v9-hand-forecast", ["v9", "v10-hand-forecast", "v9"], (0, 2)),
    ("v10", ["v10-stock-hands", "v10-joint-hand-forecast", "v9"], (2,)),
    ("v10-ladder-forecast", ["v10-ladder", "v10-stock-hands", "v10-hand-forecast"], (0, 3)),
    ("v10-ladder", ["v10-hand-forecast", "v10-pilot", "v9-hand-forecast"], (1, 3)),
])
def test_production_worker_rotates_forecasting_opponent_and_focal_seats(
    monkeypatch, policy, opponents, forecast_offsets
):
    from colonist_rl import v9_research as research

    monkeypatch.setenv('PYTHONHASHSEED', '917406')
    # Allow every rotated seat to receive an observation during setup.
    binding = {'identity': research.identity(), 'board': 873402395,
               'policy': policy, 'opponents': opponents, 'max_game_steps': 24}
    _, block = research._worker((research.digest(binding), binding))
    for row in block['rows']:
        seat = row['seat']
        assert row['hand_tracker']['observers'] == sorted((seat + offset) % 4 for offset in forecast_offsets)
        assert row['hand_tracker']['snapshots'] > 0
