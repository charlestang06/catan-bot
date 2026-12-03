"""Replay the remaining differing-winner send/pass pairs where sending was declined."""

from dataclasses import asdict, fields, replace
import gzip
import json
from unittest.mock import patch

from collect import HERE, install_coupling, selection, intervention
from coupling import strategic_seed
from colonist_rl.planner.draft_opening import EarlyCitySaving


def capture(table, root, offers, prefix, tape, name):
    decisions = []
    dispatch = intervention.Table.dispatch
    saving = {}
    choose = EarlyCitySaving.choose

    def record_saving(state, view, incumbent):
        before = {"turns": sorted(state.turns), "finished": state.finished}
        action = choose(state, view, incumbent)
        saving[view.context.version, view.player_id] = {
            "before": before, "after": {"turns": sorted(state.turns), "finished": state.finished},
            "turn_owner": view.context.turn_owner, "context": view.context.kind,
            "unfiltered": incumbent.kind, "chosen": action.kind,
        }
        return action

    def dispatch_with_log(table, view, offer, incumbent=None, prefix=None):
        decisions.append((view, ("offer", offer.recipient, offer.give, offer.receive), None))
        return dispatch(table, view, offer, incumbent, prefix)

    class ObservedTape(intervention.InterventionTape):
        def step(self, env, view, action):
            decisions.append((view, ("action", asdict(replace(action, offer_id=None))),
                              saving.get((view.context.version, view.player_id))))
            return super().step(env, view, action)

    with (patch.object(intervention.Table, "dispatch", dispatch_with_log),
          patch.object(intervention, "InterventionTape", ObservedTape),
          patch.object(EarlyCitySaving, "choose", record_saving)):
        result = intervention.continuation(table, root, offers, prefix, tape["seed"], "learned" if name=="send" else "abstain")
    del result["rolls"]
    assert result == tape[name]
    return decisions


def differences(a, b):
    return [f.name for f in fields(a) if getattr(a, f.name) != getattr(b, f.name)]


def compare_views(a, b):
    result = {"observation_diff":differences(a,b), "context_diff":differences(a.context,b.context),
              "equal_strategic_seed":strategic_seed(a,0,"act")==strategic_seed(b,0,"act"),
              "event_counts":[len(a.events),len(b.events)],
              "turn":a.context.turn_number, "actor":a.player_id}
    if a.beliefs != b.beliefs:
        result["changed_beliefs"] = [[asdict(p),asdict(q)] for p,q in zip(a.beliefs,b.beliefs,strict=True) if p!=q]
    return result


def run():
    install_coupling()
    with gzip.open(HERE/"development.jsonl.gz","rt") as stream:
        boards = list(map(json.loads,stream))
    checks = []
    refused = 0
    for board in boards:
        for root in board["roots"]:
            for tape in root["tapes"]:
                if tape["send"]["accepted"]:
                    continue
                refused += 1
                if tape["send"]["winner"] == tape["pass"]["winner"]:
                    continue
                counts, cases, baseline = selection(board["job"])
                assert counts == board["eligible_counts"] and baseline == board["prefix_winner"]
                _, table, offers, prefix, _ = cases[root["stratum"]]
                assert table.history.hexdigest() == root["trace"]
                sent = capture(table, root, offers, prefix, tape, "send")
                passed = capture(table, root, offers, prefix, tape, "pass")
                assert sent[0][1][0] == "offer" and sent[1][1][1]["kind"] == "REJECT_TRADE"
                reply_saving = sent[1][2]
                sent = sent[2:]
                i = next(i for i,(s,p) in enumerate(zip(sent,passed)) if s[1]!=p[1])
                at, action, sent_state = sent[i]
                other, alternative, pass_state = passed[i]
                checks.append({"board":board["board"], "seat":board["seat"], "root_turn":root["turn"],
                               "stratum":root["stratum"], "tape":tape["seed"], "offer":root["offer"],
                               "immediate_after":compare_views(sent[0][0],passed[0][0]),
                               "identical_suffix_actions":i, "first_difference":compare_views(at,other),
                               "send_choice":action,"pass_choice":alternative,
                               "city_saver_at_recipient_reply": reply_saving,
                               "city_saver_at_first_difference": {"send": sent_state, "pass": pass_state},
                               "terminal":{k:tape[k] for k in ("send","pass")}})
    output = {"refused_tapes":refused, "different_winner_and_both_branches_authenticated":len(checks),
              "cases":checks}
    (HERE/"rejected-pairs.json").write_text(json.dumps(output,indent=2) + "\n")
    print(json.dumps(checks,indent=2))


if __name__ == "__main__":
    run()
