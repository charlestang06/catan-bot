"""Fingerprint the source and packaged weights used by the released comparison policy."""

import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = "1b6089fc"
ARENA_INPUTS = (
    "docs/experiments/v8-expansion-choice/arena.py",
    "docs/experiments/v7-improvements/pricing/panel.py",
    "docs/experiments/v8-strategic-continuations/panel.py",
)


def gameplay_digest():
    paths = subprocess.check_output(
        [
            "git",
            "ls-tree",
            "-r",
            "--name-only",
            BASE,
            "--",
            "src/colonist_rl",
            "tools",
            "pyproject.toml",
            "uv.lock",
            *ARENA_INPUTS,
        ],
        cwd=ROOT,
        text=True,
    ).splitlines()
    paths = [p for p in paths if not p.startswith("tools/") or p.endswith(".py")]
    subprocess.run(["git", "diff", "--quiet", BASE, "--", *paths], cwd=ROOT, check=True)
    digest = hashlib.sha256()
    for p in sorted(paths):
        digest.update(p.encode() + b"\0" + (ROOT / p).read_bytes() + b"\0")
    return digest.hexdigest()
