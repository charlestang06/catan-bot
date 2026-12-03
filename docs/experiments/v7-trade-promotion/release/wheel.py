"""Check the wheel's package bytes and run its real CLI and robot worker outside the checkout."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def check(wheel, winner):
    output = {}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        package = folder / "installed"
        with ZipFile(wheel) as archive:
            package_source = {
                name
                for name in archive.namelist()
                if name.startswith("colonist_rl/") and name.endswith(".py")
            }
            source = {
                str(p.relative_to(ROOT / "src")) for p in (ROOT / "src/colonist_rl").rglob("*.py")
            }
            assert source == package_source
            for name in sorted(source):
                assert archive.read(name) == (ROOT / "src" / name).read_bytes()
            assert all(
                not name.startswith(("docs/", "runs/", "datasets/")) for name in archive.namelist()
            )
            archive.extractall(package)
        env = {**os.environ, "PYTHONPATH": str(package), "PYTHONDONTWRITEBYTECODE": "1"}

        def run(*args):
            return subprocess.run(
                [sys.executable, *map(str, args)],
                cwd=folder,
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )

        def report(name):
            return json.loads((folder / name).read_text())

        run(HERE / "adapter.py", "--source", package, "--output", folder / "adapter.json")
        output["robot"] = report("adapter.json")
        for mode, flags in (("normal", []), ("no_focal_offers", ["--no-planner-trades"])):
            run(
                "-m",
                "colonist_rl",
                "simulate",
                "--candidate",
                "planner",
                "--games",
                1,
                "--seed",
                199209910,
                *flags,
                "--output",
                folder / "cli.json",
            )
            cli = report("cli.json")
            assert (
                cli["finished_games"] == cli["resolved_games"] == 1 and cli["status"] == "complete"
            )
            assert cli["unresolved_games"] == 0 and cli["outcomes"][0]["truncated"] is False
            expected = "public-planner-v7" + (
                "+" + output["robot"]["trade_identity"] if mode == "normal" else ""
            )
            assert cli["candidate_identity"] == expected
            if mode == "normal":
                assert cli["focal_offers"] > 0
            else:
                # The evaluator omits focal proposal counters when that window is disabled.
                assert "focal_offers" not in cli and "focal_offers" not in cli["outcomes"][0]
            output[mode] = {
                k: cli[k]
                for k in (
                    "candidate_identity",
                    "finished_games",
                    "resolved_games",
                    "focal_offers",
                    "focal_offers_accepted",
                    "wins",
                )
                if k in cli
            }
        run(
            HERE.parent / "release_parity.py",
            winner,
            "smoke",
            "--source",
            package,
            "--output",
            folder / "smoke.json",
        )
        output["smoke"] = report("smoke.json")
        output["matching_python_files"] = len(source)
        output["wheel_sha256"] = sha256(wheel.read_bytes()).hexdigest()
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("winner", choices=["learned"])
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = check(args.wheel.resolve(), args.winner)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["matching_python_files"], "Python sources verified", result["normal"])
