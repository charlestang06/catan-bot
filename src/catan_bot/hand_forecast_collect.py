"""Read-only forecast tapes attached to the shared production research runner."""
from contextlib import contextmanager
from dataclasses import asdict
from unittest.mock import patch

from .dynamic_market import Market
from .opponents import HeuristicPolicy
from .planner.v9_trade import _sample_hands
from .simulator import FourPlayerGame


@contextmanager
def collect_forecasts(config):
    """Record visible events separately from labels; policies retain stock views.

    Market posts/replies are public in this synthetic benchmark. Ordinary events
    use each observer's simulator redaction (not a shared omniscient event log).
    """
    games = []
    original_reset = FourPlayerGame.reset
    original_step = FourPlayerGame.step
    original_post = Market.post
    original_respond = Market.respond
    original_offer = FourPlayerGame.offer_trade
    original_close = Market._close

    def record(env, kind, market=None, force=False):
        tape = env._forecast_tape
        events = [[asdict(e) for e in env._events[p][env._forecast_cursor[p]:]]
                  for p in range(4)]
        env._forecast_cursor = [len(e) for e in env._events]
        sample = force or env.version % config['stride'] == 0
        # All four own hands are observer-private inputs, never shared by replay.
        own = [list(env.observe(p).hand) for p in range(4)]
        row = {'kind': kind, 'version': env.version, 'events': events,
               'own': own, 'totals': [sum(h) for h in own]}
        if market is not None:
            row['market'] = market
        if sample:
            views = [env.observe(p) for p in range(4)]
            row['goals'] = [[(list(c), w) for c, w in HeuristicPolicy()._goals(v)] for v in views]
            row['bounded'] = [{str(q): _sample_hands(v, q) for q in range(4) if q != p}
                              for p, v in enumerate(views)]
            from .hand_forecast import supplies
            from .hand_forecast_benchmark import BASKETS

            row['stock_joint'] = [
                {str(q): [sum(w for state, w in zip(ledger._states, ledger.weights)
                             if supplies(state[q], basket)) for basket in BASKETS]
                 for q in range(4) if q != p}
                for p, ledger in enumerate(env._ledgers)]
            # Detached evaluation labels, read after all visible inputs are built.
            row['labels'] = [list(env._hand(p)) for p in range(4)]
        tape['rows'].append(row)

    def reset(env, seed=0, **kwargs):
        result = original_reset(env, seed, **kwargs)
        env._forecast_tape = {'board': seed, 'rows': []}
        env._forecast_cursor = [0] * 4
        games.append(env._forecast_tape)
        record(env, 'reset', force=True)
        return result

    def step(env, action):
        if env._pending is not None and not getattr(env, '_forecast_in_settlement', False):
            quote = env._pending
            record(env, 'reply', {'proposer': quote.proposer, 'audience': [quote.recipient],
                   'give': list(quote.give), 'receive': list(quote.receive), 'id': quote.offer_id,
                   'seat': quote.recipient, 'response': action.kind == 'ACCEPT_TRADE'}, force=True)
        result = original_step(env, action)
        record(env, action.kind, force=action.kind in {'DISCARD_RESOURCE', 'REJECT_TRADE'})
        return result

    def terms(quote):
        return {'proposer': quote.proposer, 'audience': list(quote.audience),
                'give': list(quote.give), 'receive': list(quote.receive), 'id': quote.quote_id}

    def post(market, *args, **kwargs):
        quote = original_post(market, *args, **kwargs)
        record(market.game, 'posted', terms(quote), force=True)
        return quote

    def respond(market, quote, seat, action):
        # Record willingness before first-accept settlement could transfer cards.
        # Validation is performed before recording; unanswered seats get no row.
        if action not in market.response_view(quote, seat).legal_actions:
            raise ValueError('illegal forecast-tape response')
        record(market.game, 'reply', {**terms(quote), 'seat': seat,
               'response': action.kind == 'ACCEPT_TRADE'}, force=True)
        return original_respond(market, quote, seat, action)

    def offer(env, quote, **kwargs):
        result = original_offer(env, quote, **kwargs)
        # Non-market single directed invitations (e.g. heuristic opponents).
        if not getattr(env, '_forecast_in_settlement', False):
            record(env, 'direct_posted', {'proposer': quote.proposer,
                   'audience': [quote.recipient], 'give': list(quote.give),
                   'receive': list(quote.receive), 'id': quote.offer_id}, force=True)
        return result

    def close(market, kind, seat=None):
        if market.active is not None:
            record(market.game, 'closed_' + kind, {**terms(market.active),
                   'unanswered': [p for p in market.active.audience if p not in market._replies]},
                   force=kind == 'no_partner')
        return original_close(market, kind, seat)

    # Settlement's directed offer duplicates a public post, so skip it.
    original_settle = Market._settle
    def settle(market, *args):
        market.game._forecast_in_settlement = True
        try:
            return original_settle(market, *args)
        finally:
            market.game._forecast_in_settlement = False

    with patch.object(FourPlayerGame, 'reset', reset), patch.object(FourPlayerGame, 'step', step), \
         patch.object(FourPlayerGame, 'offer_trade', offer), patch.object(Market, 'post', post), \
         patch.object(Market, 'respond', respond), patch.object(Market, '_close', close), \
         patch.object(Market, '_settle', settle):
        yield games
