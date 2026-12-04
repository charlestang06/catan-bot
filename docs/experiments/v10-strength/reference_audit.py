"""Audit frozen Git trees, actual benchmark seat construction, and stratified paired uncertainty."""

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from math import comb, isclose
from pathlib import Path

HERE = Path(__file__).resolve().parent
TAG = "v9-reference-2026-12-04"
CANDIDATE = "74e17516983067c91104d77507a91b71b777578a"
FIELDS = ("strong", "mixed", "human-style")


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def pinned_reference(repo):
    """Read the benchmark semantics from its annotated Git object."""
    obj = git(repo, "cat-file", "-p", TAG).decode()
    require(git(repo, "cat-file", "-t", TAG).strip() == b"tag", "reference must be annotated")
    tag = json.loads(obj[obj.index("\n{") + 1 :])
    require(
        git(repo, "rev-parse", TAG + "^{}").decode().strip() == tag["commit"]
        and git(repo, "rev-parse", TAG + "^{tree}").decode().strip() == tag["tree"],
        "reference object mismatch",
    )
    return tag


def package_source(repo, revision):
    """Reproduce the shared runner's package digest using immutable Git blobs."""
    archive = git(repo, "archive", revision, "src/colonist_rl", "pyproject.toml")
    hashes = {}
    with tarfile.open(fileobj=io.BytesIO(archive)) as members:
        for member in members:
            if not member.isfile():
                continue
            path = Path(member.name)
            if member.name == "pyproject.toml":
                name = member.name
            elif path.suffix in {".py", ".json", ".pt", ".npz"}:
                name = str(path.relative_to("src/colonist_rl"))
            else:
                continue
            hashes[name] = hashlib.sha256(members.extractfile(member).read()).hexdigest()
    return hashlib.sha256(
        json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def probe(payload):
    """Run in a subprocess importing only the selected Git tree's package."""
    import colonist_rl
    from colonist_rl.dynamic_play import dynamic_v9_identity, dynamic_v9_player
    from colonist_rl.simulator import corrected_game
    from colonist_rl.v9_matches import V9MatchDriver
    from colonist_rl.v9_research import identity

    require(
        Path(colonist_rl.__file__)
        .resolve()
        .is_relative_to(Path(os.environ["PYTHONPATH"]).resolve()),
        "wrong package import",
    )

    def descriptor(policy):
        result = {"class": type(policy).__module__ + "." + type(policy).__qualname__}
        for attr in ("identity", "trade_identity"):
            value = getattr(policy, attr, None)
            if isinstance(value, str):
                result[attr] = value
        if hasattr(policy, "stock"):
            result["stock"] = descriptor(policy.stock)
        return result

    routes = {}
    for field, lineup in payload["opponent_lineups"].items():
        rotations = []
        for seat in payload["focal_seats"]:
            game = corrected_game()
            game.reset(27)
            driver = V9MatchDriver(game, seat, 27, opponent_lineup=lineup, allow_native=True)
            rotations.append([descriptor(driver.policies[(seat + i) % 4]) for i in (1, 2, 3)])
        require(
            all(row == rotations[0] for row in rotations), "seat-relative opponent routing differs"
        )
        routes[field] = rotations[0]
    return {
        "runtime": identity(),
        "focal": descriptor(dynamic_v9_player(payload["selector"])),
        "focal_identity": dynamic_v9_identity(payload["selector"]),
        "opponents": routes,
    }


def snapshot(repo, rev, tag):
    tree = git(repo, "archive", rev, "src/colonist_rl", "pyproject.toml", "uv.lock")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        with tarfile.open(fileobj=io.BytesIO(tree)) as archive:
            archive.extractall(root, filter="data")
        hashes = {
            p: hashlib.sha256((root / p).read_bytes()).hexdigest()
            for p in [*tag["package_asset_sha256"], "uv.lock"]
        }
        require(
            hashes == {**tag["package_asset_sha256"], "uv.lock": tag["uv_lock_sha256"]},
            f"{rev}: pinned asset/lock SHA mismatch",
        )
        env = dict(
            os.environ,
            PYTHONPATH=str(root / "src"),
            PYTHONHASHSEED=tag["runtime"]["hash_seed"],
            OMP_NUM_THREADS="1",
            OPENBLAS_NUM_THREADS="1",
        )
        output = subprocess.check_output(
            [sys.executable, str(Path(__file__).resolve()), "--probe"],
            env=env,
            cwd=root,
            input=json.dumps(tag).encode(),
        )
        return json.loads(output), hashes


def convolution(a, b):
    out = Counter()
    for x, n in a.items():
        for y, m in b.items():
            out[x + y] += n * m
    return out


def exact(segments):
    """Convolve equally likely board resamples and the signs of equal-magnitude board gains."""
    board_count = sum(map(len, segments))
    factor = 25 / board_count
    require(all(len(s) == len(segments[0]) for s in segments), "unbalanced benchmark")
    boot = Counter({0: 1})
    for group in segments:
        dist = Counter(group)
        for _ in group:
            boot = convolution(boot, dist)
    cumulative = 0
    bounds = []
    for k, count in sorted(boot.items()):
        cumulative += count
        while len(bounds) < 2 and 40 * cumulative >= (1, 39)[len(bounds)] * boot.total():
            bounds.append(k * factor)
    nets = [v for g in segments for v in g]
    signs = Counter({0: 1})
    for mag, n in Counter(abs(x) for x in nets if x).items():
        signs = convolution(signs, {(2 * j - n) * mag: comb(n, j) for j in range(n + 1)})
    p = sum(count for k, count in signs.items() if abs(k) >= abs(sum(nets))) / signs.total()
    return sum(nets) * factor, bounds, p


def receipt(tar, path):
    packet = json.load(tar.extractfile(path))
    data = packet["payload"]
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    require(hashlib.sha256(raw).hexdigest() == packet["sha256"], path + " checksum")
    return data


def audit_stage(stage, tag):
    summary = json.loads((stage / "summary.json").read_bytes())
    segments = {a: [] for a in summary}
    boards = set()
    with tarfile.open(stage / "receipts.tar.gz") as tar:
        for field in FIELDS:
            spec = receipt(tar, f"records/{field}/manifest.json")["spec"]
            require(
                spec["opponent_lineup"] == tag["opponent_lineups"][field]
                and spec["max_game_steps"] == tag["max_game_steps"]
                and spec["arms"][spec["reference"]] == tag["selector"],
                "benchmark design mismatch",
            )
            require(not (boards & set(spec["boards"])), "layout reused between fields")
            boards.update(spec["boards"])
            paths = receipt(tar, f"records/{field}/results.json")["artifacts"]
            wins = {}
            for arm in spec["arms"]:
                values = []
                for board in spec["boards"]:
                    block = receipt(tar, "cache/" + paths[f"{arm}/{board}"] + ".json")
                    rows = block["rows"]
                    require(
                        sorted(r["seat"] for r in rows) == tag["focal_seats"], "incomplete board"
                    )
                    require(
                        all(
                            r["terminated"] and not r["truncated"] and type(r["won"]) is bool
                            for r in rows
                        ),
                        "unresolved outcome",
                    )
                    values.append(sum(r["won"] for r in rows))
                wins[arm] = values
            for arm, group in segments.items():
                group.append(
                    [x - y for x, y in zip(wins[arm], wins[spec["reference"]], strict=True)]
                )
    gap = 0
    for arm, group in segments.items():
        diff, bounds, p = exact(group)
        observed = summary[arm]["paired"]
        require(
            isclose(diff, observed["difference_pp"], abs_tol=1e-10)
            and isclose(p, observed["board_sign_flip_p"], abs_tol=1e-12),
            "independent paired difference or p disagrees",
        )
        gap = max(
            gap,
            *(abs(x - y) for x, y in zip(bounds, observed["board_bootstrap_95_pp"], strict=True)),
        )
    return {
        "boards": len(boards),
        "arms": len(summary),
        "largest_absolute_bootstrap_endpoint_gap_pp": round(gap, 6),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=HERE.parents[2])
    parser.add_argument("--candidate", default=CANDIDATE)
    parser.add_argument("--artifacts", type=Path, default=HERE / "artifacts")
    args = parser.parse_args()
    tag = pinned_reference(args.repo)
    ref, _ = snapshot(args.repo, tag["commit"], tag)
    candidate, hashes = snapshot(args.repo, args.candidate, tag)
    require(
        ref["runtime"] == tag["runtime"],
        "reference runtime differs from tag (use the pinned environment)",
    )
    require(
        ref["focal_identity"] == tag["policy_identity"]
        and all(ref[k] == candidate[k] for k in ("focal_identity", "focal", "opponents")),
        "normal benchmark routing differs",
    )
    require(
        {k: v for k, v in ref["runtime"].items() if k != "source"}
        == {k: v for k, v in candidate["runtime"].items() if k != "source"},
        "execution environment differs",
    )
    stages = {
        d.name: audit_stage(d, tag)
        for d in sorted(args.artifacts.iterdir())
        if (d / "summary.json").is_file()
    }
    print(
        json.dumps(
            {
                "tag": TAG,
                "reference_commit": tag["commit"],
                "candidate_commit": git(args.repo, "rev-parse", args.candidate).decode().strip(),
                "verified_sha256": hashes,
                "reference_source": ref["runtime"]["source"],
                "candidate_source": candidate["runtime"]["source"],
                "focal_identity": candidate["focal_identity"],
                "opponents": candidate["opponents"],
                "uncertainty_audit": stages,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--probe"]:
        print(json.dumps(probe(json.load(sys.stdin))))
    else:
        main()
