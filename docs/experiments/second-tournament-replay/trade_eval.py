"""Frozen positive-deal and next-event agreement at verified tournament observations.

The caller must supply strictly prefix-derived actor observations, exact legal menus,
complete visible state, and an observed next decision. An ordinary next decision is
not evidence that nobody proposed a trade. Never pass a censored next event as None.
"""
from collections import Counter, defaultdict
from itertools import combinations_with_replacement
from math import isfinite
from statistics import median
from time import perf_counter_ns

import numpy as np

from colonist_rl.board import RulesConfig
from colonist_rl.contracts import RESOURCES, TradeOffer, resource_vector
from colonist_rl.planner.goal_trade import can_propose_goal_trade, propose_goal_trade
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.trades import validate_trade_offer


PRIMARY = 'public-planner-v5+protected-pricing-v1'
LEGACY = 'one-card-goal-trade'
UNIFORM = 'uniform-affordable-1-or-2-for-1'
NO_OFFER = 'no-offer'
POLICIES = (PRIMARY, LEGACY, UNIFORM, NO_OFFER)
UNIT = tuple(tuple(int(i == j) for i in range(len(RESOURCES))) for j in range(len(RESOURCES)))


def _table_context(view):
    ctx = view.context
    ids = {p.player_id for p in view.players}
    if ids != {0, 1, 2, 3} or len(view.players) != 4 or view.rules != RulesConfig.standard() or view.board.version != 'hex-v1':
        return 'outside_standard_four_player_rules'
    if view.schema_version != 1 or view.player_id not in ids or ctx.actor != view.player_id:
        return 'not_acting_observer'
    own = next(p for p in view.players if p.player_id == view.player_id)
    if sum(resource_vector(view.hand)) != own.resource_count:
        return 'own_hand_count_mismatch'
    return None


def _ordinary_reason(view):
    reason = _table_context(view)
    if reason:
        return reason
    ctx = view.context
    if ctx.kind not in ('TURN', 'PLAY_TURN') or ctx.turn_owner != ctx.actor or not ctx.has_rolled:
        return 'outside_rolled_own_turn'
    if ctx.offer is not None or ctx.free_roads or ctx.discard_remaining:
        return 'unresolved_forced_action_or_offer'
    if not any(a.kind == 'END_TURN' for a in view.legal_actions):
        return 'no_end_turn_in_exact_menu'
    eligible = ctx.eligible_partners
    if len(set(eligible)) != len(eligible) or any(p not in {0,1,2,3} or p == ctx.actor for p in eligible):
        return 'invalid_partner_menu'
    return None


def _offer_record(offer):
    if offer is None:
        return None
    return {'partner': offer.recipient, 'give': list(offer.give), 'receive': list(offer.receive)}


def _uniform_domain(view):
    """Public proposer legality, without peeking at the recipient's hand."""
    terms = set()
    for size in (1, 2):
        for choices in combinations_with_replacement(range(len(RESOURCES)), size):
            give = tuple(choices.count(i) for i in range(len(RESOURCES)))
            if all(n <= h for n,h in zip(give,view.hand)):
                terms.update((give, unit) for i,unit in enumerate(UNIT) if not give[i])
    return terms, set(view.context.eligible_partners)


def _observed_label(view, offer):
    if offer is None:
        return None
    if not isinstance(offer, TradeOffer) or offer.proposer != view.player_id:
        return 'label_not_oriented_to_active_seat'
    if offer.recipient not in {p.player_id for p in view.players} or offer.recipient == view.player_id:
        return 'unknown_or_self_counterparty'
    try:
        give, receive = resource_vector(offer.give), resource_vector(offer.receive)
    except (ValueError, TypeError):
        return 'invalid_resource_baskets'
    if not sum(give) or not sum(receive):
        return 'empty_resource_basket'
    if any(g > h for g,h in zip(give,view.hand)):
        return 'completed_deal_unaffordable_from_verified_hand'
    # A broadcast settlement or deal outside this planner’s price family remains
    # a miss; leaving it out would inflate conditional human-deal agreement.
    return None


