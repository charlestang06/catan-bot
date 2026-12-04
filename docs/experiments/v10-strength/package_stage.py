"""Verify and archive one completed three-field stage of the production V9 strength study."""

import argparse
import gzip
import hashlib
import io
import json
import tarfile
import tempfile
from pathlib import Path

from analyze import FIELDS, analyze

from colonist_rl.v9_research import check_block, digest, read, summarize

HERE = Path(__file__).resolve().parent


def collect(stage, records, cache):
    """Require all field receipts, the checked-in specifications, and every original game block."""
    files, manifests, results = {}, {}, {}
    boards = set()
    for field in FIELDS:
        directory = records / field
        spec = json.loads((HERE / "inputs" / stage / f"{field}.json").read_bytes())
        manifest = read(directory / "manifest.json")
        result = read(directory / "results.json")
        if manifest["spec"] != spec:
            raise ValueError(f"{field}: frozen runner manifest differs from the checked-in input")
        if manifests:
            first = next(iter(manifests.values()))
            if (
                any(
                    spec[k] != first["spec"][k]
                    for k in ("role", "arms", "reference", "max_game_steps")
                )
                or manifest["identity"] != first["identity"]
            ):
                raise ValueError(f"{field}: incompatible field source or stage design")
        if boards.intersection(spec["boards"]) or len(set(spec["boards"])) != len(spec["boards"]):
            raise ValueError(f"{field}: repeated board inside stage")
        boards.update(spec["boards"])
        if spec["reference"] != "reference" or spec["arms"]["reference"] != "v9-discard-value":
            raise ValueError(f"{field}: unexpected reference policy")
        manifests[field], results[field] = manifest, result
        for filename in ("manifest.json", "results.json"):
            files[f"records/{field}/{filename}"] = (directory / filename).read_bytes()
        blocks = {}
        expected = {}
        for arm, selector in spec["arms"].items():
            for board in spec["boards"]:
                binding = {
                    "identity": manifest["identity"],
                    "board": board,
                    "policy": selector,
                    "opponents": spec["opponent_lineup"],
                    "max_game_steps": spec["max_game_steps"],
                }
                key = digest(binding)
                expected[f"{arm}/{board}"] = key
                path = cache / f"{key}.json"
                blocks[arm, board] = read(path)
                check_block(blocks[arm, board], binding)
                files[f"cache/{key}.json"] = path.read_bytes()
        if {**summarize(spec, blocks), "artifacts": expected} != result:
            raise ValueError(f"{field}: original results do not reproduce from game blocks")
    return files, manifests, results


def archive(path, files):
    """Original bytes, canonical tar headers and constant gzip timestamp."""
    with (
        path.open("wb") as raw,
        gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as stream,
        tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as tar,
    ):
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))


def report(stage, manifests, receipts, summary, block_count, checksum):
    spec = manifests[FIELDS[0]]["spec"]
    reference = spec["reference"]
    first = [reference, *(a for a in sorted(spec["arms"]) if a != reference)]
    roles = {
        "development": "Development panels were used to select policies for further experiments.",
        "confirmation": "The confirmation role and its full assignments are recorded in the frozen manifests.",
        "smoke": "Smoke panels check that the runner and policies can finish games.",
    }
    inference = (
        "The frozen confirmation rule uses this interval and p-value."
        if spec["role"] == "confirmation"
        else "The interval and p are descriptive for exploratory selection."
    )
    lines = [
        f"# Strength study — {stage}",
        "",
        f"{roles[spec['role']]} The reference is `{spec['arms'][reference]}`. Every board was played once from each of four focal seats in the production multi-offer market, with a {spec['max_game_steps']:,}-step cap.",
        "",
        "| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for arm in first:
        overall, paired = summary[arm]["overall"], summary[arm]["paired"]
        cells = []
        for field in FIELDS:
            stats = summary[arm]["fields"][field]
            desc = f"{stats['wins']}/{stats['n']}"
            if arm != reference:
                matched = receipts[field]["comparisons"][arm]
                desc += (
                    f" (+{matched['wins_gained']}/−{matched['wins_lost']})"
                    if matched["resolved"]
                    else f" ({matched['unresolved_pairs']} unresolved)"
                )
            cells.append(desc)
        change, p = "—", "—"
        if arm != reference and not paired["unresolved"]:
            lo, hi = paired["board_bootstrap_95_pp"]
            change = f"{paired['difference_pp']:+.1f} [{lo:+.1f}, {hi:+.1f}]"
            p = f"{paired['board_sign_flip_p']:.4f}"
        latency = f"{overall['median_p95_ms']:.2f} / {overall['median_quote_p95_ms']:.2f}"
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{arm}`",
                    *cells,
                    f"{overall['wins']}/{overall['n']}",
                    change,
                    p,
                    str(overall["unresolved"]),
                    latency,
                ]
            )
            + " |"
        )
    lines += [
        "",
        f"Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. {inference} Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)",
        "",
    ]
    for field in FIELDS:
        cfg = manifests[field]["spec"]
        lineup = ", ".join(f"`{n}`" for n in cfg["opponent_lineup"])
        lines.append(
            f"- **{field.capitalize()}** used {len(cfg['boards'])} boards against {lineup}."
        )
    lines += [
        "",
        f"The archive contains six original field receipts and {block_count} distinct, checksummed four-game blocks. Archive SHA-256 is `{checksum}`. [Original runner data](receipts.tar.gz)",
        "",
        "To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.",
        "",
        "```sh",
        "PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache",
        "```",
        "",
    ]
    return "\n".join(lines)


def package(stage, records, cache, out):
    if len(Path(stage).parts) != 1 or stage in {".", ".."}:
        raise ValueError("invalid stage name")
    files, manifests, receipts = collect(stage, records, cache)
    summary = analyze(records, cache)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp) / stage
        work.mkdir()
        bundle = work / "receipts.tar.gz"
        archive(bundle, files)
        checksum = hashlib.sha256(bundle.read_bytes()).hexdigest()
        (work / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
        (work / "REPORT.md").write_text(
            report(
                stage,
                manifests,
                receipts,
                summary,
                sum(k.startswith("cache/") for k in files),
                checksum,
            )
        )
        dest = out / stage
        if dest.exists():
            if {p.name for p in dest.iterdir()} != {p.name for p in work.iterdir()} or any(
                p.read_bytes() != (dest / p.name).read_bytes() for p in work.iterdir()
            ):
                raise ValueError(f"existing stage package differs: {dest}")
        else:
            work.rename(dest)
        return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage")
    parser.add_argument(
        "records", type=Path, help="one stage directory containing the three field directories"
    )
    parser.add_argument("cache", type=Path)
    parser.add_argument("--output", type=Path, default=HERE / "artifacts")
    args = parser.parse_args()
    print(package(args.stage, args.records, args.cache, args.output))
