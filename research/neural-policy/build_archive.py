"""Create, reconstruct, or verify the first-party historical source distribution."""

import argparse
import ast
import gzip
import hashlib
import io
import json
import re
import tarfile
import zipfile
from collections import defaultdict
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
V9 = Path("docs/experiments/e2e-v9")
V10 = Path("docs/experiments/e2e-v10-v11")
FROZEN = {
    "imitation-1024": "runs/e2e-v9/runtime-imitation-1024",
    "historical-v8": "runs/e2e-v9/runtime-v8-selfplay-deep",
    "graph-endpoint": "runs/e2e-v9/runtime-large-1024-final-eval",
    "multi-offer-v9": "runs/e2e-v9/production-market/runtime",
    "domestic-crossover": "runs/e2e-v9/domestic-control-canonical/runtime",
    "public-event-memory": "runs/e2e-v9/public-event-memory/runtime",
    "whole-midgame-turns": "runs/e2e-v9/whole-midgame-turns/runtime",
    "pretrained-v9": "runs/e2e-v9/pretrained-prior/runtime",
    "league-factory": "runs/e2e-v10-v11/combined/factory-runtime",
}
STUDIES9 = (
    "production-market",
    "domestic-control-crossover",
    "large-production-market",
    "whole-midgame-turns",
    "public-event-memory",
    "pretrained-prior",
    "pretrained-locked-test",
)
STUDIES10 = (
    "championship-opening",
    "championship-market",
    "championship-league",
    "championship-horizon",
    "combined",
    "ordinary-training",
    "search-opponents",
    "population-ppo",
    "joint-turn-ppo",
    "joint-league",
    "payment-league",
    "field-reweighted-league",
    "paired-terminal-league",
    "terminal-tail-average",
    "market-discard-training",
    "turn-sequence-forks",
    "sequence-learning",
    "whole-turn-benchmark",
    "whole-turn-head-cross",
)
EXTRAS = {
    "evaluation": (
        "score.py",
        "score_training_successors.py",
        "league_milestones.py",
        "single_field.py",
        "field_screen.py",
    ),
    "matched-futures": (
        "public_ledger.py",
        "roots.py",
        "directions.py",
        "pipeline.py",
        "outgoing/census.py",
    ),
    "critic-feature-stop": ("learner.py", "design.py", "objective.py"),
    "road-sites": ("geometry.py",),
    "tournament-spending": ("encoder.py",),
}
TOOLS = (
    "prepare_e2e_v9.py",
    "e2e_domestic_attribution.py",
    "e2e_domestic_crossover.py",
    "e2e_domestic_crossover_analysis.py",
    "e2e_memory_sensitivity.py",
    "e2e_public_memory_data.py",
    "e2e_public_memory_fit.py",
    "e2e_production_dagger.py",
    "e2e_production_dagger_core.py",
    "e2e_whole_turns.py",
    "e2e_fit_whole_turns.py",
    "e2e_whole_turns_schedule.py",
    "e2e_report_whole_turns.py",
    "e2e_price_forks.py",
    "e2e_summarize_production.py",
    "e2e_three_studies_report.py",
    "e2e_matched_inference.py",
)
V9_ENTRY = (
    "queue-large-imitation.py",
    "select-large-1024.py",
    "large-1024-final-study.py",
    "large-1024-milestone-v9.py",
    "verify-current-large-v8.py",
)
TEXT_SUFFIXES = {".py", ".sh", ".cs", ".csproj", ".json", ".md", ".toml", ".patch"}
# Fail closed on location-sensitive or secret material. Matched inputs must be reviewed.
UNSAFE = re.compile(
    rb"/(?:Users|home|Volumes)/[^/\s]+/|/private/(?:tmp|var)/|/(?:opt)/homebrew/|[A-Za-z]:\\Users\\|"
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{30,}|"
    rb"github_pat_[A-Za-z0-9_]{35,}|\b(?:sk-[A-Za-z0-9_-]{30,}|AKIA[A-Z0-9]{16})\b"
)
ROOT_NAME = "colonist-neural-research-source"
INDEX = "SOURCE-CONTENTS.json"
MANUAL = "research/neural-policy/"


