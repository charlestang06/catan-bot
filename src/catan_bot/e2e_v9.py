"""Authenticate the deployed V9 opponent and its simulator before running matches."""

import hashlib
import os
from functools import lru_cache
from pathlib import Path

V9_REVISION = "6758396fa9cb913855cd64fba9c4027299f80205"
V9_SOURCE_SHA256 = "8654cbcc5ef9bd338e19c76ea6db69a8b35e30dfa2c6ee7f1a34aabfbd019d21"
V9_WHEEL_SHA256 = "cf9dc4c28f4b1adb033191991083d94447cdeb98e4731bc068601839aa2ec01b"
V9_HASH_SEED = "917406"


def verify_v9_tree(root):
    digest = hashlib.sha256()
    files = sorted(
        path
        for path in root.rglob("*")
        if path.suffix in {".py", ".json", ".pt"} and not path.name.startswith("e2e_")
    )
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    if len(files) != 149 or digest.hexdigest() != V9_SOURCE_SHA256:
        raise ValueError(
            "V9 requires its frozen release package and weights. "
            "Run tools/prepare_e2e_v9.py and set PYTHONPATH to its src directory."
        )
    return {"revision": V9_REVISION, "source_sha256": V9_SOURCE_SHA256, "files": len(files)}


def verify_v9_release():
    receipt = verify_v9_tree(Path(__file__).resolve().parent)
    if os.environ.get("PYTHONHASHSEED") != V9_HASH_SEED:
        raise ValueError(f"run the V9 evaluator with PYTHONHASHSEED={V9_HASH_SEED}")
    return receipt


@lru_cache(maxsize=1)
def v9_policy_class():
    verify_v9_release()
    from .planner.v9 import V9Policy

    return V9Policy
