from dataclasses import replace

from colonist_rl.v10_competing_sellers import competitive_reply
from test_v9_trade_market import red_trade_views  # noqa: F401


def test_competition_respects_current_invitation(red_trade_views):
    view = red_trade_views[0]
    reject, accept = view.legal_actions
    assert competitive_reply(view, reject) in (reject, accept)
    stale = replace(view, legal_actions=(reject, replace(accept, offer_id="old")))
    assert competitive_reply(stale, reject) is reject
