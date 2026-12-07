"""Build the portable V13 source release from published, fingerprinted inputs."""

import argparse
from io import BytesIO
from pathlib import Path
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from scored_buyer import HERE, REPO, checked, inventory


def build():
    index = inventory()
    files = {}
    for name, original in index["git_files"].items():
        ref = f"{index['base_commit']}:{original}"
        raw = subprocess.check_output(["git", "-C", str(REPO), "cat-file", "blob", ref])
        files[f"v12-base/{name}"] = checked(raw, index["files"][name], name)
    for name in ("source.zip", "repeat-receipts.json.gz", "repeat-manifest.json", "native_singleton_buyer.py"):
        files[name] = (HERE / name).read_bytes()
    files["v13.py"] = (HERE / "scored_buyer.py").read_bytes()
    files["README.md"] = (HERE / "RELEASE.md").read_bytes()
    for name in ("LICENSE", "THIRD_PARTY.md", "pyproject.toml", "uv.lock", ".python-version"):
        files[name] = (REPO / name).read_bytes()
    bridge = Path("src/colonist_rl/adapters/osp_catanatron")
    for name in ("drive.py", "osp_board.py", "osp_game.py", "NOTICE", "LICENSE"):
        files[(bridge / name).as_posix()] = (REPO / bridge / name).read_bytes()
    for name in ("w10-referee-screen-one.zip", "w10-referee-screen-two.zip", "w10-referee-cross-stage.zip"):
        path = Path("docs/experiments/v13-pricing") / name
        files[path.as_posix()] = (REPO / path).read_bytes()
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for name, raw in sorted(files.items()):
            member = ZipInfo(f"v13.0.0-scored-buyer/{name}")
            member.external_attr = 0o100644 << 16
            archive.writestr(member, raw, compress_type=ZIP_DEFLATED)
    return data.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = build()
    with args.output.open("xb") as target:
        target.write(data)