def _prediction(policy, view):
    start = perf_counter_ns()
    offer = policy(view)
    elapsed = (perf_counter_ns()-start)/1_000_000
    if offer is not None and not validate_trade_offer(offer,view,view.context):
        raise ValueError('frozen proposer emitted an invalid offer for its observation')
    return offer,elapsed


def _match(offer, human):
    pos = human is not None
    dispatched = offer is not None
    terms = bool(pos and dispatched and (offer.give,offer.receive) == (human.give,human.receive))
    partner = bool(pos and dispatched and offer.recipient == human.recipient)
    return {'dispatch': float(dispatched), 'next_event_agreement': float(dispatched == pos),
            'executed_terms_match': float(terms) if pos else None,
            'executed_partner_match': float(partner) if pos else None,
            'executed_deal_match': float(terms and partner) if pos else None}


def score_trades(view, *, game_id, event_index, observed_next_offer=None, human_action_kind=None):
    """Score one rolled-turn decision, with seeds fixed before the human label is used.

    `observed_next_offer` is the actually executed next domestic exchange, oriented
    to the current turn owner. Its ID is immaterial. `None` means a verified next
    ordinary action. It does not describe actual offer/rejection behavior.
    """
    if not isinstance(game_id,str) or not game_id or type(event_index) is not int or event_index<0:
        raise ValueError('an opaque game ID and nonnegative event index are required')
    result = {'game_id':game_id,'event_index':event_index,'actor':view.player_id,'turn':view.context.turn_number,
              'human_action_kind':human_action_kind,'eligible':False}
    reason = _ordinary_reason(view)
    if reason:
        return {**result,'reason':reason}
    planner = PlannerPolicy()
    identity = f'{planner.identity}+{planner.trade_identity}'
    if identity != PRIMARY:
        raise ValueError(f'Expected frozen {PRIMARY}, loaded {identity}')
    primary, primary_ms = _prediction(planner.propose,view)
    legacy, legacy_ms = _prediction(propose_goal_trade,view)
    terms, partners = _uniform_domain(view)
    n = len(terms)*len(partners)
    reason = _observed_label(view,observed_next_offer)
    if reason:
        return {**result,'reason':reason}
    human = observed_next_offer
    is_deal = human is not None
    matches = {PRIMARY:_match(primary,human), LEGACY:_match(legacy,human), NO_OFFER:_match(None,human)}
    human_terms = bool(is_deal and (human.give,human.receive) in terms)
    human_partner = bool(is_deal and human.recipient in partners)
    # Random effects are integrated analytically over a single categorical draw.
    matches[UNIFORM] = {'dispatch':float(bool(n)), 'next_event_agreement':float(bool(n)==is_deal),
        'executed_terms_match':float(human_terms and bool(n))/len(terms) if is_deal and terms else (0.0 if is_deal else None),
        'executed_partner_match':float(human_partner and bool(n))/len(partners) if is_deal and partners else (0.0 if is_deal else None),
        'executed_deal_match':float(human_terms and human_partner)/n if is_deal and n else (0.0 if is_deal else None)}
    return {**result,'eligible':True,'reason':None,'next_completed_domestic':is_deal,
            'human_deal':_offer_record(human),'generator_gate':bool(can_propose_goal_trade(view)),
            'uniform_domain_size':n,'human_deal_in_domain':(human_terms and human_partner) if is_deal else None,
            'primary_proposal':_offer_record(primary),'legacy_proposal':_offer_record(legacy),
            'metrics':matches,'latency_ms':{PRIMARY:primary_ms,LEGACY:legacy_ms}}


