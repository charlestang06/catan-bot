"""Verify a restored positive-seller evaluator and its installed research runtime."""

import argparse
import hashlib
import json
import platform
import sys
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
SOURCE_ZIP = "e02d6e09fc72875e3430c3ad82c9ec6c123577fe10dec0a97e243deb7dccd120"
EVALUATOR = "fa2739bed5e48bd292f1dd210d713f33eeefa148394ba933a3884a30d369d9af"
REFERENCE_RUNTIME = "ede621f6cdfa704523b4df86a56b85bac59f8c399df02abb7641224ff1347bab"
MANIFESTS = {
    "technical": "2c7f22d4511ec9905ce2d7231cdefe2b21058a63e27b5cf3ac4d41e673190551",
    "screen-one": "3fab82698164c913174090959110eea7926210ccf06bf95c1c1372a883f90ad2",
}
ARM_ORDER = ("v12", "v11", "buyer", "candidate")


def need(ok, message):
    if not ok:
        raise ValueError(message)


def fingerprint(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def canonical(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def source_files(directory):
    archive = HERE / "source.zip"
    need(fingerprint(archive) == SOURCE_ZIP, "positive-seller source archive fingerprint differs")
    with ZipFile(archive) as package:
        index = json.loads(package.read("package.json"))
    source = directory / "src/colonist_rl"
    files = {path.relative_to(source).as_posix(): fingerprint(path) for path in source.rglob("*")
             if path.suffix in {".py", ".json", ".pt", ".npz"} or path.name == "v8_reference_sources.zip"}
    files["pyproject.toml"] = fingerprint(directory / "pyproject.toml")
    need(files == index["files"] and canonical(files) == index["evaluator"] == EVALUATOR,
         "restored evaluator inventory differs from the positive-seller archive")
    return source, files


def stage_manifest(name, expected):
    spec = json.loads((HERE / f"{name}.json").read_bytes())
    need(canonical(spec) == expected and tuple(spec["arms"]) == ARM_ORDER,
         f"{name} manifest or arm order differs")
    return spec


def forbid_process(event, _details):
    if event in {"subprocess.Popen", "os.posix_spawn", "os.fork", "os.forkpty", "os.exec", "os.system"}:
        raise RuntimeError("installation verification cannot start a worker")


def verify(directory):
    source, files = source_files(directory)
    specs = {name: stage_manifest(name, expected) for name, expected in MANIFESTS.items()}

    sys.path.insert(0, str(source.parent))
    from colonist_rl import v9_research as runner

    need(Path(runner.__file__).resolve() == source / "v9_research.py", "Python imported a different evaluator")
    fields = {}
    for name, spec in specs.items():
        runner.validate(spec)
        lineup = spec["opponent_lineup"]
        fields[name] = lineup, runner._compact_components([*lineup, *spec["arms"].values()])
    need(fields["technical"] == fields["screen-one"], "stages use different installed runtime components")
    lineup, components = fields["technical"]
    identity = runner._lineup_identity(lineup, compact=components)
    need(identity["source"] == EVALUATOR, "production runner computed a different evaluator fingerprint")
    native = identity["compact256-native"]
    value = identity["compact_singleton_value"]
    v11 = identity["compact_ordinary"]
    need(native["visits"] == 256, "native search requires 256 visits")
    full = runner.digest(identity)
    matches = full == REFERENCE_RUNTIME
    return {
        "evaluator": identity["source"],
        "source_files": len(files),
        "manifests": dict(MANIFESTS),
        "native": {key: native[key] for key in ("manifest_sha256", "graph_sha256", "visits")},
        "cpu_value_service": {key: value[key] for key in ("manifest_sha256", "checkpoint_sha256")},
        "v11": {"selector": specs["technical"]["arms"]["v11"],
                "checkpoint_sha256": v11["runtime"]["checkpoint_sha256"], "identity_sha256": runner.digest(v11)},
        "full_runtime": full,
        "reference_full_runtime": REFERENCE_RUNTIME,
        "matches_reference_host_and_runtime": matches,
        "measurement": "reference_runtime" if matches else "new_measurement",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="patched evaluator root")
    args = parser.parse_args()
    platform.platform()  # Populate platform metadata before disabling child processes.
    sys.addaudithook(forbid_process)
    try:
        print(json.dumps(verify(args.directory.resolve()), indent=2, sort_keys=True))
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"Installation verification failed. {exc}\n")


if __name__ == "__main__":
    main()
