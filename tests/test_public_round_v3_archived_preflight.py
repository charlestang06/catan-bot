"""A serialized public capture must be comparable to an in-memory planner action."""

import runpy
from pathlib import Path


def test_one_archived_public_view_replays_without_a_serialization_false_alarm():
    root = Path(__file__).resolve().parents[1]
    module = runpy.run_path(str(root / "scripts/public_round_v3_archived_preflight.py"))
    for label, commit, relative_path, archive_sha in module["ARCHIVES"]:
        records, _ = module["_load_public_before"](root / relative_path, archive_sha)
        reference = module["_frozen_module"](commit, label)
        parity, _, _ = module["_replay"](records[:1], reference, check=True)
        assert parity["mismatch_count"] == 0