def score_response(view, *, game_id, event_index, observed_accept, explicit_response):
    """Voluntary recipient choice; mark executed-deal-only scenarios as hypothetical.

    The caller must establish the recipient's private information independently of
    later events. A synthesized incoming offer is a counterfactual prompt only.
    """
    if type(observed_accept) is not bool or type(explicit_response) is not bool or (not explicit_response and not observed_accept):
        raise ValueError('An inferred completed-deal response supplies positive examples only')
    result={'game_id':game_id,'event_index':event_index,'actor':view.player_id,'observed_accept':observed_accept,
            'explicit_response':explicit_response,'eligible':False}
    reason=_table_context(view)
    if reason:
        return {**result,'reason':reason}
    offer=view.context.offer
    if view.context.kind!='TRADE_RESPONSE' or not validate_trade_offer(offer,view,view.context):
        return {**result,'reason':'invalid_incoming_trade_context'}
    if {a.kind for a in view.legal_actions}!={'ACCEPT_TRADE','REJECT_TRADE'} or len(view.legal_actions)!=2:
        return {**result,'reason':'no_voluntary_binary_response_menu'}
    if any(a.offer_id!=offer.offer_id for a in view.legal_actions):
        return {**result,'reason':'mismatched_incoming_offer_id'}
    actual=PlannerPolicy().act(view)
    if actual not in view.legal_actions:
        raise ValueError('Planner emitted illegal recipient decision')
    give,receive=offer.for_player(view.player_id)
    return {**result,'eligible':True,'primary_accept':actual.kind=='ACCEPT_TRADE',
            'card_count_baseline_accept':sum(receive)>=sum(give),'always_accept':True,'always_reject':False}


def _ratio(num,den):
    return num/den if den else None


def _paired_bootstrap(rows, key, reference, *, sample, by_game):
    # Resample complete games and recompute the pooled per-opportunity ratio.
    # Games with no positive deals stay in the bootstrap population.
    num=np.zeros(len(by_game),dtype=float)
    den=np.zeros(len(by_game),dtype=int)
    changes=Counter()
    for row in rows:
        a=row['metrics'][PRIMARY][key]
        b=row['metrics'][reference][key]
        if a is None or b is None:
            continue
        g=by_game[row['game_id']]
        num[g]+=a-b
        den[g]+=1
        changes['primary_higher' if a>b else 'primary_lower' if a<b else 'same']+=1
    total=int(den.sum())
    out={'eligible_rows':total,'eligible_games':int(np.count_nonzero(den)), 'row_comparison':dict(changes),
         'difference':_ratio(float(num.sum()),total),'bootstrap_ci95':None,'bootstrap_lower_one_sided95':None}
    if np.count_nonzero(den)<2:
        return out
    sampled_den=den[sample].sum(axis=1)
    ok=sampled_den>0
    effects=num[sample].sum(axis=1)[ok]/sampled_den[ok]
    if effects.size:
        out.update(bootstrap_ci95=[float(x) for x in np.quantile(effects,[.025,.975])],
                   bootstrap_lower_one_sided95=float(np.quantile(effects,.05)),
                   bootstrap_nonempty_replicates=int(effects.size),
                   bootstrap_degenerate=bool(np.allclose(effects,effects[0],rtol=0,atol=1e-12)))
    return out


