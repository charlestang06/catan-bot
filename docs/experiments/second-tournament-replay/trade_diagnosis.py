"""Describe completed human deals with the frozen proposer and archived actor views."""
import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

from colonist_rl import __file__ as policy_file
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import RESOURCES
from colonist_rl.incoming_trade_risk import affordable_build_points, hand_after_trade, point_build_options
from colonist_rl.planner.goal_trade import _BUILDINGS, _UNIT_CARDS, _readiness, can_propose_goal_trade
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.priced_trade import _prices, protected_priced_trade_decision, recipes
from colonist_rl.settlement_sites import connectable_road_edges, connected_settlement_sites


POINT = frozenset(('BUILD_CITY', 'BUILD_SETTLEMENT'))
KINDS = tuple(PUBLIC_BUILD_COSTS)
SHORT = {'BUILD_ROAD':'road','BUILD_SETTLEMENT':'settlement','BUILD_CITY':'city','BUY_DEVELOPMENT_CARD':'dev'}
def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_policy(base):
    source = Path(policy_file).resolve().parents[1]
    identity_path = base/'policy-identity.json'
    for name, file_digest in json.loads(identity_path.read_bytes())['files'].items():
        require(digest(source/Path(name).relative_to('src'))==file_digest, 'policy mismatch: '+name)
    return digest(identity_path)


def read_rows(path):
    with gzip.open(path,'rt') as rows:
        return [json.loads(line) for line in rows]


def action_kinds(view):
    return {a.kind for a in view.legal_actions if a.kind in KINDS}


def spends(view, hand, deck_left):
    seat = view.player_id
    own = next(p for p in view.players if p.player_id==seat)
    place = {
        'BUILD_CITY': bool(own.cities_left and any(b.owner==seat and b.level==1 for b in view.buildings)),
        'BUILD_SETTLEMENT': bool(own.settlements_left and connected_settlement_sites(view.board,view.buildings,view.roads,seat)),
        'BUILD_ROAD': bool(own.roads_left and connectable_road_edges(view.board,view.buildings,view.roads,seat)),
        'BUY_DEVELOPMENT_CARD': deck_left>0}
    resources = {k for k,c in PUBLIC_BUILD_COSTS.items() if all(h>=n for h,n in zip(hand,c,strict=True))}
    return resources,{k for k in resources if place[k]}


def changed_hand(hand, offer):
    require(all(h>=n for h,n in zip(hand,offer['give'],strict=True)), 'unfunded active-player offer')
    return hand_after_trade(hand, offer['give'], offer['receive'])


def terms(offer):
    return (tuple(offer['give']),tuple(offer['receive']))


def same_offer(actual, archived):
    if actual is None or archived is None:
        return actual is archived
    return actual.recipient==archived['partner'] and (actual.give,actual.receive)==terms(archived)


def price_candidates(view, options):
    """Reproduce the frozen proposer's pre-partner candidate filter."""
    goals = recipes(view,next(p for p in view.players if p.player_id==view.player_id),options)
    readiness = _readiness(view.hand, goals)
    def value(hand):
        gain = affordable_build_points(hand,options)
        left = _readiness(hand,goals)
        if gain:
            left = max(_readiness(tuple(h-c for h,c in zip(hand,cost)),goals)
                       for cost,points in options if points==gain and all(h>=c for h,c in zip(hand,cost)))
        won = gain and next(p for p in view.players if p.player_id==view.player_id).victory_points+gain>=view.rules.victory_points
        return gain*(2 if won else 1)+0.15*(left-readiness)+0.04*(sum(hand)-sum(view.hand))
    outside = max([0.0]+[value(hand_after_trade(view.hand,a.give,a.receive)) for a in view.legal_actions if a.kind=='MARITIME_TRADE'])
    unlock = set()
    better = set()
    for give in _prices(view.hand):
        for i,receive in enumerate(_UNIT_CARDS):
            if give[i]:
                continue
            after = hand_after_trade(view.hand,give,receive)
            if affordable_build_points(after,options):
                unlock.add((give,receive))
                if value(after)>outside:
                    better.add((give,receive))
    return unlock,better


