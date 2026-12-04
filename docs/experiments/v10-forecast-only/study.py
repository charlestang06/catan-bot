"""Freeze or archive the V10 hand-input comparison; gameplay uses colonist_rl.v9_research."""

import argparse
import json
import runpy
import shutil
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from colonist_rl import v9_research as runner

STUDY = Path(__file__).resolve().parent
ANALYSIS = STUDY.parent / "opponent-hand-forecast/live/analyze.py"
ROLES = ("development", "confirmation")


def file_sha(path):
    return sha256(path.read_bytes()).hexdigest()


def study_files():
    return {
        "PROTOCOL.md": file_sha(STUDY / "PROTOCOL.md"),
        "development.json": file_sha(STUDY / "development.json"),
        "confirmation.json": file_sha(STUDY / "confirmation.json"),
        "study.py": file_sha(Path(__file__)),
        "../opponent-hand-forecast/live/analyze.py": file_sha(ANALYSIS),
    }


def put_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def freeze():
    roles = {
        role: runner.validate(json.loads((STUDY / f"{role}.json").read_text())) for role in ROLES
    }
    if set(roles["development"]["boards"]) & set(roles["confirmation"]["boards"]):
        raise ValueError("development and confirmation overlap")
    identity = runner.identity()
    package = Path(runner.__file__).resolve().parent
    files = {
        str(p.relative_to(package)): file_sha(p)
        for p in sorted(package.rglob("*"))
        if p.suffix in {".py", ".json", ".pt", ".npz"}
    }
    files["pyproject.toml"] = file_sha(package.parents[1] / "pyproject.toml")
    if runner.digest(files) != identity["source"]:
        raise ValueError("package changed during source freeze")
    value = {
        "identity": identity,
        "study_files": study_files(),
        "package_files": files,
        "python_executable_sha256": file_sha(Path(sys.executable)),
    }
    path = STUDY / "freeze.json"
    if path.exists():
        old = json.loads(path.read_text())
        if value != {k: v for k, v in old.items() if k != "created_utc"}:
            raise ValueError("existing freeze differs from current runtime or study")
        return
    put_json(path, {"created_utc": datetime.now(UTC).isoformat(), **value})


def verify_freeze():
    record = json.loads((STUDY / "freeze.json").read_text())
    if record["study_files"] != study_files():
        raise ValueError("frozen study files changed")
    if record["identity"]["source"] != runner.digest(record["package_files"]):
        raise ValueError("frozen source list does not match runner identity")
    return record


def analyze(run_root, cache, frozen, roles=ROLES):
    analysis = runpy.run_path(str(ANALYSIS))
    summaries, archive_files = {}, {}
    for role in roles:
        panel = run_root / role
        manifest = runner.read(panel / "manifest.json")
        spec = json.loads((STUDY / f"{role}.json").read_text())
        if manifest["spec"] != spec:
            raise ValueError(f"unexpected {role} manifest")
        if role == "confirmation" and manifest["identity"] != frozen["identity"]:
            raise ValueError("confirmation runtime differs from the freeze")
        results = runner.read(panel / "results.json")
        blocks, references = {}, {}
        for arm, policy in spec["arms"].items():
            for board in spec["boards"]:
                binding = {
                    "board": board,
                    "policy": policy,
                    "identity": manifest["identity"],
                    "opponents": spec["opponent_lineup"],
                    "max_game_steps": spec["max_game_steps"],
                }
                key = runner.digest(binding)
                references[f"{arm}/{board}"] = key
                block_path = cache / f"{key}.json"
                block = runner.read(block_path)
                runner.check_block(block, binding)
                for row in block["rows"]:
                    analysis["validate_measurements"](row, arm == "candidate")
                blocks[arm, board] = block
                archive_files[f"cache/{key}.json"] = block_path
        if references != results["artifacts"]:
            raise ValueError("published block keys differ from expected bindings")
        if runner.summarize(spec, blocks)["comparisons"] != results["comparisons"]:
            raise ValueError("per-seat results disagree with runner comparison")
        summaries[role] = analysis["compare"](blocks, spec["boards"], "stock", "candidate")
        for name in ("manifest.json", "results.json"):
            archive_files[f"{role}/{name}"] = panel / name
    return summaries, archive_files


def outcome(summary):
    return "/".join(str(summary[k]) for k in ("resolved_wins", "games"))


def effect(estimate, scale=1.0, precision=2):
    if estimate is None:
        return "unavailable"
    mean = estimate["mean"] * scale
    bounds = estimate["board_ci95"]
    if bounds is None:
        return f"{mean:+.{precision}f} (interval unavailable)"
    low, high = (x * scale for x in bounds)
    return f"{mean:+.{precision}f} [{low:+.{precision}f}, {high:+.{precision}f}]"


