"""Retrieve or verify the two pinned upstream STAC artifacts for a source rebuild."""

import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from urllib.request import urlopen


ARCHIVE = Path(__file__).resolve().parents[1] / "docs/experiments/tournament-replays-2026-12-02"
FILENAMES = {"situated_zip": "stac-situated-2018-05-04.zip", "sql_dump": "stac-human.sql"}


def verify(path, source):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != source["sha256"] or path.stat().st_size != source["bytes"]:
        raise ValueError(f"{path} differs from the pinned source")


def fetch(directory, verify_only=False):
    sources = json.loads((ARCHIVE / "report/stac/result.json").read_text())["sources"]
    if not verify_only:
        directory.mkdir(parents=True, exist_ok=True)
    for key, name in FILENAMES.items():
        path = directory / name
        source = sources[key]
        if verify_only or path.exists():
            verify(path, source)
        else:
            with tempfile.TemporaryDirectory(dir=directory) as tmp:
                download = Path(tmp) / name
                with urlopen(source["url"], timeout=90) as response, download.open("wb") as out:
                    shutil.copyfileobj(response, out)
                verify(download, source)
                download.replace(path)
        print(f"{source['sha256']}  {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ARCHIVE / "data")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    fetch(args.out, args.verify_only)