def digest(b):
    return hashlib.sha256(b).hexdigest()


def canonical(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode()


def valid_name(name):
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or str(p) != name or "\\" in name:
        raise ValueError(f"Invalid relative path: {name}")


def validate(name, data):
    valid_name(name)
    if PurePosixPath(name).suffix not in TEXT_SUFFIXES and name != "LICENSE":
        raise ValueError(f"Unexpected format: {name}")
    if not data and name.endswith("__init__.py"):
        return
    data.decode("utf8")
    if UNSAFE.search(data) or b"\0" in data:
        raise ValueError(f"Unexpected machine path, token, or binary material: {name}")


def published(files):
    return {
        name: {"bytes": len(data), "sha256": digest(data)} for name, data in sorted(files.items())
    }


def historical(root):
    files = {}
    portability = {}

    def include(path):
        path = Path(path)
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"Missing original source: {path}")
        name = path.relative_to(root).as_posix()
        data = path.read_bytes()
        if name == "docs/experiments/e2e-v9/pretrained-prior/run.sh":
            old = b"/" + b"private/tmp/colonist-lanzenbrecher-dotnet/dotnet"
            if data.count(old) != 1:
                raise ValueError("Unexpected historical SDK setting")
            portability[name] = {
                "original_sha256": digest(data),
                "change": "Resolve the optional .NET SDK default using PATH; DOTNET_SDK still overrides it.",
            }
            data = data.replace(old, b"dotnet")
        validate(name, data)
        files[name] = data

    include(root / "LICENSE")
    packages = {}
    objects = {}
    # Keep one physical source per distinct implementation of a package member.
    for runtime, base in FROZEN.items():
        home = root / base / "src/colonist_rl"
        members = {}
        if not (home / "__init__.py").is_file():
            raise ValueError(f"Frozen research package missing: {base}")
        for path in sorted(home.rglob("*.py")):
            member = path.relative_to(home.parent).as_posix()
            data = path.read_bytes()
            if path.is_symlink():
                raise ValueError(f"Unexpected runtime symlink: {path}")
            sha = digest(data)
            identity = (member, sha)
            if identity not in objects:
                location = f"frozen/{runtime}/src/{member}"
                validate(location, data)
                files[location] = data
                objects[identity] = location
            members[member] = objects[identity]
        # One historical runtime also placed its local helper package on PYTHONPATH.
        # Map these exact files so the restored import root includes them too.
        for path in sorted((home.parent / "tools").glob("*.py")):
            member = path.relative_to(home.parent).as_posix()
            data = path.read_bytes()
            if (root / member).is_file() and (root / member).read_bytes() == data:
                include(root / member)
                members[member] = member
            else:
                location = f"frozen/{runtime}/src/{member}"
                validate(location, data)
                files[location] = data
                members[member] = location
        packages[runtime] = {"original_root": base, "members": members}
    files["frozen/runtimes.json"] = canonical(packages)
    # The fitted graph's own signed learner fingerprints identify the training implementation.
    graph = json.loads((root / V9 / "large-1024-training.json").read_bytes())
    verified_graph = {
        m: digest(files[packages["imitation-1024"]["members"]["colonist_rl/" + m]])
        for m in graph["learner_sources"]
    }
    if verified_graph != graph["learner_sources"]:
        raise ValueError("Graph fitter and frozen training report disagree")
    graph_info = {
        k: graph[k]
        for k in (
            "config",
            "learner_sources",
            "candidate",
            "training_boards",
            "validation_boards",
            "training_choices",
            "validation_choices",
            "sampled_choices",
        )
    }
    files["frozen/graph-training-registration.json"] = canonical(graph_info)
    verified = {}
    # Check the exact contemporaneous code archives for the three V9 experiments.
    for runtime, folder, filename in (
        ("whole-midgame-turns", "whole-midgame-turns", "native-runtime.zip"),
        ("domestic-crossover", "domestic-control-crossover", "canonical-source.zip"),
        ("public-event-memory", "public-event-memory", "reproduction.tar.gz"),
    ):
        path = root / V9 / folder / filename
        if filename.endswith(".zip"):
            with zipfile.ZipFile(path) as z:
                source = {p: z.read(p) for p in z.namelist() if p.endswith(".py")}
        else:
            with tarfile.open(path, "r:gz") as t:
                source = {
                    m.name: t.extractfile(m).read()
                    for m in t
                    if m.isfile() and m.name.endswith(".py")
                }
        for member, data in source.items():
            if member.startswith("src/colonist_rl/"):
                actual = files[packages[runtime]["members"][member.removeprefix("src/")]]
            else:
                include(root / member)
                actual = files[member]
            if actual != data:
                raise ValueError(f"Archived source differs: {runtime}/{member}")
        verified[runtime] = {
            "source_archive_sha256": digest(path.read_bytes()),
            "verified_python_files": len(source),
        }
    for base, names in ((V9, STUDIES9), (V10, STUDIES10)):
        for study in names:
            folder = root / base / study
            for pattern in ("*.py", "*.sh", "protocol.json", "PROTOCOL.md"):
                for path in sorted(folder.glob(pattern)):
                    include(path)
    for path in sorted((root / V9 / "pretrained-prior/bridge").glob("*")):
        if path.suffix in (".cs", ".csproj"):
            include(path)
    for sub in ("public-event-memory/replication", "whole-midgame-turns/production"):
        for path in sorted((root / V9 / sub).glob("*.py")):
            include(path)
    for scope, paths in EXTRAS.items():
        for name in paths:
            path = root / V10 / scope / name
            if path.is_file():
                include(path)
    opening = root / "docs/experiments/competitive-opening-2026-12-02"
    for filename in ("audit_brazil_final.py", "study.py", "replay-fork/protocol.json"):
        include(opening / filename)
    for name in TOOLS:
        include(root / "tools" / name)
    for name in V9_ENTRY:
        include(root / "runs/e2e-v9" / name)
    # Include reusable local helpers reached by named imports or explicitly written script paths.
    all_py = defaultdict(list)
    for path in (root / V10).rglob("*.py"):
        all_py[path.stem].append(path)
    seen = set()
    while True:
        pending = [
            name
            for name in files
            if name.endswith(".py") and name not in seen and not name.startswith("frozen/")
        ]
        if not pending:
            break
        for name in sorted(pending):
            seen.add(name)
            tree = ast.parse(files[name])
            p = root / name
            for node in ast.walk(tree):
                requested = []
                if isinstance(node, ast.ImportFrom) and node.module:
                    requested.append(node.module.split(".")[0])
                    if node.module.startswith("tools."):
                        helper = root / (node.module.replace(".", "/") + ".py")
                        if helper.is_file():
                            include(helper)
                if isinstance(node, ast.Import):
                    requested.extend(a.name.split(".")[0] for a in node.names)
                for module in requested:
                    for candidate in (
                        p.parent / (module + ".py"),
                        root / "tools" / (module + ".py"),
                    ):
                        if candidate.is_file() and module != "__init__":
                            include(candidate)
                            break
                    else:
                        if name.startswith(V10.as_posix() + "/") and len(all_py[module]) == 1:
                            include(all_py[module][0])
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    v = node.value
                    if (
                        v.endswith(".py")
                        and not v.startswith("/")
                        and ".." not in v.split("/")
                        and "\n" not in v
                    ):
                        for candidate in (
                            p.parent / v,
                            root / V10 / v,
                            root / V9 / v,
                            root / "docs/experiments" / v,
                            root / v,
                        ):
                            if candidate.is_file():
                                include(candidate)
                                break
    identity = json.loads((root / V10 / "paired-terminal-league/implementation.json").read_bytes())[
        "sources"
    ]
    for name, sha in identity.items():
        if name.endswith((".py", ".sh")):
            include(root / name)
            if digest(files[name]) != sha:
                raise ValueError(f"Original terminal learner differs: {name}")
    # Only these frozen configuration inputs are admitted alongside source.
    for p in (
        V10 / "championship-opening/inputs.json",
        V10 / "paired-terminal-league/implementation.json",
        V10 / "terminal-tail-average/registration.json",
        V9 / "large-1024-endpoint-protocol.json",
    ):
        include(root / p)
    for name in ("README.md", "build_archive.py"):
        files[MANUAL + name] = (HERE / name).read_bytes()
    publication = HERE.parent.parent
    for name in (
        "docs/neural-policy-results.md",
        "docs/v9-research.md",
        "docs/research/neural-policy/paired-wins.json",
        "docs/research/neural-policy/study-details.json",
        "docs/research/neural-policy/closeout.json",
        "docs/research/neural-policy/verify.py",
    ):
        files[name] = (publication / name).read_bytes()
    with zipfile.ZipFile(root / V9 / "domestic-control-crossover/canonical-source.zip") as source:
        files["frozen/domestic-crossover/pyproject.toml"] = source.read("pyproject.toml")
    source_freeze = json.loads((root / V10 / "paired-terminal-league/freeze.json").read_bytes())
    files["frozen/terminal-environment.json"] = canonical(
        {
            "torch": source_freeze["torch"],
            "device": source_freeze["device"],
            "external_native_identities": source_freeze["native"],
            "original_freeze_sha256": digest(
                (root / V10 / "paired-terminal-league/freeze.json").read_bytes()
            ),
        }
    )
    files["frozen/verification.json"] = canonical(
        {
            "archived_v9_code": verified,
            "terminal_implementation": identity,
            "portability_adaptations": portability,
            "graph_original_report_sha256": digest(
                (root / V9 / "large-1024-training.json").read_bytes()
            ),
        }
    )
    for name, data in files.items():
        validate(name, data)
    return files


