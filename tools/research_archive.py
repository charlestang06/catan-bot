"""Verify and optionally restore a release evidence bundle to its recorded paths."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "research" / "archives.json"


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verify_and_restore(bundle, root=None):
    index = json.loads(INDEX.read_text())
    if sha256(bundle) != index["sha256"]:
        raise ValueError("evidence bundle SHA-256 mismatch")

    with ZipFile(bundle) as archive:
        files = index["files"]
        if sorted(archive.namelist()) != sorted(files):
            raise ValueError("unexpected evidence bundle inventory")
        for name, recorded in files.items():
            entry = archive.getinfo(name)
            if entry.file_size != recorded["size"]:
                raise ValueError(f"wrong evidence file size: {name}")
            with archive.open(entry) as source:
                if hashlib.file_digest(source, "sha256").hexdigest() != recorded["sha256"]:
                    raise ValueError(f"evidence file SHA-256 mismatch: {name}")
        if root is None:
            return len(files)

        root = root.resolve()
        for name, recorded in files.items():
            target = root / name
            if target.resolve() != target:
                raise ValueError(f"evidence path crosses a symlink: {target}")
            if target.exists() and sha256(target) != recorded["sha256"]:
                raise ValueError(f"refusing to replace existing evidence: {target}")

        for name in files:
            target = root / name
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=target.parent, delete=False) as temp:
                staged = Path(temp.name)
                try:
                    temp.write(archive.read(name))
                    temp.close()
                    os.link(staged, target)
                finally:
                    staged.unlink()
    return len(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--restore", action="store_true", help="restore to the repository tree")
    args = parser.parse_args()
    try:
        count = verify_and_restore(args.bundle, ROOT if args.restore else None)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    action = "Verified and restored" if args.restore else "Verified"
    print(f"{action} {count} evidence files")


if __name__ == "__main__":
    main()
