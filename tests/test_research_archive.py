"""Historical evidence is restored only when its recorded bytes match."""

import hashlib
import json
from zipfile import ZipFile

import pytest

from tools import research_archive

MEMBER = "docs/experiments/example/games.jsonl.gz"
PAYLOAD = b"original evidence"


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    archive = tmp_path / "evidence.zip"
    with ZipFile(archive, "w") as output:
        output.writestr(MEMBER, PAYLOAD)
    index = tmp_path / "index.json"
    index.write_text(json.dumps({
        "sha256": research_archive.sha256(archive),
        "files": {
            MEMBER: {
                "size": len(PAYLOAD),
                "sha256": hashlib.sha256(PAYLOAD).hexdigest(),
            },
        },
    }))
    monkeypatch.setattr(research_archive, "INDEX", index)
    return archive


def test_restore_is_idempotent_and_rejects_an_existing_conflict(bundle, tmp_path):
    root = tmp_path / "worktree"
    target = root / MEMBER
    assert research_archive.verify_and_restore(bundle) == 1
    assert not root.exists()
    assert research_archive.verify_and_restore(bundle, root) == 1
    assert target.read_bytes() == PAYLOAD
    assert research_archive.verify_and_restore(bundle, root) == 1
    target.write_bytes(b"local result")
    with pytest.raises(ValueError, match="refusing to replace"):
        research_archive.verify_and_restore(bundle, root)
    assert target.read_bytes() == b"local result"


def test_restore_rejects_a_changed_bundle_before_writing(bundle, tmp_path):
    bundle.write_bytes(bundle.read_bytes() + b"changed")
    root = tmp_path / "worktree"
    with pytest.raises(ValueError, match="bundle SHA-256 mismatch"):
        research_archive.verify_and_restore(bundle, root)
    assert not root.exists()


def test_restore_does_not_follow_a_directory_symlink(bundle, tmp_path):
    root = tmp_path / "worktree"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "docs").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="crosses a symlink"):
        research_archive.verify_and_restore(bundle, root)
    assert list(outside.iterdir()) == []
