"""Restore, verify and run the V13 scored buyer or replay its development receipts."""

import argparse
from collections import Counter
from hashlib import sha256
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
BUNDLED_BASE = HERE / "v12-base"
REPO = HERE if BUNDLED_BASE.is_dir() else HERE.parents[1]
REPEAT = REPO / "docs/experiments/v13-pricing/w10-referee-screen-two.zip"
SOURCE_PIN = "e21858c128b022736a3fbf1de4c56867ee6801014503a8caeb907d3baabaedfd"
REPEAT_PIN = "ea4b60503047a5a29f3ca90a9d5e4976a194a849e6d62ad33472730e66b3c638"
FIRST_PIN = "8013018252a35c533ec1be0a9e21656af6145185c4df90900115a8ea6fd6be73"
RECEIPTS_PIN = "7f6797d3ff9cb4ca48d0191392187fbbf02ba7d1a5d1b9e3ffe30f1d8a40ac64"
MANIFEST_PIN = "d46bbc0ff08a56640c4a7395039a94a5ac6458013e01d65204c55362c2d791cb"
SCORED = "native_singleton_buyer"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked(raw, pin, name):
    require(sha256(raw).hexdigest() == pin, f"Fingerprint differs for {name}")
    return raw


def digest(obj):
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return sha256(raw).hexdigest()


def inventory():
    source = HERE / "source.zip"
    checked(source.read_bytes(), SOURCE_PIN, source.name)
    with ZipFile(source) as archive:
        index = json.loads(archive.read("inventory.json"))
    fingerprints = {name.removeprefix("src/colonist_rl/"): pin for name, pin in index["files"].items()}
    require(digest(fingerprints) == index["evaluator"], "Evaluator source identity differs")
    return index


def materialize(root, index, materials=None):
    """Write into a private staging directory. Replay needs only public inputs."""
    with ZipFile(HERE / "source.zip") as archive:
        for name, pin in (index["files"] | index["tests"]).items():
            if name in index["local_materials"]:
                if materials is None:
                    continue
                raw = (materials / name).read_bytes()
            elif name == index["actor"]:
                raw = (HERE / "native_singleton_buyer.py").read_bytes()
            elif name in index["git_files"] and BUNDLED_BASE.is_dir():
                raw = (BUNDLED_BASE / name).read_bytes()
            elif name in index["git_files"]:
                ref = f"{index['base_commit']}:{index['git_files'][name]}"
                result = subprocess.run(
                    ["git", "-C", str(REPO), "cat-file", "blob", ref], capture_output=True
                )
                require(result.returncode == 0, "Fetch the v12.0.0 tag in this clone to restore its files")
                raw = result.stdout
            else:
                raw = archive.read(name)
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(checked(raw, pin, name))


def restore(destination, materials):
    destination = destination.absolute()
    require(not destination.exists() and not destination.is_symlink(), "Choose a new destination")
    index = inventory()
    with TemporaryDirectory(dir=destination.parent, prefix=".scored-buyer-") as tmp:
        staging = Path(tmp) / "evaluator"
        materialize(staging, index, materials)
        require(not destination.exists() and not destination.is_symlink(), "Destination is in use")
        staging.rename(destination)
    return {"evaluator": index["evaluator"], "files": len(index["files"]), "path": str(destination)}


def verify_installation(directory):
    """Check the archived runner, its three runtime identities, and the host fingerprint."""
    index = inventory()
    root = directory.resolve()
    package = root / "src/colonist_rl"
    paths = [root / "pyproject.toml", *(p for p in package.rglob("*") if (
        p.suffix in {".py", ".pt", ".npz", ".json"} or p.name == "v8_reference_sources.zip"
    ))]
    require({p.relative_to(root).as_posix() for p in paths} == index["files"].keys(),
            "Restored file inventory differs")
    for path in paths:
        name = path.relative_to(root).as_posix()
        checked(path.read_bytes(), index["files"][name], name)
    spec = json.loads(checked((HERE / "repeat-manifest.json").read_bytes(), MANIFEST_PIN, "manifest"))
    sys.path.insert(0, str(root / "src"))
    from colonist_rl import v9_research

    require(Path(v9_research.__file__).resolve() == package / "v9_research.py", "Wrong runner import")
    v9_research.validate(spec)
    lineup = spec["opponent_lineup"]
    components = v9_research._compact_components([*lineup, *spec["arms"].values()])
    identity = v9_research._lineup_identity(lineup, compact=components)
    require(identity["source"] == index["evaluator"], "Runner computed a different evaluator identity")
    checked(REPEAT.read_bytes(), REPEAT_PIN, REPEAT.name)
    with ZipFile(REPEAT) as archive:
        historical = json.loads(archive.read("numbers.json"))["provenance"]["runtime"]
    return {"evaluator": identity["source"], "full_runtime": digest(identity),
            "matches_repeat_host_and_runtime": digest(identity) == historical,
            "native_package": identity["compact256-native"]["manifest_sha256"],
            "buyer_value_service": identity["compact_singleton_value"]["manifest_sha256"]}


