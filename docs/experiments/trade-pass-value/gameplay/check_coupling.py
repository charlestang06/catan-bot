"""Replay the former rejection-metadata counterexample with corrected tie coupling."""
from dataclasses import asdict, replace
import gzip
import hashlib
import json
import sys
from unittest.mock import patch

from panels import EXPERIMENTS, HERE
from coupling import install_coupling, strategic_seed

OLD = EXPERIMENTS / "trade-build-value/intervention"
sys.path.insert(0, str(OLD))
import study
from continuations import encode


def replay():
    old = json.loads((OLD / "refused-offer.json").read_bytes())
    plan = json.loads((OLD / "manifest.json").read_bytes())
    board, seat = old["board"], old["seat"]
    spec = plan["boards"][str(board)]
    slot = next(s for s in spec["slots"] if s["seat"] == seat)
    study.reference.BOARDS["boards"].update(plan["boards"])
    # Reconstruct the original, known changed-winner root before installing coupling.
    root, table, offers, prefix = study.origin(board,slot)
    assert study.sha(root) == old["root_sha256"]
    install_coupling()
    def branch(name):
        choices = []
        seed_views = []
        dispatch = study.Table.dispatch
        def on_send(t,view,offer,incumbent=None,prefix=None):
            choices.append([view.context.turn_number,view.player_id,"offer",study.offer_dict(offer)])
            return dispatch(t,view,offer,incumbent,prefix)
        class AuditTape(study.InterventionTape):
            def step(self,env,view,action):
                choices.append([view.context.turn_number,view.player_id,"action",asdict(replace(action,offer_id=None))])
                seed_views.append(strategic_seed(view,11,"act"))
                return super().step(env,view,action)
        with patch.object(study.Table,"dispatch",on_send), patch.object(study,"InterventionTape",AuditTape):
            result = study.continuation(table,root,offers,prefix,old["tape"],name)
        return result, choices, seed_views
    sent, actions, seeds = branch("full")
    passed, pass_actions, pass_seeds = branch("abstain")
    assert sent["accepted"] is False and actions[0][2] == "offer" and actions[1][3]["kind"] == "REJECT_TRADE"
    assert actions[2:] == pass_actions and seeds[1:] == pass_seeds
    assert sent["rolls"] == passed["rolls"] and sent["winner"] == passed["winner"]
    return dict(board=board, seat=seat, root_turn=root["turn"], root_sha256=old["root_sha256"],
                future_tape=old["tape"], dispatch=actions[0][3], real_reply=actions[1][3]["kind"],
                common_ordinary_decisions=len(pass_seeds), common_choices=len(pass_actions),
                common_rolls=len(sent["rolls"]), winner=sent["winner"], baseline_winners=old["authenticated_terminal_results"],
                common_choices_sha256=hashlib.sha256(encode(pass_actions)).hexdigest(),
                strategic_seeds_sha256=hashlib.sha256(encode(list(map(str,pass_seeds)))).hexdigest())


if __name__ == "__main__":
    output = replay()
    path = HERE / "coupling-check.json"
    raw = json.dumps(output,indent=2)+"\n"
    if path.exists():
        assert path.read_text() == raw
    else:
        path.write_text(raw)
    print(output["common_choices"],"aligned choices;",output["common_rolls"],"identical rolls; winner",output["winner"])
