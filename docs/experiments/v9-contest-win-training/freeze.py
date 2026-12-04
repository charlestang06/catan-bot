"""Verify development provenance and freeze the fitted evaluator before confirmation."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from colonist_rl.v9_research import digest, identity, read, validate

FIELDS = ("human-proxy", "all-v9")
WEIGHTS = Path("src/colonist_rl/planner/contest_win_weights.json")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(runtime, panels, study):
    develop = json.loads((study / "development-freeze.json").read_text())
    actual = {
        str(path.relative_to(runtime)): sha(path)
        for path in sorted((runtime / "src").rglob("*"))
        if path.suffix in {".py", ".json", ".pt", ".npz"}
    }
    actual["pyproject.toml"] = sha(runtime / "pyproject.toml")
    expected = dict(develop["source"])
    expected[str(WEIGHTS)] = json.loads((study / "fit.json").read_text())["weights_sha256"]
    assert expected == actual
    assert sha(study / "PROTOCOL.md") == develop["protocol"]
    assert all(sha(study / k) == v for k, v in develop["manifests"].items())
    run_identity = identity()
    payload = {
        "base_git_commit": "b4551f7e8421a095224d979d00595d36d64cb3e4",
        "runtime": run_identity,
        "files": actual,
        "fit": {
            name: sha(study / name)
            for name in (
                "PROTOCOL.md",
                "development-freeze.json",
                "futures.py",
                "fit.py",
                "fit.json",
                "fork-outcomes.jsonl.gz",
                "freeze.py",
            )
        },
        "source_panels": {},
        "confirmation": {},
    }
    seen = set()
    for field in FIELDS:
        panel = panels / f"development-{field}"
        binding = read(panel / "manifest.json")
        seen.update(binding["spec"]["boards"])
        payload["source_panels"][field] = {
            k: sha(panel / f"{k}.json") for k in ("manifest", "results")
        }
    for field in FIELDS:
        name = f"confirmation-{field}.json"
        spec = json.loads((study / name).read_text())
        validate(spec)
        assert len(spec["boards"]) == 16 and seen.isdisjoint(spec["boards"])
        seen.update(spec["boards"])
        bound = {"identity": run_identity, "spec": spec}
        payload["confirmation"][field] = {
            "manifest_sha256": sha(study / name),
            "runner_binding_sha256": digest(bound),
        }
    frozen = study / "confirmation-freeze.json"
    frozen.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    (study / WEIGHTS.name).write_bytes((runtime / WEIGHTS).read_bytes())
    with ZipFile(study / "candidate-runtime.zip", "w", compression=ZIP_DEFLATED) as out:
        for path in sorted(actual):
            out.write(runtime / path, f"candidate/{path}")
        for path in sorted((runtime / "tests").glob("*.py")):
            out.write(path, f"candidate/tests/{path.name}")
        for path in [
            frozen,
            *(
                study / name
                for name in (
                    *develop["manifests"],
                    "PROTOCOL.md",
                    "development-freeze.json",
                    "fit.json",
                    "fit.py",
                    "futures.py",
                    "freeze.py",
                )
            ),
        ]:
            out.write(path, f"study/{path.name}")
    with ZipFile(study / "candidate-runtime.zip") as bundle:
        assert bundle.testzip() is None
    print(f"Frozen source {run_identity['source']} and checkpoint {actual[str(WEIGHTS)]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runtime", "panels", "study"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    freeze(args.runtime, args.panels, args.study)