def public_cash(row):
    """Project a production game to the exact fields read by the registered verifier."""
    keys = ("seat", "focal_counters_taken_as_owner", "focal_cards_paid", "focal_cards_acquired", SCORED)
    game = {key: row[key] for key in keys}
    game["counter_deals"] = [d for d in row["counter_deals"] if d["owner"] == row["seat"]]
    game["leader_exposure"] = {"deals": [
        {key: deal[key] for key in ("turn", "role", "other", "paid", "received")}
        for deal in row["leader_exposure"]["deals"] if deal["role"] == "outgoing"
    ]}
    return game


def price_kind(terms, invitation):
    if terms is None:
        return "pass"
    return "original" if terms["offer_id"] == invitation else "revision"


def compare():
    """Pair completed development games by board and seat and describe actual interventions."""
    totals = {label: Counter() for label in ("changed_native_price", "kept_all_native_prices")}
    used = set()
    for path, pin in ((REPEAT.with_name("w10-referee-screen-one.zip"), FIRST_PIN), (REPEAT, REPEAT_PIN)):
        checked(path.read_bytes(), pin, path.name)
        with ZipFile(path) as archive:
            rows = json.loads(archive.read("numbers.json"))["rows"]
        native = {(g["board"], g["seat"]): g for g in rows if g["arm"] == "v12"}
        candidate = {(g["board"], g["seat"]): g for g in rows if g["arm"] == "candidate"}
        require(native.keys() == candidate.keys() and not used.intersection(native),
                "Development seats are unpaired or reused")
        used.update(native)
        for key, buyer in candidate.items():
            baseline = native[key]
            group = totals["changed_native_price" if buyer["changed_turns"] else "kept_all_native_prices"]
            group.update({
                "pairs": 1, "buyer_wins": int(buyer["won"]), "native_wins": int(baseline["won"]),
                "wins_gained": int(buyer["won"] and not baseline["won"]),
                "wins_reversed": int(baseline["won"] and not buyer["won"]),
                "same_place": int(buyer["place"] == baseline["place"]),
            })
    return totals


