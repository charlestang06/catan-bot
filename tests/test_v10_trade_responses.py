from dataclasses import replace

from colonist_rl.contracts import Action
from colonist_rl.dynamic_play import dynamic_v9_player
from colonist_rl.v10_trade_responses import price_reply

from test_v9_trade_market import red_trade_views  # noqa: F401


def test_return_sellers_consume_only_the_exact_offer(red_trade_views):
    view = red_trade_views[0]
    reject, accept = view.legal_actions
    stale = replace(view, legal_actions=(reject,replace(accept, offer_id="obsolete")))
    assert price_reply(stale, reject, 0.26) is reject
    for name in ("v10-next-seller","v10-liquid-seller"):
        player = dynamic_v9_player(name)
        assert player.act(view) in view.legal_actions
        assert player.act(stale) is reject
        assert player.act(stale) != Action("ACCEPT_TRADE")
