"""Regression checks for the scored-buyer source restoration and real receipt replay."""

import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile


TOOL = Path(__file__).with_name("scored_buyer.py")


def invoke(*args):
    return subprocess.run(
        [sys.executable, "-B", str(TOOL), *map(str, args)], text=True, capture_output=True
    )


def test_repeat_replays_both_prices_and_matches_the_recorded_cash():
    result = invoke("replay", "--show", 902689203, 2, 32)
    assert result.returncode == 0, result.stderr
    replay = json.loads(result.stdout)
    assert replay["reviewed_menus"] == 385 and replay["buyer_assignments"] == 64
    assert replay["changed_closures"] == {"withdrawal": 6, "original": 7, "revision": 13}
    decision, = (m for m in replay["menus"] if m["status"] == "selected_v11")
    assert decision["chosen"]["seller"] == 3
    assert decision["chosen"]["give"] == [0, 0, 2, 0, 0]
    assert decision["chosen"]["receive"] == [0, 0, 0, 1, 1]


def test_missing_and_mismatched_materials_leave_no_partial_evaluator(tmp_path):
    target = tmp_path / "restored"
    materials = tmp_path / "materials"
    material = next(iter(json.loads(invoke("materials").stdout)))
    path = materials / material
    path.parent.mkdir(parents=True)
    for content in (None, b"wrong bytes"):
        if content is not None:
            path.write_bytes(content)
        result = invoke("restore", target, "--materials", materials)
        assert result.returncode and material in result.stderr
        assert not target.exists() and not list(tmp_path.glob(".scored-buyer-*"))


def test_all_paired_win_changes_were_on_assignments_with_an_actual_price_change():
    result = invoke("compare")
    assert result.returncode == 0, result.stderr
    groups = json.loads(result.stdout)
    assert groups["kept_all_native_prices"]["pairs"] == groups["kept_all_native_prices"]["same_place"] == 81
    changed = groups["changed_native_price"]
    assert (changed["pairs"], changed["wins_gained"], changed["wins_reversed"]) == (31, 6, 2)


def test_portable_release_replays_outside_git_without_private_inputs(tmp_path):
    archive = tmp_path / "release.zip"
    subprocess.run([sys.executable, "-B", TOOL.with_name("package_release.py"), archive], check=True)
    with ZipFile(archive) as release:
        release.extractall(tmp_path)
    root = tmp_path / "v13.0.0-scored-buyer"
    actor = root / "v13.py"
    materials = json.loads(subprocess.check_output([sys.executable, actor, "materials"]))
    assert not any((root / "v12-base" / name).exists() for name in materials)
    run = subprocess.run([sys.executable, "-B", actor, "replay"], cwd=root,
                         env={**os.environ, "PATH": str(tmp_path)}, text=True, capture_output=True)
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout)["reviewed_menus"] == 385
