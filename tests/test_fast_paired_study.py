import json

import pytest

from tools.fast_paired_study import panel_protocol, play_assignment, run_panel


def protocol(arms=("raw", "knight_city"), *, independent=False):
    return panel_protocol(
        boards=(169202099,),
        seats=(1,),
        table="mixed",
        arms=arms,
        domain=208,
        role="smoke",
        independent=independent,
    )


def test_fast_replay_matches_independent_games_and_saves_exact_public_menu():
    separate = play_assignment(protocol(independent=True), 169202099, 1)
    shared = play_assignment(protocol(), 169202099, 1)

    assert shared["rows"] == separate["rows"]
    assert shared["engine_steps"] < separate["engine_steps"]
    (split,) = shared["first_splits"]
    view = split["view"]["observation"]
    assert view["player_id"] == 1
    assert {a["arm"] for a in split["choices"]} == {"raw", "knight_city"}
    assert all(a["action"] in view["legal_actions"] for a in split["choices"])
    assert split["choices"][0]["action"] != split["choices"][1]["action"]


def test_resume_and_reuse_frozen_control_across_candidate_runs(tmp_path):
    cache = tmp_path / "controls"
    original = tmp_path / "original"
    first = run_panel(original, protocol(), workers=1, control_cache=cache)
    (packet,) = (original / "cases").glob("*.json")
    saved = packet.read_bytes()

    resumed = run_panel(original, protocol(), workers=1, control_cache=cache)
    assert first["new_cases"] == 1
    assert resumed["new_cases"] == 0
    assert resumed["summary"] == first["summary"]
    assert packet.read_bytes() == saved

    changed = tmp_path / "different-candidate"
    second = run_panel(changed, protocol(("raw", "victim")), workers=1, control_cache=cache)
    (changed_packet,) = (changed / "cases").glob("*.json")
    previous = json.loads(saved)["payload"]
    latest = json.loads(changed_packet.read_bytes())["payload"]
    assert second["summary"]["cached_controls"] == 1
    assert previous["rows"]["raw"] == latest["rows"]["raw"]
    assert latest["first_splits"] == []
    assert latest["cached_control"] is True

    with pytest.raises(ValueError, match="frozen protocol"):
        run_panel(original, protocol(("raw", "victim")), workers=1)

    corrupt = json.loads(saved)
    corrupt["payload"]["rows"]["raw"]["winner"] = 80
    packet.write_text(json.dumps(corrupt))
    with pytest.raises(ValueError, match="digest"):
        run_panel(original, protocol(), workers=1)


def test_projected_scores_keep_monopoly_behavior_under_shared_replay():
    config = {
        "boards": (169208099,),
        "seats": (2,),
        "table": "mixed",
        "arms": ("raw", "both"),
        "domain": 208,
        "role": "smoke",
    }
    independent = play_assignment(panel_protocol(**config, independent=True), 169208099, 2)
    shared = play_assignment(panel_protocol(**config), 169208099, 2)
    assert shared["rows"] == independent["rows"]
    assert shared["rows"]["both"]["evaluator_activations"] > 0