def from_extracted(root):
    index = json.loads((root / INDEX).read_bytes())
    files = {}
    if index["format"] != "first-party-neural-research-sources-v1":
        raise ValueError("Unknown release index")
    for name, entry in index["files"].items():
        valid_name(name)
        path = root / name
        if path.is_symlink():
            raise ValueError(f"Unexpected symbolic link: {name}")
        data = path.read_bytes()
        validate(name, data)
        if len(data) != entry["bytes"] or digest(data) != entry["sha256"]:
            raise ValueError(f"Invalid source: {name}")
        files[name] = data
    return files


def pack(files, output):
    all_files = dict(files)
    all_files[INDEX] = canonical(
        {"format": "first-party-neural-research-sources-v1", "files": published(files)}
    )
    with (
        output.open("xb") as stream,
        gzip.GzipFile(
            filename="", mode="wb", fileobj=stream, mtime=0, compresslevel=9
        ) as compressed,
        tarfile.open(fileobj=compressed, mode="w", format=tarfile.GNU_FORMAT) as tar,
    ):
        for name, data in sorted(all_files.items()):
            info = tarfile.TarInfo(ROOT_NAME + "/" + name)
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            info.size = len(data)
            info.mtime = 0
            tar.addfile(info, io.BytesIO(data))
    with tarfile.open(output, "r:gz") as tar:
        members = list(tar)
        if len(members) != len(all_files) or any(not m.isfile() for m in members):
            raise ValueError("Bad archive members")
        for member in members:
            name = member.name.removeprefix(ROOT_NAME + "/")
            if name not in all_files or tar.extractfile(member).read() != all_files[name]:
                raise ValueError(f"Bad archive entry: {name}")
    print(f"{digest(output.read_bytes())}  {output.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    build = subs.add_parser("build")
    build.add_argument("--source-root", type=Path, required=True)
    build.add_argument("--output", type=Path, required=True)
    for cmd in ("verify", "runtime"):
        c = subs.add_parser(cmd)
        c.add_argument("source", type=Path)
        if cmd == "runtime":
            c.add_argument("name", choices=sorted(FROZEN))
            c.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.command == "build":
        root = args.source_root.resolve()
        files = from_extracted(root) if (root / INDEX).is_file() else historical(root)
        pack(files, args.output)
        return
    files = from_extracted(args.source)
    if args.command == "verify":
        print(f"{len(files)} source and metadata files verified")
        return
    models = json.loads(files["frozen/runtimes.json"])
    args.destination.mkdir(parents=True, exist_ok=False)
    for name, source in models[args.name]["members"].items():
        valid_name(name)
        dest = args.destination / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(files[source])
    print(f"Materialized {args.name} under {args.destination}")


if __name__ == "__main__":
    main()
