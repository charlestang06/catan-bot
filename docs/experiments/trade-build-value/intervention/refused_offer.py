"""Replay the first rejected full offer whose terminal winning seat changed versus pass."""
from dataclasses import asdict, fields, replace
import gzip
import json
from unittest.mock import patch

import study
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.public_turn_planner import HeuristicViewPolicy, _seed


def load_rows(name):
    with gzip.open(study.HERE / name, "rt") as stream:
        return list(map(json.loads, stream))


def choice(kind, view, value):
    if kind == "offer":
        value = study.offer_dict(value)
    else:
        # The native referee names offers by version, including in response actions.
        value = asdict(replace(value, offer_id=None))
    return view.context.turn_number, view.player_id, kind, value


def replay(table, root, offers, prefix, tape, arm):
    observed = []
    dispatch = study.Table.dispatch

    def capture_dispatch(table, view, offer, incumbent=None, prefix=None):
        observed.append((view, choice("offer", view, offer)))
        return dispatch(table, view, offer, incumbent, prefix)

    class CaptureTape(study.InterventionTape):
        def step(self, env, view, action):
            observed.append((view, choice("action", view, action)))
            return super().step(env, view, action)

    with patch.object(study.Table, "dispatch", capture_dispatch), patch.object(study, "InterventionTape", CaptureTape):
        result = study.continuation(table, root, offers, prefix, tape["tape"], arm)
    rolls = dict(result.pop("rolls"))
    assert result == tape["arms"][arm]
    return observed, rolls


def different_fields(a, b):
    return [f.name for f in fields(a) if getattr(a, f.name) != getattr(b, f.name)]


def compare_views(full, abstain):
    return {
        "observation_fields_that_differ": different_fields(full, abstain),
        "context_fields_that_differ": different_fields(full.context, abstain.context),
        "versions": {"full":full.context.version, "pass":abstain.context.version},
        "legal_menus_equal": full.legal_actions == abstain.legal_actions,
    }


def run():
    manifest = study.manifest()
    assert manifest == json.loads((study.HERE / "manifest.json").read_bytes())
    study.reference.BOARDS["boards"].update(manifest["boards"])
    cases = load_rows("cases.jsonl.gz")
    refused = [(r,t) for r in cases for t in r["tapes"] if t["arms"]["full"]["accepted"] is False]
    switches = [(r,t) for r,t in refused if t["arms"]["full"]["winner"] != t["arms"]["abstain"]["winner"]]
    case, tape = switches[0]
    board, seat = case["board"], case["seat"]
    stored = next(r for r in load_rows("roots.jsonl.gz") if (r["board"],r["seat"]) == (board,seat))
    slot = next(s for s in manifest["boards"][str(board)]["slots"] if s["seat"] == seat)
    root, table, offers, prefix = study.origin(board, slot)
    assert study.sha(root) == study.sha(stored) == case["root_sha256"]
    full, full_rolls = replay(table, root, offers, prefix, tape, "full")
    abstain, abstain_rolls = replay(table, root, offers, prefix, tape, "abstain")
    common = full_rolls.keys() & abstain_rolls.keys()
    assert all(full_rolls[t] == abstain_rolls[t] for t in common)
    assert len(common) == tape["common_dice_checked"]["full_abstain"]

    # Remove just the intervention send and its real recipient's reply before aligning.
    assert full[0][1][2] == "offer" and full[1][1][3]["kind"] == "REJECT_TRADE"
    after, passed = full[2][0], abstain[0][0]
    post_reply = compare_views(after, passed)
    assert post_reply["observation_fields_that_differ"] == ["context", "events"]
    assert post_reply["context_fields_that_differ"] == ["version"]
    assert after.context.version == passed.context.version + 2
    event = after.events[-1]
    assert event.kind == "REJECT_TRADE" and event.actor == offers["full"].recipient
    post_reply["added_event"] = asdict(event)

    index = next(i for i,(f,a) in enumerate(zip(full[2:],abstain)) if f[1] != a[1])
    fv, fc = full[index + 2]
    av, ac = abstain[index]
    first_difference = {
        "identical_suffix_choices_before_divergence":index,
        "full_choice":fc, "pass_choice":ac, "views":compare_views(fv,av),
    }
    if (fc[2] == ac[2] == "action" and fc[1] == ac[1] and
            isinstance(table.ordinary[fc[1]], PlannerPolicy)):
        seed = table.ordinary[fc[1]]._economy.raw.config.seed
        first_difference["v5_heuristic_fallback"] = {
            name: {"observation_seed_sha256":format(_seed(view,seed,"act"),"064x"),
                   "choice":choice("action",view,HeuristicViewPolicy(seed).act(view))}
            for name,view in (("full",fv),("pass",av))
        }
        assert first_difference["v5_heuristic_fallback"]["full"]["choice"] == fc
        assert first_difference["v5_heuristic_fallback"]["pass"]["choice"] == ac
    output = {
        "selection":"First root and tape in frozen order where the full offer was declined and a different seat won versus pass.",
        "refused_roots":len({(r["board"],r["seat"]) for r,t in refused}),
        "refused_futures":len(refused), "different_winning_seat":len(switches),
        "different_focal_win":sum(t["arms"]["full"]["won"] != t["arms"]["abstain"]["won"] for r,t in refused),
        "board":board, "seat":seat, "root_turn":root["turn"], "root_sha256":case["root_sha256"],
        "tape":tape["tape"], "common_future_rolls":len(common),
        "offer":root["offers"]["full"], "immediately_after_rejection_vs_pass":post_reply,
        "first_different_suffix_choice":first_difference,
        "authenticated_terminal_results":{k:tape["arms"][k] for k in ("full","abstain")},
    }
    study.write_json(study.HERE / "refused-offer.json", output)


if __name__ == "__main__":
    run()
