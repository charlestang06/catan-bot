"""Test whether the frozen autonomous proposer can express witnessed trade terms."""
from pathlib import Path
import json

from colonist_rl.contracts import RESOURCES
from colonist_rl.planner.priced_trade import _prices, _UNIT_CARDS
from continuations import identity

HERE=Path(__file__).resolve().parent


def main():
    identity()
    record=json.loads((HERE/'video-events.json').read_text())
    rows=[]
    for clip in record['decision_examples']:
        for action in clip['ordered_public_actions']:
            if action['kind']!='completed_domestic_trade':
                continue
            assert action['actor']==action['turn_owner']==clip['turn_owner']
            terms=[tuple(action[key].get(r.lower(),0) for r in RESOURCES) for key in ('give','receive')]
            # Every payable outgoing price is enumerated under this dominating
            # synthetic inventory. No historical hand or board value is imputed.
            expressive=terms[0] in set(_prices((19,)*5)) and terms[1] in _UNIT_CARDS
            rows.append(dict(highlight=clip['highlight_position'],turn=clip['turn_displayed'],seat_color=action['actor'],
                order=action['order_in_observed_sequence'],give=action['give'],receive=action['receive'],
                as_active_seat_could_express_price=expressive))
    return dict(selected_examples=len(record['decision_examples']),observed_executions=len(rows),
                exact_autonomous_proposal_matches_min=0,
                exact_autonomous_proposal_matches_max=sum(r['as_active_seat_could_express_price'] for r in rows),rows=rows)


if __name__=='__main__':
    (HERE/'video-shapes.json').write_text(json.dumps(main(),indent=2)+'\n')
