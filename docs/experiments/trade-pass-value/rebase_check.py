"""Apply the standalone opt-in commit to a clean export of the subsequent main revision."""

import argparse
import gzip
import importlib.util
import inspect
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MAIN = "4d94d3d3f32f5f38beff0e6eac45f6ba1d6de45a"
OPTION = "ab93442e3232729e685f21ea6c10d2ecf4ab368d"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def check(export):
    sys.path.insert(0, str(export / "src"))
    import verify_package as parity
    from colonist_rl.planner import PlannerPolicy
    from colonist_rl.planner.learned_trade import LearnedTradePlanner
    native_spec = importlib.util.spec_from_file_location(
        "published_control_replay", HERE / "default/native_replay.py"
    )
    replay = importlib.util.module_from_spec(native_spec)
    native_spec.loader.exec_module(replay)

    for cls in (PlannerPolicy, LearnedTradePlanner):
        assert Path(inspect.getfile(cls)).resolve().is_relative_to(export / "src")
        assert cls()._bank_settlement is None and cls().identity == "public-planner-v6"
    tests = [
        "tests/test_learned_trade_planner.py",
        "tests/test_finish_protected_priced_trade.py",
        "tests/test_incoming_trade_risk.py",
        "tests/test_bank_settlement.py",
    ]
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests],
        cwd=export, env={**os.environ, "PYTHONPATH": str(export / "src")},
        capture_output=True, text=True,
    )
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    with gzip.open(HERE / "default/smoke/cases.jsonl.gz", "rt") as stream:
        rows = [json.loads(line) for line in stream]
    native = []
    for row in rows:
        board, seat = row["board"], row["seat"]
        slot = next(s for s in parity.native.BOARDS[str(board)]["slots"] if s["seat"] == seat)
        trace, winner, rolls = replay.standalone(board, slot)
        expected = row["arms"]["default"]
        assert (trace, winner, list(map(list, rolls))) == (
            expected["trace"], expected["winner"], expected["rolls"]
        )
        native.append(dict(board=board, seat=seat, trace=trace, winner=winner))
    learned = [
        parity.trajectory(panel, board, seat)
        for panel in ("smoke", "confirmation")
        for board, seat in parity.SLOTS[panel]
    ]
    return {
        "tested_main": MAIN, "optional_commit": OPTION, "default_bank_settlement": "off",
        "test_modules": tests, "test_status": result.stdout.strip().splitlines()[-1].split(" in ")[0],
        "native_control_replays": native, "learned_replays": learned, "recorded_views": parity.corpus(),
    }


def main(output):
    with tempfile.TemporaryDirectory(prefix="catan-trade-main-") as tmp:
        export = Path(tmp).resolve()
        archive = git("archive", MAIN)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(export, filter="data")
        patch = git("show", "--format=", "--binary", OPTION)
        for args in (["--check"], []):
            subprocess.run(["git", "apply", *args], input=patch, cwd=export, check=True)
        report = check(export)
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(report["test_status"], report["recorded_views"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "package-new-main.json")
    main(parser.parse_args().output)
