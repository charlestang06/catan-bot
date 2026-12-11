"""Install and select the pinned native V13 offer worker for Colonist."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from ..compact256_runtime import (
    MANIFEST_SHA256,
    _pinned_manifest,
    _sha256,
    _verified_identity,
    compact_identity,
)

OFFER_WORKER_PIN = "d689e63c92976c84e3a8d5a1062bac27ef024391284306c764e582ee7ceb5456"
_BUILD_FILES = ("Agents.dll", "OpenSeat.dll")


def _installation(base):
    return base.with_name(base.name + "-colonist-offers")


def live_offer_worker(base):
    installation = _installation(base)
    if not installation.exists() and not installation.is_symlink():
        return base, None
    if installation.is_symlink():
        raise ValueError(f"Colonist offer worker must be a local installation: {installation}")
    _verified_identity(installation, OFFER_WORKER_PIN)
    return installation, {
        "base_manifest_sha256": MANIFEST_SHA256,
        "manifest_sha256": OFFER_WORKER_PIN,
        "offer_search": "exact-two-card-build-lookahead",
    }


def install(base, build):
    """Stage verified worker files before exposing them to a new browser worker."""
    installation = _installation(base)
    if installation.exists() or installation.is_symlink():
        return live_offer_worker(base)[0]
    compact_identity(base)
    with TemporaryDirectory(dir=base.parent, prefix=".colonist-offers-") as directory:
        staging = Path(directory) / "player"
        shutil.copytree(base, staging, ignore=shutil.ignore_patterns("__pycache__"))
        manifest = _pinned_manifest(base)
        for name in _BUILD_FILES:
            target = staging / "worker" / name
            shutil.copyfile(build / name, target)
            manifest["files"][f"worker/{name}"] = _sha256(target)
        (staging / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        _verified_identity(staging, OFFER_WORKER_PIN)
        staging.rename(installation)
    return installation


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path, help="Verified Compact256 installation")
    parser.add_argument("build", type=Path, help="Directory containing the pinned offer worker DLLs")
    args = parser.parse_args()
    print(install(args.base.expanduser().resolve(), args.build.expanduser().resolve()))