def replay(cache=None, show=None):
    index = inventory()
    checked(REPEAT.read_bytes(), REPEAT_PIN, REPEAT.name)
    with ZipFile(REPEAT) as archive:
        official = json.loads(archive.read("numbers.json"))
        blocks = json.loads(archive.read("index.json"))["artifacts"]
    receipts = HERE / "repeat-receipts.json.gz"
    games = json.loads(gzip.decompress(checked(receipts.read_bytes(), RECEIPTS_PIN, receipts.name)))
    signed = {(g["board"], g["seat"]): g for g in official["rows"] if g["arm"] == "candidate"}
    require(official["provenance"]["evaluator"] == index["evaluator"], "Wrong study evaluator")
    seats = [(g["board"], g["game"]["seat"]) for g in games]
    require(len(seats) == len(set(seats)) == 64 and set(seats) == set(signed), "Repeat coverage differs")

    totals, closed, prices, examples = Counter(), Counter(), Counter(), []
    with TemporaryDirectory(prefix="scored-buyer-replay-") as tmp:
        root = Path(tmp)
        materialize(root, index)
        sys.path.insert(0, str(root / "src"))
        from colonist_rl.adapters import native_singleton_buyer as actor

        require(Path(actor.__file__).resolve() == (root / index["actor"]).resolve(), "Wrong actor import")
        for item in games:
            board, game = item["board"], item["game"]
            seat = game["seat"]
            label = f"candidate/{board}"
            require(item["block"] == official["provenance"]["blocks"][label], "Wrong source block")
            if cache is not None:
                envelope = json.loads((cache / f"{blocks[label]}.json").read_bytes())
                block = envelope["payload"]
                require(digest(block) == envelope["sha256"] == item["block"]
                        and digest(block["binding"]) == blocks[label], "Wrong cache contents")
                original, = (row for row in block["rows"] if row["seat"] == seat)
                require(public_cash(original) == game, "Public receipt differs from its original")
            counts = actor.verify_game_receipts(game)
            totals.update(counts)
            transitions = Counter(counts)
            changed_turns = set()
            for review in game[SCORED]["reviews"]:
                chosen, invitation = review["chosen"], review["invitation"]
                if review["status"] == "selected_v11":
                    old, new = price_kind(review["native"], invitation), price_kind(chosen, invitation)
                    transitions[f"changed/{old}_to_{new}"] += 1
                    changed_turns.add(review["turn"])
                    closed["withdrawal" if chosen is None else new] += 1
                    if chosen is not None:
                        give, receive = tuple(chosen["give"]), tuple(chosen["receive"])
                        transitions["changed_cards_paid"] += sum(give)
                        transitions["changed_cards_received"] += sum(receive)
                        prices[new, give, receive] += 1
                if show and (board, seat, review["turn"]) == tuple(show):
                    examples.append({k: review[k] for k in (
                        "invitation", "native", "v11", "chosen", "status", "owner_scores"
                    )})
            published = signed[board, seat]
            require(dict(transitions) == published["choices"] and len(changed_turns) == published["changed_turns"],
                    "Reviewed choices, cash or turns differ from the published repeat")
    histogram = [{"role": role, "give": list(give), "receive": list(receive), "count": count}
                 for (role, give, receive), count in sorted(prices.items())]
    require(histogram == official["changed_paid_terms"], "Final price totals differ from the repeat")
    result = {"boards": len({b for b, _ in signed}), "buyer_assignments": len(signed),
              "reviewed_menus": totals.total(), "decision_counts": dict(totals),
              "changed_closures": dict(closed)}
    if show:
        require(examples, "There is no reviewed menu at that board, seat and turn")
        result["menus"] = examples
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("materials", help="List the eight local source inputs and fingerprints")
    commands.add_parser("compare", help="Compare seat-matched wins with and without a price change")
    full = commands.add_parser("restore", help="Create a complete historical evaluator tree")
    full.add_argument("destination", type=Path)
    full.add_argument("--materials", type=Path, required=True)
    verify = commands.add_parser("verify", help="Verify the installed evaluator and external runtimes")
    verify.add_argument("directory", type=Path)
    run = commands.add_parser("run", help="Play a frozen V13 manifest with the restored production runner")
    run.add_argument("directory", type=Path, help="verified evaluator created by restore")
    run.add_argument("--manifest", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--cache", type=Path, required=True)
    audit = commands.add_parser("replay", help="Replay the sealed development receipts")
    audit.add_argument("--cache", type=Path, help="Also match every projected game to its original block")
    audit.add_argument("--show", type=int, nargs=3, metavar=("BOARD", "SEAT", "TURN"))
    args = parser.parse_args()
    try:
        if args.command == "materials":
            index = inventory()
            result = {key: index["files"][key] for key in index["local_materials"]}
        elif args.command == "compare":
            result = compare()
        elif args.command == "restore":
            result = restore(args.destination, args.materials)
        elif args.command == "verify":
            result = verify_installation(args.directory)
        elif args.command == "run":
            spec = json.loads(args.manifest.read_text())
            verify_installation(args.directory)
            from colonist_rl import v9_research

            v9_research.validate(spec)
            require(inventory()["selector"] in spec["arms"].values(),
                    "The supplied manifest must include the V13 scored buyer as an arm")
            result = v9_research.run(spec, args.output, cache=args.cache, workers=1)
        else:
            result = replay(args.cache, args.show)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