def diagnose_price(view,human,archived):
    decision = protected_priced_trade_decision(view)
    require(same_offer(decision.offer,archived),'regenerated frozen prediction differs')
    options = tuple(x for x in point_build_options(view,view.player_id) if x[0] in _BUILDINGS)
    if not can_propose_goal_trade(view):
        gate = 'point_build_already_in_menu' if action_kinds(view)&POINT else 'other_generator_gate'
    elif immediate_win_action(view) is not None:
        gate = 'single_action_win_guard'
    elif not options:
        gate = 'no_connected_point_build_site_or_stock'
    else:
        gate = None
    unlock,better = (set(),set()) if gate else price_candidates(view,options)
    if decision.offer:
        selection='offered'
        require((decision.offer.give,decision.offer.receive) in better, 'selected terms failed reconstructed filter')
    elif gate:
        selection=gate
    elif not unlock:
        selection='no_allowed_price_funds_point_build'
    elif not better:
        selection='no_allowed_price_beats_outside_option'
    elif decision.blocked_offer:
        selection='certified_winning_route_guard'
    else:
        selection='no_positive_partner_price_after_risk_scoring'
    ht=terms(human)
    if gate:
        human_stage=gate
    elif not (sum(ht[0]) in (1,2) and sum(ht[1])==1 and not any(a and b for a,b in zip(*ht))):
        human_stage='outside_1_or_2_for_1'
    elif ht not in unlock:
        human_stage='does_not_fund_immediate_city_or_settlement'
    elif ht not in better:
        human_stage='does_not_beat_outside_option'
    elif same_offer(decision.offer,human):
        human_stage='selected_exactly'
    elif archived is not None and terms(archived)==ht:
        human_stage='same_price_different_partner'
    else:
        human_stage='passed_price_filter_other_choice_or_abstention'
    return selection,human_stage


def next_build(game,trade):
    event,turn,actor=trade['event_index'],trade['turn'],trade['actor']
    later=[a for a in game['actions'] if a['event_index']>event and a['turn']==turn and a['seat']==actor+1]
    future=[(a['event_index'],a['human']['kind']) for a in later if a['phase']=='normal']
    future.extend((r['event_index'],r['human_action_kind']) for r in game['trades']
                  if r['turn']==turn and r['actor']==actor and r['event_index']>event)
    ordered=sorted(set(future))
    paid=next(((i,k) for i,k in ordered if k in KINDS),None)
    if paid:
        return dict(kind=SHORT[paid[1]],event=paid[0],intervening=[k for i,k in ordered if i<paid[0]])
    if ('END_TURN' in {k for _,k in ordered} or game['reason']=='terminal'
            or any(a['turn']>turn for a in game['actions'])):
        return dict(kind='no_paid_build',intervening=[k for _,k in ordered])
    return dict(kind='censored',intervening=[k for _,k in ordered])


def short(values):
    return sorted(SHORT[v] for v in values)


def examine(game,views,trade):
    event=trade['event_index']
    raw=views[event]
    view=view_from_dict(raw['observation'])
    require(view.context.actor==trade['actor'] and view.context.turn_number==trade['turn'],'incorrect actor-view join')
    human,model=trade['human_deal'],trade['primary_proposal']
    next_key=next((i for i in sorted(views) if i>event),None)
    require(next_key is not None,'missing posttrade capture')
    later=view_from_dict(views[next_key]['observation'])
    after=changed_hand(view.hand,human)
    require(later.player_id==view.player_id and later.context.turn_number==view.context.turn_number
            and later.context.version==view.context.version+2 and later.hand==after
            and view.buildings==later.buildings and view.roads==later.roads,'uncertain posttrade state')
    dev_left=sum(view.rules.development_cards)-sum(a['event_index']<event and a['human']['kind']=='BUY_DEVELOPMENT_CARD' for a in game['actions'])
    require(dev_left>=0,'invalid public deck count')
    before_res,before=spends(view,view.hand,dev_left)
    after_res,actual=spends(view,after,dev_left)
    require(before==action_kinds(view) and actual==action_kinds(later),'stock/geometry model disagrees with exact native menu')
    prediction=None
    if model:
        model_hand=changed_hand(view.hand,model)
        res,act=spends(view,model_hand,dev_left)
        prediction={'terms':model,'hand_after':model_hand,'options':short(act),'new':short(act-before)}
    why,stage=diagnose_price(view,human,model)
    return dict(game=game['id'],event=event,turn=trade['turn'],seat=view.player_id+1,
                window=trade['deployment_window'],strict_public=raw['strict_public_prefix'],
                before=list(view.hand),before_options=short(before),terms=human,after=after,
                after_options=short(actual),raw_affordable_before=short(before_res),raw_affordable_after=short(after_res),
                new=short(actual-before), lost=short(before-actual),planner=prediction,
                selection=why,human_price_stage=stage,next_paid=next_build(game,trade))


