"""Review saved local Colonist decisions through the common seat adapter."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from ..observation_io import _envelope
from ._native_replay import NATIVE_POLICIES, V11_POLICIES
from .seat import SEAT_POLICIES, seat_policy_factory
from .trace_actions import export_actions, review_choices

RELEASE_POLICIES = (*V11_POLICIES, *NATIVE_POLICIES)


def _action_exports(path):
    if path.suffix.lower() != ".zip":
        raw = path.read_bytes()
        yield str(path), hashlib.sha256(raw).hexdigest(), json.loads(raw)
        return

    with ZipFile(path) as archive:
        members = sorted(
            name
            for name in archive.namelist()
            if name.startswith("local-actions/") and name.endswith(".json")
        )
        if len(members) != len(set(members)):
            raise ValueError("replay bundle contains duplicate action exports")
        for name in members:
            raw = archive.read(name)
            yield f"{path}!{name}", hashlib.sha256(raw).hexdigest(), json.loads(raw)
    if not members:
        exported = export_actions(path)
        yield str(path), exported["source_sha256"], exported


def _review_release(policy, filename, export, args):
    import_root = args.release_root.resolve() / "src"
    if not (import_root / "colonist_rl/__init__.py").is_file():
        raise ValueError("the release root must contain src/colonist_rl")
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        (str(import_root), str(Path(__file__).resolve().parents[3]))
    )
    helper = Path(__file__).with_name("_native_replay.py")
    with TemporaryDirectory(prefix="colonist-replay-") as temporary:
        export_path = Path(temporary) / "actions.json"
        export_path.write_text(json.dumps(export), encoding="utf-8")
        command = [
            args.release_python or sys.executable,
            "-B",
            str(helper),
            str(export_path),
            "--policy",
            policy,
        ]
        if args.seed is not None:
            command += ["--seed", str(args.seed)]
        if args.decision:
            command += ["--decision", *map(str, args.decision)]
        if args.limit is not None:
            command += ["--limit", str(args.limit)]
        completed = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    if completed.returncode:
        details = completed.stderr.strip() or completed.stdout.strip()
        raise ValueError(f"{policy} could not review {filename}: {details}")
    return json.loads(completed.stdout)


def _records(paths):
    for path in paths:
        for source, digest, export in _action_exports(path):
            format_name = (
                "catan-bot.referee-actions"
                if isinstance(export, dict) and export.get("format") == "catan-bot.referee-actions"
                else "catan-bot.browser-actions"
            )
            _envelope(export, format_name)
            records = export["actions"]
            if not isinstance(records, list) or not records:
                raise ValueError(f"{source} contains no recorded decisions")
            yield source, digest, export


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "replays", type=Path, nargs="+", help="local trace, actions JSON, or bundle"
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--policy", choices=SEAT_POLICIES + RELEASE_POLICIES, default="v9")
    source.add_argument("--model-factory", help="importable module:callable accepting the seat ID")
    parser.add_argument(
        "--release-root", type=Path, help="matching V11/V12/V13 evaluator or release"
    )
    parser.add_argument("--release-python", help="release Python interpreter")
    parser.add_argument("--seed", type=int, help="seed used by the recorded local referee")
    parser.add_argument(
        "--decision", type=int, nargs="+", help="positions to query a release model"
    )
    parser.add_argument("--limit", type=int, help="limit on release model queries")
    parser.add_argument("--output", type=Path, help="write JSON to a new file")
    args = parser.parse_args(argv)
    release_policy = args.policy in RELEASE_POLICIES
    if release_policy and args.release_root is None:
        parser.error("this policy needs --release-root")
    if args.policy in NATIVE_POLICIES and args.seed is None:
        parser.error("this native policy needs the recorded referee's --seed")
    if not release_policy and any(
        value is not None
        for value in (args.release_root, args.release_python, args.seed, args.decision, args.limit)
    ):
        parser.error("release reconstruction options require V11, V12, or V13")

    try:
        reviews = []
        if release_policy:
            for filename, digest, export in _records(args.replays):
                report = _review_release(args.policy, filename, export, args)
                reviews.append({"source": filename, "source_sha256": digest, **report})
        else:
            with seat_policy_factory(args.policy, args.model_factory) as create_policy:
                for filename, digest, export in _records(args.replays):
                    decisions = export["actions"]
                    reviews.append(
                        {
                            "source": filename,
                            "source_sha256": digest,
                            "recorded_decisions": len(decisions),
                            "choices": list(review_choices(decisions, create_policy)),
                        }
                    )
        result = {
            "format": "catan-bot.colonist-replay-review",
            "version": 1,
            "policy": args.model_factory or args.policy,
            "replays": reviews,
        }
        encoded = json.dumps(result, indent=2, allow_nan=False) + "\n"
        if args.output is None:
            sys.stdout.write(encoded)
        else:
            with args.output.open("x", encoding="utf-8") as output:
                output.write(encoded)
    except (
        AttributeError,
        BadZipFile,
        ImportError,
        KeyError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
    ) as error:
        parser.error(str(error))
    return 0
