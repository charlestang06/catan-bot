import json
from copy import deepcopy
from dataclasses import asdict
from html import escape
from zipfile import ZipFile

import pytest

from catan_bot.adapters.colonist.__main__ import main as adapter_main
from catan_bot.adapters.colonist._native_replay import _drive, _match_observations
from catan_bot.adapters.colonist.trace_actions import export_actions
from catan_bot.adapters.colonist.ui import UIControl, UIState
from catan_bot.adapters.observation_io import observation_to_dict
from catan_bot.simulator import FourPlayerGame


@pytest.mark.parametrize("correct_bank", [True, False])
def test_native_reconstruction_checks_visible_bank_against_referee(correct_bank):
    game = FourPlayerGame()
    view = game.reset(7)
    observation = observation_to_dict(view)
    bank = list(game.game.state.resource_freqdeck)
    if not correct_bank:
        bank[0] -= 1
    observation["observation"]["bank"] = bank
    action = view.legal_actions[0]
    game.step(action)
    after = observation_to_dict(game.observe(view.player_id))["observation"]
    replay = {
        "outcome": "Playing",
        "actions": [
            {
                "decision": 1,
                "seat": view.player_id,
                "action_index": 0,
                "action": observation["observation"]["legal_actions"][0],
                "observation": observation,
                "resolution": "committed",
                "after_version": 1,
                "events": after["events"],
                "status": "Playing",
            }
        ],
    }
    game.reset(7)
    if correct_bank:
        assert _drive(game, replay) == []
    else:
        with pytest.raises(ValueError, match="recorded observation differs"):
            _drive(game, replay)
        assert game.version == 0


@pytest.mark.parametrize(
    ("field", "delta", "matches"),
    [
        ("expected", 1e-15, True),
        ("variance", 1e-15, True),
        ("expected", 0.01, False),
        ("lower", 1, False),
    ],
)
def test_native_reconstruction_allows_only_belief_roundoff(field, delta, matches):
    original = observation_to_dict(FourPlayerGame().reset(7))
    saved = deepcopy(original)
    saved["observation"]["beliefs"][0][field][0] += delta
    assert _match_observations(original, saved) is matches


def trace_position(path, *, requested_index):
    referee = FourPlayerGame()
    before = referee.reset(7)
    action = before.legal_actions[0]
    after = referee.step(action).observation
    seat = before.player_id
    base = f"/{seat}"
    select_path = f"{base}/select/0/{requested_index}"
    commit_path = f"{base}/commit/0/0"
    frames = (
        (base, before, None, select_path),
        (select_path, before, action, commit_path),
        (commit_path, after, None, None),
    )
    records = []
    with ZipFile(path, "w") as archive:
        for revision, (url, view, selected, link) in enumerate(frames):
            ui = UIState(
                revision, view.context.version, view.context.kind, selected_action=selected
            )
            control = UIControl("move-0", revision, action, "click")
            body = {
                "format": "colonist-rl.rendered-browser-frame",
                "version": 1,
                "observation": observation_to_dict(view),
                "ui": asdict(ui),
                "stages": [{"control": asdict(control), "index": revision}] if link else [],
            }
            html = f'<p>Playing</p><pre id="browser-observation">{escape(json.dumps(body))}</pre>'
            if link:
                html += f'<a data-browser-control="move-0" href="{link}">Choose</a>'
            filename = f"resources/{revision}.html"
            archive.writestr(filename, html)
            records.append(
                json.dumps(
                    {
                        "type": "resource-snapshot",
                        "snapshot": {
                            "pageref": "fixture",
                            "request": {"url": "http://127.0.0.1:8765" + url, "method": "GET"},
                            "response": {
                                "status": 200,
                                "content": {"mimeType": "text/html", "_file": filename},
                            },
                        },
                    }
                )
            )
        archive.writestr("trace.network", "\n".join(records))
    return before


def test_preserves_entire_menu_and_exact_action_with_both_gestures(tmp_path):
    path = tmp_path / "fixture.zip"
    before = trace_position(path, requested_index=0)
    (record,) = export_actions(path)["actions"]
    assert record["observation"] == observation_to_dict(before)
    assert len(before.legal_actions) > 1
    assert record["action"] == asdict(before.legal_actions[0])
    assert record["action_index"] == 0
    assert [step["operation"] for step in record["gestures"]] == ["select", "commit"]
    assert record["after_version"] == before.context.version + 1


def test_rejects_a_route_bound_to_a_different_menu_index(tmp_path):
    path = tmp_path / "fixture.zip"
    trace_position(path, requested_index=1)
    with pytest.raises(ValueError, match="does not match its recorded menu index"):
        export_actions(path)


@pytest.mark.parametrize(
    ("mutation", "error"),
    [
        (("request", "url", "https://colonist.io/0"), "loopback"),
        (("request", "url", "http://127.0.0.1:9999/0"), "switched pages or origins"),
        (("request", "url", "http://127.0.0.1:8765/0?replay=1"), "loopback"),
        (("request", "method", "POST"), "loopback"),
        (("response", "status", 302), "loopback"),
        (("pageref", "different-page"), "switched pages or origins"),
    ],
)
def test_trace_export_rejects_unrelated_or_unsuccessful_navigations(tmp_path, mutation, error):
    original = tmp_path / "fixture.zip"
    trace_position(original, requested_index=0)
    modified = tmp_path / "modified.zip"
    with ZipFile(original) as source, ZipFile(modified, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "trace.network":
                records = [json.loads(line) for line in data.splitlines()]
                item = records[-1]["snapshot"]
                for key in mutation[:-2]:
                    item = item[key]
                item[mutation[-2]] = mutation[-1]
                data = "\n".join(json.dumps(row) for row in records).encode()
            target.writestr(name, data)
    with pytest.raises(ValueError, match=error):
        export_actions(modified)


def test_replay_reviews_actual_seat_policy_against_the_archived_menu(tmp_path):
    path = tmp_path / "fixture.zip"
    before = trace_position(path, requested_index=0)
    replay = export_actions(path, policy="v9")
    assert replay["policy_review"]["policy"] == "v9"
    (review,) = replay["policy_review"]["choices"]
    assert review["decision"] == 1 and review["seat"] == before.player_id
    assert before.legal_actions[review["action_index"]].kind == "BUILD_SETTLEMENT"
    assert review["matches_recorded_action"] == (review["action_index"] == 0)
    assert replay["actions"] == export_actions(path)["actions"]


def test_shared_adapter_reviews_trace_and_bundled_export(tmp_path, capsys):
    trace = tmp_path / "fixture.zip"
    bundle = tmp_path / "bundle.zip"
    before = trace_position(trace, requested_index=0)
    with ZipFile(bundle, "w") as archive:
        archive.writestr("local-actions/opening.json", json.dumps(export_actions(trace)))

    assert adapter_main(["replay", str(trace), str(bundle), "--policy", "v8"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["policy"] == "v8"
    trace_review, bundle_review = report["replays"]
    assert trace_review["choices"] == bundle_review["choices"]
    (choice,) = trace_review["choices"]
    assert before.legal_actions[choice["action_index"]].kind == "BUILD_SETTLEMENT"
