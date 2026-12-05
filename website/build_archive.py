"""Index tracked prose while linking to its immutable repository revision."""

import re
import subprocess
from pathlib import Path
from urllib.parse import quote

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8")


def build_archive() -> dict:
    revision = git("rev-parse", "HEAD").strip()
    paths = git("ls-tree", "-r", "--name-only", "-z", revision).split("\0")
    documents = []
    for path in sorted(paths):
        if not path.endswith(".md") or not path.startswith(
            ("docs/", "datasets/", "integrations/")
        ):
            continue
        content = git("show", f"{revision}:{path}")
        heading = re.search(r"^# +(.+?)\s*$", content, re.MULTILINE)
        documents.append(
            {"title": heading.group(1) if heading else Path(path).stem,
             "path": path, "url": quote(path)}
        )
    return {"revision": revision, "documents": documents}
