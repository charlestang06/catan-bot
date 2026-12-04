from copy import deepcopy

import pytest

from colonist_rl import v9_research as research
from colonist_rl.beliefs import BeliefLedger
from colonist_rl.hand_forecast import ForecastLedger
from colonist_rl.hand_forecast_benchmark import BASKETS, apply, score_game
from colonist_rl.hand_forecast_collect import collect_forecasts
from colonist_rl.simulator import FourPlayerGame

GOALS = (((1, 1, 1, 1, 0), 1.2), ((0, 0, 0, 2, 3), 1.3))


def uncertain(**kwargs):
    ledger = ForecastLedger(known_hands={0: (0, 0, 0, 0, 0)}, totals=[0, 2, 2, 0], **kwargs)
    return ledger


def test_disclosure_persists_and_spending_consumes_bound():
    ledger = uncertain(disclosure=True)
    ledger.offer(1, (1, 0, 0, 0, 0), (0, 1, 0, 0, 0), GOALS)
    assert ledger.summaries()[1].lower[0] == 1
    ledger.apply_delta(1, (-1, 0, 0, 0, 0))
    assert ledger.summaries()[1].lower[0] == 0


def test_joint_union_retains_negative_dependence():
    ledger = ForecastLedger(known_hands={0: (1, 0, 0, 0, 0), 1: (0, 0, 0, 0, 0),
                                         2: (0, 0, 0, 0, 0)}, totals=[1, 0, 0])
    ledger.transfer(0, 1, 1)
    # Create an exact two-state correlated posterior over the two opponents.
    ledger._states = (((0,)*5, (1,0,0,0,0), (0,)*5), ((0,)*5, (0,)*5, (1,0,0,0,0)))
    ledger._weights = (.25, .75)
    assert ledger.predict([1], (1,0,0,0,0)) == .25
    assert ledger.predict([1,2], (1,0,0,0,0)) == 1


def test_no_reply_is_not_a_refusal_and_refusal_is_not_absence():
    ledger = uncertain(behavior=True)
    old = ledger.weights
    ledger.reply(1, (0,1,0,0,0), (1,0,0,0,0), None, GOALS)
    assert ledger.weights == old
    ledger.reply(1, (0,1,0,0,0), (1,0,0,0,0), False, GOALS)
    assert ledger.predict([1], (1,0,0,0,0)) > 0
    assert ledger.weights != old
    assert ledger.willingness[1][1] > 2


def test_strategic_discard_keeps_random_fallback_and_conservation():
    ledger = ForecastLedger(known_hands={0: (1,1,0,0,2)}, strategic=True)
    ledger.hidden_discard(0, 1, GOALS)
    assert len(ledger.particles) == 3
    assert all(sum(p[0]) == 3 for p in ledger.particles)
    assert all(w > 0 for w in ledger.weights)
    assert sum(ledger.weights) == pytest.approx(1)


def test_base_replay_matches_ledger_events_and_own_visibility():
    row = {'kind': 'STEAL', 'events': [[{'kind': 'STEAL', 'recipient': 1, 'actor': 2,
            'resource': None}]], 'totals': [0,1,3,0], 'own': [[0]*5]}
    ledger = uncertain()
    reference = BeliefLedger(known_hands={0: (0,)*5}, totals=[0,2,2,0])
    reference.random_draw(1, 2)
    reference.reconcile(row['totals'], 0, row['own'][0])
    apply(ledger, row, 0, [GOALS]*4)
    assert ledger.particles == reference.particles
    assert ledger.weights == reference.weights


def test_collection_preserves_actions_and_redacts_hidden_discards():
    def play():
        env = FourPlayerGame(corrected_topology=True)
        env.reset(873412901)
        for _ in range(12):
            env.step(env.observe().legal_actions[0])
        return [env._hand(p) for p in range(4)]
    plain = play()
    with collect_forecasts({'stride': 2}) as tapes:
        observed = play()
    assert observed == plain
    assert len(tapes) == 1
    assert len(tapes[0]['rows']) == 13
    scores = score_game(tapes[0], 'joint').result()
    assert scores['fixed_brier'] == 0
    assert len(BASKETS) == 25


