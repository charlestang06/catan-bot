"""Validate and launch the licensed external runtime for V12 Compact256."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile

from .._environment import setting


V12 = "v12"
COMPACT256_NATIVE = "compact256-native"
COMPACT256_SELECTORS = (V12, "compact256", COMPACT256_NATIVE)
VISITS = 256
OFFER_LIMIT = 3
WORKER_NAME = "lanzenbrecher-ismcts-fair-256it-b16-serial"
SEARCH_PROFILE = "c0.86209=pt2.06849=f0.14784"
MANIFEST_SHA256 = "9618a53b899998f74d03dc6218f296792e3b4caa16e5eb2262991ef60ee0c2ce"
GRAPH = "weights/full-gptq4-g128.onnx"
PACKAGE_VARIABLE = "CATAN_BOT_COMPACT256_PACKAGE"
ASSETS = Path(__file__).resolve().with_name("compact_assets")
BRIDGE = Path(__file__).resolve().with_name("osp_catanatron")
BRIDGE_SHA256 = {
    "drive.py": "7e91613d437e0d592063daf5a666d1e3017db8752ca5b147bfc4ae96f39c93de",
    "osp_board.py": "495ab3aedabb62878cdc6b0eb97efdfaef331c83e1a8c6e453429b27ea5796ac",
    "osp_game.py": "838093bfd023e92ba52cb77e10d2915c37ac44b77b4f746a463c02eb5bee395b",
}


def _sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _pinned_manifest(root, pin=None):
    if pin is None:
        pin = MANIFEST_SHA256
    path = root / "manifest.json"
    if not path.is_file() or path.is_symlink() or _sha256(path) != pin:
        raise ValueError(f"Compact256 requires the pinned manifest at {path}")
    return json.loads(path.read_bytes())


def _configuration():
    value = setting(PACKAGE_VARIABLE)
    if not value:
        raise ValueError(
            f"V12 requires an authorized local Compact256 package. Set {PACKAGE_VARIABLE} "
            "to its directory or use `catan-bot v12 --assemble` with the exact local files."
        )
    return Path(value).expanduser().resolve()


def _file_matches(path, expected):
    return path.is_file() and not path.is_symlink() and _sha256(path) == expected


def compact_identity(package=None):
    return _verified_identity(_configuration() if package is None else Path(package).resolve(), MANIFEST_SHA256)


def _verified_identity(package, manifest_pin):
    """Verify the external executable, assets and the GPL bridge before use."""
    payload = _pinned_manifest(package, manifest_pin)
    files = payload["files"]
    actual = set()
    for path in package.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Compact256 package contains a symlink at {path}")
        relative = path.relative_to(package)
        if path.is_file() and relative.parts[0] != "__pycache__":
            actual.add(relative.as_posix())
    if actual != set(files) | {"manifest.json"}:
        raise ValueError("Compact256 file inventory differs from the pinned package")
    for name, expected in files.items():
        if not _file_matches(package / name, expected):
            raise ValueError(f"Compact256 file failed verification: {name}")
    if not os.access(package / "dotnet/dotnet", os.X_OK):
        raise ValueError(f"Compact256 runtime is not executable: {package / 'dotnet/dotnet'}")
    for name, expected in BRIDGE_SHA256.items():
        if not _file_matches(BRIDGE / name, expected):
            raise ValueError(f"Compact256 Open Seat bridge file failed verification: {name}")
    from .compact256_warm import transport_identity

    return {
        "selector": COMPACT256_NATIVE,
        "transport": transport_identity(),
        "manifest_sha256": manifest_pin,
        "graph_sha256": files[GRAPH],
        "bridge": BRIDGE_SHA256,
        "upstream": payload["upstream"],
        "visits": VISITS,
        "leaf_batch": 16,
        "protocol": "osp2-fair-truth-mirror",
        "buyer_offer_limit": OFFER_LIMIT,
        "reply_order": "clockwise",
    }


def assemble(source, destination):
    """Assemble bytes already available to an authorized user, with no downloads."""
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination.exists():
        return compact_identity(destination)
    manifest = _pinned_manifest(ASSETS)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".compact256-") as tmp:
        staging = Path(tmp) / "package"
        staging.mkdir()
        for name, expected in manifest["files"].items():
            original = (ASSETS if name == "run.py" else source) / name
            if not _file_matches(original, expected):
                raise ValueError(f"Missing or different authorized Compact256 file: {original}")
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(original, target)
        shutil.copyfile(ASSETS / "manifest.json", staging / "manifest.json")
        identity = compact_identity(staging)
        try:
            staging.rename(destination)
        except OSError:
            if not destination.is_dir():
                raise
            return compact_identity(destination)
    return identity


def worker_command(package):
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        raise ValueError("V12 Compact256 requires Apple Silicon macOS and a Metal device")
    return [sys.executable, "-B", str(package / "run.py"), "--visits", str(VISITS)]


def worker_command_with_visits(package, *, visits, threads=1):
    # Reuse the verified launcher's environment and model flags. Its CLI only
    # accepts the budgets shipped with the original package.
    script = """
import os
from pathlib import Path
import runpy
import sys

root = Path(sys.argv[1])
launch = runpy.run_path(str(root / "run.py"))["launch"]
argv, env = launch(root, int(sys.argv[2]), None)
argv[argv.index("--threads") + 1] = sys.argv[3]
env["DOTNET_PROCESSOR_COUNT"] = sys.argv[3]
os.execve(argv[0], argv, env)
"""
    return [sys.executable, "-B", "-c", script, str(package), str(visits), str(threads)]


def command(verify=False, materials=None):
    package = _configuration()
    if materials is not None:
        print(json.dumps(assemble(materials, package), indent=2))
        return
    report = compact_identity(package)
    if verify:
        print(json.dumps(report, indent=2))
        return
    argv = worker_command(package)
    os.execv(argv[0], argv)
