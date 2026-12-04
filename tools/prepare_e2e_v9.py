"""Create a fresh copy of the released V9 and overlay the local end-to-end components."""

import argparse
import hashlib
import io
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path
from zipfile import ZipFile

from colonist_rl.e2e_v9 import V9_REVISION, V9_WHEEL_SHA256, verify_v9_tree


def prepare(output, wheel=None):
    root = Path(__file__).resolve().parents[1]
    if wheel is None:
        reference = (
            root / "docs/experiments/dynamic-market-arena/reference"
            / "colonist_rl-0.1.0-py3-none-any.whl"
        )
        if reference.is_file():
            wheel = reference
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"choose a new runtime directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temporary:
        staged = Path(temporary) / "runtime"
        if wheel is None:
            archive = subprocess.check_output(
                ["git", "archive", "--format=tar", V9_REVISION, "src"], cwd=root
            )
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as contents:
                contents.extractall(staged, filter="data")
        else:
            data = wheel.read_bytes()
            if hashlib.sha256(data).hexdigest() != V9_WHEEL_SHA256:
                raise ValueError("wheel differs from the authenticated V9 release")
            with ZipFile(io.BytesIO(data)) as contents:
                members = [n for n in contents.namelist() if n.startswith("colonist_rl/")]
                contents.extractall(staged / "src", members)
        target = staged / "src/colonist_rl"
        verify_v9_tree(target)
        for path in sorted((root / "src/colonist_rl").glob("e2e_*.py")):
            shutil.copyfile(path, target / path.name)
        staged.rename(output)
    return output / "src"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--wheel", type=Path, help="stage the exact released V9 wheel")
    args = parser.parse_args()
    print(prepare(args.output, args.wheel))