def test_labels_cannot_affect_future_forecasts():
    with collect_forecasts({'stride': 1}) as tapes:
        env = FourPlayerGame(corrected_topology=True)
        env.reset(873412902)
        for _ in range(8):
            env.step(env.observe().legal_actions[0])
    original = score_game(tapes[0], 'all').result()
    changed = deepcopy(tapes[0])
    for row in changed['rows']:
        row['labels'] = [[9]*5]*4
    other = score_game(changed, 'all').result()
    # Calibration predicted sums are forecasts, independent of all labels.
    assert [b[1] for b in original['calibration_bins']] == [b[1] for b in other['calibration_bins']]
    assert original['fixed_brier'] != other['fixed_brier']


def test_research_forecast_configuration_and_cache_identity():
    from test_v9_research import spec
    manifest = spec()
    manifest['forecast'] = {'stride': 16}
    assert research.validate(manifest) == manifest
    manifest['forecast'] = {'stride': True}
    with pytest.raises(ValueError, match='stride'):
        research.validate(manifest)


def test_market_tape_distinguishes_unanswered_from_explicit_refusal():
    from colonist_rl.contracts import Action
    from colonist_rl.dynamic_market import Market
    with collect_forecasts({'stride': 20}) as tapes:
        env = FourPlayerGame(corrected_topology=True, cache_observations=True)
        view = env.reset(0)
        for _ in range(18):
            action = next((a for a in view.legal_actions if a.kind in ('ROLL', 'END_TURN')),
                          view.legal_actions[0])
            view = env.step(action).observation
        market = Market(env)
        quote = market.post(0, env.version, (1, 2), (1,0,0,0,0), (0,0,0,1,0))
        market.respond(quote, 1, Action('REJECT_TRADE', offer_id=quote.quote_id))
        market.expire(quote)
    rows = tapes[0]['rows']
    replies = [r['market'] for r in rows if r['kind'] == 'reply']
    assert len(replies) == 1 and replies[0]['seat'] == 1 and replies[0]['response'] is False
    assert rows[-1]['market']['unanswered'] == [2]
    score_game(tapes[0], 'joint')  # Exact stock-ledger replay, including market rows.


def test_forecast_tapes_have_separate_cache_binding(tmp_path, monkeypatch):
    from test_v9_research import block, spec
    monkeypatch.setattr(research, 'identity', lambda: {'source': 'frozen'})
    calls = []
    def worker(task):
        calls.append(task[1])
        return task[0], block(task[1])
    monkeypatch.setattr(research, '_worker', worker)
    ordinary = spec()
    recorded = {**ordinary, 'forecast': {'stride': 20}}
    cache = tmp_path / 'cache'
    research.run(ordinary, tmp_path / 'ordinary', cache=cache)
    result = research.run(recorded, tmp_path / 'recorded', cache=cache)
    assert result['cached_arm_blocks'] == 0
    assert all(c['forecast'] == {'stride': 20} for c in calls[-2:])
    resumed = research.run(recorded, tmp_path / 'recorded', cache=cache)
    assert resumed['computed_blocks'] == 0


def test_collection_does_not_change_hidden_event_gameplay():
    from colonist_rl.opponents import HeuristicPolicy
    def play():
        env = FourPlayerGame(corrected_topology=True, max_steps=250, cache_observations=True)
        env.reset(873412903)
        policies = [HeuristicPolicy(p) for p in range(4)]
        actions = []
        for _ in range(250):
            view = env.observe()
            action = policies[view.player_id].act(view)
            actions.append(action)
            result = env.step(action)
            if result.terminated or result.truncated:
                break
        return actions, [env._hand(p) for p in range(4)]
    plain = play()
    with collect_forecasts({'stride': 20}) as tapes:
        collected = play()
    assert plain == collected
    assert any(e['kind'] == 'STEAL' and e['resource'] is None
               for row in tapes[0]['rows'] for events in row['events'] for e in events)
    assert any(row['kind'] == 'DISCARD_RESOURCE' for row in tapes[0]['rows'])
    score_game(tapes[0], 'joint')
