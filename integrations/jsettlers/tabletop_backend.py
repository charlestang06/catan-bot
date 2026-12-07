"""Build the pinned JSettlers Practice overlay and print its classpath entry."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

FORK = "https://github.com/charlestang06/JSettlers2.git"
BASE = "c5141056d8e3fff548817b3a1712eb66085e897b"
REVISION = "b57893ea653a7b3a75be1e40199832b4fe54299b"


def overlay(upstream_jar, cache):
    local = os.environ.get("JSETTLERS_TABLETOP_SOURCE")
    if local:
        source = Path(local).expanduser().resolve()
        result = cache / "tabletop-local.jar"
        build(source, upstream_jar, result)
        return result

    result = cache / f"tabletop-{REVISION}.jar"
    if not result.is_file():
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="tabletop-source-", dir=cache) as tmp:
            source = Path(tmp)
            subprocess.run(["git", "init", "--quiet", source], check=True)
            subprocess.run(["git", "-C", source, "fetch", "--quiet", "--depth=1",
                            "--no-tags", FORK, BASE, REVISION], check=True)
            subprocess.run(["git", "-C", source, "checkout", "--quiet", "--detach", REVISION], check=True)
            build(source, upstream_jar, result)
    return result


def build(source, upstream_jar, result):
    subprocess.run([sys.executable, "-B", source / "tabletop/build-overlay.py",
                    upstream_jar, result], stdout=sys.stderr, check=True)


if __name__ == "__main__":
    print(overlay(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()))