def summarize_trades(rows, *, seed=198724921, n_bootstrap=2000):
    rows=list(rows)
    if n_bootstrap<=0:
        raise ValueError('n_bootstrap must be positive')
    ids=[(r['game_id'],r['event_index']) for r in rows]
    if len(ids)!=len(set(ids)):
        raise ValueError('duplicate game/event decision keys')
    valid=[r for r in rows if r['eligible']]
    pos=[r for r in valid if r['next_completed_domestic']]
    neg=[r for r in valid if not r['next_completed_domestic']]
    score={}
    for policy in POLICIES:
        def mean(group,k):
            return _ratio(sum(r['metrics'][policy][k] for r in group),len(group))
        ask_when_pos=sum(r['metrics'][policy]['dispatch'] for r in pos)
        ask_total=sum(r['metrics'][policy]['dispatch'] for r in valid)
        score[policy]={
            'issued_or_expected_offers':ask_total,'dispatch_rate':_ratio(ask_total,len(valid)),
            'dispatch_when_next_is_deal':_ratio(ask_when_pos,len(pos)),
            'abstain_when_next_is_ordinary':_ratio(len(neg)-sum(r['metrics'][policy]['dispatch'] for r in neg),len(neg)),
            'next_is_deal_among_dispatched':_ratio(ask_when_pos,ask_total),
            'next_event_binary_agreement':mean(valid,'next_event_agreement'),
            'executed_deal_match_count_or_expectation':sum(r['metrics'][policy]['executed_deal_match'] for r in pos),
            'executed_deal_match':mean(pos,'executed_deal_match'), 'executed_terms_match':mean(pos,'executed_terms_match'),
            'executed_partner_match':mean(pos,'executed_partner_match'),
            'executed_deal_match_in_uniform_domain':mean([r for r in pos if r['human_deal_in_domain']],'executed_deal_match')}
        if policy in (PRIMARY,LEGACY):
            lat=[r['latency_ms'][policy] for r in valid if isfinite(r['latency_ms'][policy])]
            score[policy]['latency_ms']={'n':len(lat),'median':median(lat) if lat else None,
                                        'p95':float(np.quantile(lat,.95)) if lat else None}
    by_game={g:i for i,g in enumerate(sorted({r['game_id'] for r in rows}))}
    sample=np.random.default_rng(seed).integers(len(by_game),size=(n_bootstrap,len(by_game))) if by_game else None
    comparisons={}
    for key in ('executed_deal_match','next_event_agreement'):
        comparisons[key]={p:_paired_bootstrap(valid,key,p,sample=sample,by_game=by_game) for p in (LEGACY,UNIFORM,NO_OFFER)}
    return {'frozen_policy':PRIMARY,'seed':seed,'bootstrap_replicates':n_bootstrap,'input_rows':len(rows),
            'input_games':len(by_game),'eligible_rows':len(valid),'eligible_games':len({r['game_id'] for r in valid}),
            'excluded_reasons':dict(Counter(r['reason'] for r in rows if not r['eligible'])),
            'positive_deals':len(pos),'positive_games':len({r['game_id'] for r in pos}),'ordinary_next_actions':len(neg),
            'positive_deals_in_uniform_domain':sum(bool(r['human_deal_in_domain']) for r in pos),
            'priced_generator_gate_rows':sum(r['generator_gate'] for r in valid),
            'priced_generator_gate_positive_deals':sum(r['generator_gate'] for r in pos),
            'policies':score,'whole_game_paired_differences':comparisons}


def summarize_responses(rows):
    """Keep observed replies and prompts reconstructed from completed transactions distinct."""
    rows=list(rows)
    keys=[(r['game_id'],r['event_index'],r['actor']) for r in rows]
    if len(keys)!=len(set(keys)):
        raise ValueError('duplicate recipient decision')
    result={}
    for explicit,label in ((True,'explicit_replies'),(False,'completed_deal_prompts')):
        group=[r for r in rows if r['explicit_response']==explicit]
        eligible=[r for r in group if r['eligible']]
        positives=[r for r in eligible if r['observed_accept']]
        negatives=[r for r in eligible if not r['observed_accept']]
        policies={}
        for name in ('primary_accept','card_count_baseline_accept','always_accept','always_reject'):
            agrees=sum(r[name]==r['observed_accept'] for r in eligible)
            metrics={'accept_count':sum(r[name] for r in eligible),
                     'accept_on_human_completed_or_accepted':_ratio(sum(r[name] for r in positives),len(positives))}
            if explicit:
                metrics.update(agreement=_ratio(agrees,len(eligible)),
                               reject_on_explicit_human_rejection=_ratio(sum(not r[name] for r in negatives),len(negatives)))
            policies[name]=metrics
        result[label]={'input_rows':len(group),'eligible':len(eligible),'games':len({r['game_id'] for r in eligible}),
                       'human_positive':len(positives),'explicit_human_negative':len(negatives),
                       'excluded_reasons':dict(Counter(r['reason'] for r in group if not r['eligible'])),
                       'policies':policies}
    return result