def report(summaries):
    _dev, result = (summaries[r] for r in ROLES)
    stock, candidate = result["incumbent"], result["candidate"]
    win = result["win_rate_change"]
    criterion = win is not None and win["board_ci95"][0] > 0
    lines = [
        "# V10 with forecast hand inputs",
        "",
        (
            f"On eight fresh confirmation boards, plain V10 won **{outcome(candidate)}** with forecast "
            f"hands and **{outcome(stock)}** with stock hands. The paired change in win rate was "
            f"**{effect(win, 100, 1)} percentage points** (95% whole-board bootstrap interval). "
            f"The comparison gained {result['wins_gained']} seat wins and lost {result['wins_lost']}. "
            f"The superiority criterion was {'met' if criterion else 'unmet'}."
        ),
        "",
        (
            "Both arms used the released V10 outgoing-offer scoring. Only the focal hand estimates "
            "changed. Each faced three released V9 opponents in the production multi-offer market. "
            "Each layout rotated the focal player through all four seats. "
            "[Frozen protocol](PROTOCOL.md) · [Source, weights, engine and runtime](freeze.json)"
        ),
        "",
        "| Phase | Boards | Stock wins/games | Forecast wins/games | Unresolved stock / forecast |",
        "|---|---:|---:|---:|---:|",
    ]
    for phase in ROLES:
        section = summaries[phase]
        old, new = section["incumbent"], section["candidate"]
        lines.append(
            f"| {phase.capitalize()} | {len(section['boards'])} | {outcome(old)} | "
            f"{outcome(new)} | {old['unresolved_games']} / {new['unresolved_games']} |"
        )
    lines += [
        "",
        (
            "All times below are milliseconds. Each game contributes its per-call mean or its "
            "95th percentile. The p95 rows show the median of those game percentiles. The pooled "
            "row gives each quote call equal weight. Intervals resample the same eight boards in "
            "each arm, including all four seats, 10,000 times with seed 482911."
        ),
        "",
        "| Confirmation timing | Stock | Forecast | Paired change [95% interval] |",
        "|---|---:|---:|---:|",
    ]
    timing = result["latency_and_step_changes"]
    for metric, label in (
        ("mean_game_quote_ms_per_call", "Mean outgoing quote"),
        ("median_game_quote_p95_ms", "Outgoing quote p95"),
        ("quote_ms_per_call", "Pooled outgoing quote"),
        ("mean_game_decision_ms_per_call", "Mean ordinary decision"),
        ("median_game_decision_p95_ms", "Ordinary decision p95"),
        ("tracker_ms_per_game", "Tracker maintenance per game"),
    ):
        lines.append(
            f"| {label} | {stock[metric]:.2f} | {candidate[metric]:.2f} | {effect(timing[metric])} |"
        )
    lines += [
        "",
        (
            f"The arms made {stock['outgoing_quote_calls']:,} and {candidate['outgoing_quote_calls']:,} "
            "outgoing quote calls respectively, including calls that selected no offer. Their "
            "positions can diverge after a trade. The experiment establishes no latency equivalence."
        ),
        "",
        (
            "The requested default uses forecast hands with the released V10 offer scorer. "
            "The selector identities, observer scope, and scoring regression checks are separate "
            "release checks. The earlier study of joint supplier scoring has its own frozen "
            "[results and timing](../opponent-hand-forecast/live/README.md). The previously measured "
            "55.5% reduction in basket Brier score applies to those observer-only V9 histories. "
            "[Forecast benchmark](../opponent-hand-forecast/REPORT.md)"
        ),
        "",
        (
            "The [machine-readable summary](summary.json) includes board and seat outcomes and timing. "
            "The [original records](records/) contain all panel manifests, runner results, and scored "
            "blocks. From the repository root, verify and reproduce the report with "
            "`PYTHONPATH=src .venv/bin/python docs/experiments/v10-forecast-only/study.py verify`."
        ),
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "archive", "verify", "development"))
    parser.add_argument("--run-root", type=Path, default=Path("runs/v10-forecast-only"))
    parser.add_argument("--cache", type=Path, default=Path("runs/v10-forecast-only/cache"))
    args = parser.parse_args()
    if args.action == "freeze":
        freeze()
        return
    if args.action == "development":
        dev, _ = analyze(args.run_root, args.cache, None, roles=("development",))
        print(json.dumps(dev, indent=2, allow_nan=False))
        return
    frozen = verify_freeze()
    records = STUDY / "records"
    if args.action == "archive":
        summaries, files = analyze(args.run_root, args.cache, frozen)
        for relative, src in files.items():
            dst = records / relative
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists() and dst.read_bytes() != src.read_bytes():
                raise ValueError(f"conflicting archived record: {relative}")
            if not dst.exists():
                shutil.copyfile(src, dst)
        put_json(STUDY / "summary.json", summaries)
        (STUDY / "README.md").write_text(report(summaries))
    summaries, _ = analyze(records, records / "cache", frozen)
    if json.loads((STUDY / "summary.json").read_text()) != json.loads(json.dumps(summaries)):
        raise ValueError("archived results differ from summary")
    if (STUDY / "README.md").read_text() != report(summaries):
        raise ValueError("archived results differ from report")
    print("Verified development and confirmation records, summary and report.")


if __name__ == "__main__":
    main()
