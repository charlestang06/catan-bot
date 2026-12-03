import gzip
import json

import compare
import pytest
from compare import assignments, frozen_sources, validated_rows


@pytest.mark.parametrize(
    "changes, error",
    [
        ([{}, {}], "duplicate board and seat"),
        ([], "missing board and seat"),
        ([{"board": 198966064}], "unexpected board and seat"),
        ([{"seat": 4}], "unexpected board and seat"),
        ([{"source": "other"}], "source identity"),
        ([{"chance": 17}], "frozen layout, lineup or chance"),
    ],
)
def test_corrupt_archive_fails(tmp_path, changes, error):
    row = {
        "board": 198966000,
        "seat": 0,
        "source": "policy",
        "layout": "board",
        "clockwise": ["planner"] * 3,
        "chance": 11,
    }
    expected = {(row["board"], row["seat"]): (row["layout"], row["clockwise"], row["chance"])}
    path = tmp_path / "rows.jsonl.gz"
    with gzip.open(path, "wt") as stream:
        for change in changes:
            stream.write(json.dumps(row | change) + "\n")
    with pytest.raises(ValueError, match=error):
        list(validated_rows(path, expected, "source", "policy"))


def test_followup_assignments_on_the_locked_parent_panel():
    _, manifest, _ = frozen_sources()
    reference, subset = assignments("confirmation", manifest)
    assert set(subset) == {(b, s) for b in range(198966000, 198966064) for s in range(4)}
    assert len(reference) == 525 * 4


def test_changed_parent_model_is_detected_even_when_parent_lock_itself_is_unchanged(
    tmp_path, monkeypatch
):
    locked = json.loads((compare.GAMEPLAY / "inference-lock.json").read_bytes())
    for name in locked["files"]:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if name.endswith("tournament-spending/parameters.json"):
            path.write_text("{}")
        else:
            path.symlink_to(compare.ROOT / name)
    monkeypatch.setattr(compare, "ROOT", tmp_path)
    with pytest.raises(ValueError, match=r"tournament-spending/parameters\.json"):
        frozen_sources()
