import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
from zipfile import ZipFile


STUDY = Path(__file__).resolve().parents[1] / "research/positive-seller"


def test_public_seller_source_and_registered_manifests():
    install = runpy.run_path(str(STUDY / "verify_installation.py"))
    assert install["fingerprint"](STUDY / "source.zip") == install["SOURCE_ZIP"]
    with ZipFile(STUDY / "source.zip") as bundle:
        package = json.loads(bundle.read("package.json"))
        assert package["evaluator"] == install["EVALUATOR"] == install["canonical"](package["files"])
        assert hashlib.sha256(bundle.read("native-positive-seller.patch")).hexdigest() == package["patch_sha256"]
    boards = []
    for stage, fingerprint in install["MANIFESTS"].items():
        spec = install["stage_manifest"](stage, fingerprint)
        assert spec["arms"]["candidate"] == package["selector"]
        assert len(spec["boards"]) == {"technical": 4, "screen-one": 12}[stage]
        boards.extend(spec["boards"])
    assert len(set(boards)) == 16


def test_public_replay_reconciles_prices_and_purchases(tmp_path):
    with ZipFile(STUDY / "seller-diagnostics.zip") as bundle:
        names = {"README.md", "SHA256SUMS", "verify.py", "test_verify.py",
                 "prices.json", "actor-replay.json", "purchase-options.json"}
        assert set(bundle.namelist()) == names
        for line in bundle.read("SHA256SUMS").decode().splitlines():
            pin, name = line.split("  ", 1)
            assert hashlib.sha256(bundle.read(name)).hexdigest() == pin
        for name in names:
            (tmp_path / name).write_bytes(bundle.read(name))
    result = subprocess.run([sys.executable, "-B", "verify.py"], cwd=tmp_path, capture_output=True, check=True)
    replay = json.loads(result.stdout)
    assert replay["public_prices"] == 125
    cases = replay["closed_diagnostic"]
    assert cases["selected"]["invitations"] == 12
    assert cases["changed_cash"]["invitations"] == 5
    assert cases["seller_families_added"] == {"development": 4, "settlement": 1}