def counts(values):
    return dict(sorted(Counter(values).items()))


def summarize(rows):
    point={'city','settlement'}
    def model(r):return r['planner']
    linked={(r['game'],r['next_paid']['event']) for r in rows if 'event' in r['next_paid']}
    return {
        'deals':len(rows),'games':len({r['game'] for r in rows}),'strict_public':sum(r['strict_public'] for r in rows),
        'human_after_affordable_cards_only':counts(k for r in rows for k in r['raw_affordable_after']),
        'human_legal_before':counts(k for r in rows for k in r['before_options']),
        'human_legal_after':counts(k for r in rows for k in r['after_options']),
        'human_new_legal':counts(k for r in rows for k in r['new']),
        'human_new_city_or_settlement':sum(bool(set(r['new'])&point) for r in rows),
        'human_new_city_or_settlement_or_road_or_dev':sum(bool(r['new']) for r in rows),
        'human_new_road_or_dev_without_new_city_or_settlement':sum(bool(r['new']) and not set(r['new'])&point for r in rows),
        'human_no_new_option':sum(not r['new'] for r in rows),
        'planner_prices':sum(bool(model(r)) for r in rows),
        'planner_new_city_or_settlement_if_accepted':sum(bool(set(model(r)['new'])&point) for r in rows if model(r)),
        'planner_selection':counts(r['selection'] for r in rows),
        'on_abstention_human_new_options':counts('+'.join(r['new']) or 'none' for r in rows if not model(r)),
        'on_abstention_next_paid':counts(r['next_paid']['kind'] for r in rows if not model(r)),
        'observed_price_filter':counts(r['human_price_stage'] for r in rows),
        'next_paid':counts(r['next_paid']['kind'] for r in rows),
        'next_paid_after_no_intervening_observed_economic_action':counts(r['next_paid']['kind'] for r in rows if 'event' in r['next_paid'] and not r['next_paid']['intervening']),
        'unique_linked_paid_build_events':len(linked),
        'next_paid_kind_newly_enabled':sum(r['next_paid']['kind'] in r['new'] for r in rows),
        'next_paid_kind_already_legal_before':sum(r['next_paid']['kind'] in r['before_options'] for r in rows),
        'next_paid_kind_required_intervening_action':sum('event' in r['next_paid'] and r['next_paid']['kind'] not in r['after_options'] for r in rows)}


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--data',type=Path,default=Path(__file__).resolve().parent)
    cli.add_argument('--out',type=Path,required=True)
    args=cli.parse_args()
    src=args.data/'stac-planner-actions.jsonl.gz'
    identity=verify_policy(args.data)
    rows=[]
    view_hashes={}
    for game in read_rows(src):
        viewfile=args.data/'player-views'/(game['id']+'.jsonl.gz')
        view_hashes[game['id']]=digest(viewfile)
        capture=read_rows(viewfile)
        views={v['sql_action']:v for v in capture}
        require(len(views)==len(capture) and all(v['game_id']==game['id'] for v in capture),'duplicate or mixed views')
        rows.extend(examine(game,views,t) for t in game['trades'] if t['eligible'] and t['next_completed_domestic'])
    out={
        'method':'Post hoc, conditioned on a completed domestic trade and the reconstructed pretrade active-player view. Trade direction is oriented to the turn owner, regardless of the original offer author. Conditional planner options assume that its proposal executes. All before/after human options match the two exact native action menus. Deck stock uses initial supply less previous public purchases. Focal seat is one-based and stored offer partner is zero-based. Exact price/partner mismatches do not measure whether a recipient would have accepted a different offer. Count overlapping options by kind; sequences of trades can precede the same later purchase.',
        'source_sha256':digest(src),'policy_manifest_sha256':identity,'player_view_sha256':view_hashes,
        'resource_order':list(RESOURCES),'all_isolated_opportunities':summarize(rows),
        'first_deployment_window':summarize([r for r in rows if r['window']]),
        'additional_completed_deals_outside_deployment_window':summarize([r for r in rows if not r['window']]),
        'details':rows}
    # One event per line keeps the complete audit inspectable without table-wide repetition.
    header=json.dumps({k:v for k,v in out.items() if k!='details'},sort_keys=True,indent=2)
    body=',\n'.join('    '+json.dumps(row,sort_keys=True,separators=(',',':')) for row in rows)
    args.out.write_text(header[:-2]+',\n  "details": [\n'+body+'\n  ]\n}\n')


if __name__=='__main__':
    main()
