"""Verify the public seller observations, accepted prices and registered simulator manifests."""
import argparse
import hashlib
import json
import math
import platform
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
EVIDENCE = "53683ec555563edbad360d7155f955a63c940d8b7a1ee6aeff392a7b7a8c2110"
SOURCE = "47d188fe712fa382b854dbe100b8906da9473fe4fa9d3dec9868de8b63970ba3"
EVALUATOR = "48b692003c375173a84acf179314caad44c75d750ff02455f1cec54c1a64e9db"
PARENT = "fa2739bed5e48bd292f1dd210d713f33eeefa148394ba933a3884a30d369d9af"
REFERENCE_RUNTIME = "b1114eb39dc469b4b994b0f8acf3139f11a780238a14dbd4412f216409061a6c"
MANIFESTS = {
    "technical": "a55dc420a94f1781eca3458d38ec1af8fa09f0d4d2617733c4428c96d2a1838f",
    "screen-one": "69bc9882f43250b1dda32b5323dab1a6e442c9541898da9021cd6334635b4c95",
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def source_index():
    package = HERE / "source.zip"
    check(digest(package.read_bytes()) == SOURCE, "seller source archive differs")
    with ZipFile(package) as archive:
        index = json.loads(archive.read("source.json"))
        check(digest(archive.read("source.patch")) == index["patch_sha256"], "source patch differs")
    check(index["parent"] == PARENT and len(index["files"]) == 258
          and canonical(index["files"]) == index["evaluator"] == EVALUATOR, "source inventory differs")
    return index


def read_evidence():
    package = HERE / "evidence.zip"
    check(digest(package.read_bytes()) == EVIDENCE, "evidence archive differs")
    with ZipFile(package) as archive:
        names = set(archive.namelist())
        sums = dict(line.split("  ", 1)[::-1] for line in archive.read("SHA256SUMS").decode().splitlines())
        check(set(sums) == names - {"SHA256SUMS"}, "incomplete member index")
        for name, expected in sums.items():
            check(digest(archive.read(name)) == expected, f"incorrect member digest for {name}")
        return {name[:-5]: json.loads(archive.read(name)) for name in names if name.endswith(".json")}


def payments(data):
    arms = data["combined"]["resolved"]["all"]["arms"]
    output = {}
    for name, summary in arms.items():
        totals = summary["totals"]
        stages = [data[stage]["resolved"]["all"]["arms"][name]["totals"] for stage in ("screen-one", "screen-two")]
        check(all(totals[key] == sum(stage[key] for stage in stages) for key in totals), "stages do not add up")
        check(totals["declines"] + totals["willing"] + totals["counters"] == totals["invites"]
              and totals["original_sales"] <= totals["willing"] <= totals["affordable"] <= totals["invites"]
              and totals["revised_sales"] <= totals["counters"], "impossible invitation census")
        output[name] = totals["original_sales"] + totals["revised_sales"]
    effect = data["combined"]["resolved"]["all"]["paired"]["v11_minus_v12"]
    total = effect["sales_per_seat_difference"]["value"]
    check(math.isclose(total, sum(v["value"] for k, v in effect.items() if k != "sales_per_seat_difference"))
          and math.isclose(total, (output["v11"] - output["v12"]) / arms["v12"]["totals"]["games"]),
          "attributions do not add up to the observed difference")
    return output


def branch_payment(branch):
    paid = branch["payment"]
    if paid is None:
        return None
    return [paid["quote"], paid["payee"], paid["buyer_gives"], paid["buyer_receives"]]


def historical(actor, purchases, v9):
    cohorts = {tuple(row["key"]): row for row in actor["cases"]}
    check(actor["source"] == EVALUATOR and len(cohorts) == len(purchases["cases"]) == 15,
          "dispatch and purchase cohorts differ")
    gains = losses = 0
    for row in purchases["cases"]:
        key = (row["board"], row["focal"], row["turn"], row["quote"])
        result = cohorts.pop(key)
        check(result["chosen"] == ["ACCEPT_TRADE"] and result["dispatched"] == ["respond", {"accept": True}]
              and result["native"][0] in ("COUNTER_TRADE", "REJECT_TRADE"), "invalid seller substitution")
        for arm, selected in (("native", "factual"), ("v11", "alternate")):
            fork = row[arm]
            check(branch_payment(fork) == result[selected]["cash"] and fork["close"] == result[selected]["close"],
                  "referee cash differs from actor readout")
            check(fork["buyer"]["status"] == "complete", "incomplete legal-action traversal")
        if result["alternate"]["role"] == "focal_original":
            check(result["alternate"]["cash"][:2] == [row["quote"], row["focal"]], "wrong payee or price")
        gains += result["alternate"]["role"].startswith("focal_") and not result["factual"]["role"].startswith("focal_")
        losses += result["factual"]["role"].startswith("focal_") and not result["alternate"]["role"].startswith("focal_")
    check(not cohorts and gains == actor["counts"]["newly_paid"] and losses == actor["counts"]["lost_sales"],
          "seller payment change differs")
    market = v9["scopes"]["all"]
    kinds = market["cash_and_reply_counts"]
    v9_gains = kinds["unpaid->focal_original"] + kinds["rival_original->focal_original"]
    check(v9_gains == market["verified_extra_focal_payments"]["invitations"], "V9 payment census differs")
    return {"v11_extra_sales": gains, "v11_lost_sales": losses, "v9_extra_sales": v9_gains}


def common_menus(data):
    counts = Counter()
    for row in data["cases"]:
        offsets = {entry["offset"] for entry in row["payable_revisions"]}
        check(1 in offsets and bool(offsets & {2, 3}), "seller types do not share a payable counter menu")
        paid = row["actual_payment"]
        if paid is None:
            counts["withdraw"] += 1
        else:
            check(paid in row["payable_revisions"] + row["payable_originals"], "payment was unavailable")
            seller = "v12" if paid["offset"] == 1 else "v11"
            counts[f"{seller}_{paid['kind']}"] += 1
    check(sum(counts.values()) == data["summaries"]["pooled"]["all"]["invitations"], "incomplete menu census")
    return dict(counts)


def stage_manifests():
    specs = {}
    for stage, expected in MANIFESTS.items():
        spec = json.loads((HERE / f"{stage}.json").read_bytes())
        check(canonical(spec) == expected and list(spec["arms"]) == ["v12", "v11", "buyer", "positive", "candidate"],
              f"registered stage or arm order differs for {stage}")
        specs[stage] = spec
    return specs


def verify_tree(root, index, specs):
    source = root / "src/colonist_rl"
    files = {f.relative_to(source).as_posix(): digest(f.read_bytes()) for f in source.rglob("*")
             if f.suffix in {".py", ".json", ".npz", ".pt"} or f.name == "v8_reference_sources.zip"}
    files["pyproject.toml"] = digest((root / "pyproject.toml").read_bytes())
    check(files == index["files"], "restored tree differs from the 258-file evaluator")
    check(digest((root / "tests/test_original_accept_seller.py").read_bytes()) == index["test_sha256"],
          "restored seller fixtures differ")
    sys.path.insert(0, str(source.parent))
    from colonist_rl import v9_research as runner
    check(Path(runner.__file__).resolve() == source / "v9_research.py", "imported a different runner")
    identities = set()
    for spec in specs.values():
        runner.validate(spec)
        lineup = spec["opponent_lineup"]
        components = runner._compact_components([*lineup, *spec["arms"].values()])
        identity = runner._lineup_identity(lineup, compact=components)
        check(identity["source"] == EVALUATOR and identity["compact256-native"]["visits"] == 256,
              "worker installation differs from the declared search")
        identities.add(runner.digest(identity))
    check(len(identities) == 1, "stages use different workers or models")
    runtime = identities.pop()
    return {"evaluator": EVALUATOR, "files": len(files), "runtime": runtime,
            "matches_reference_host_and_runtime": runtime == REFERENCE_RUNTIME}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tree", type=Path, help="also verify a restored evaluator and its installed assets")
    options = cli.parse_args()
    platform.platform()

    def forbid_worker(event, _details):
        if event in {"subprocess.Popen", "os.posix_spawn", "os.fork", "os.forkpty", "os.exec", "os.system"}:
            raise RuntimeError("verification cannot start a worker")

    sys.addaudithook(forbid_worker)
    data = read_evidence()
    index = source_index()
    specs = stage_manifests()
    checked = {"matched_sales": payments(data["seller-payments"]), "manifests": MANIFESTS,
               "same_menu_payments": common_menus(data["shared-menus"])}
    checked.update(historical(data["v11-dispatch"], data["v11-purchases"], data["v9-closures"]))
    if options.tree:
        checked["installation"] = verify_tree(options.tree.resolve(), index, specs)
    print(json.dumps(checked, sort_keys=True, indent=2))
