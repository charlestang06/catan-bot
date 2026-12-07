"""Restore and verify the combined seller from the published V13 archive."""

import argparse
from io import BytesIO
import json
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parent
ORIGINAL = runpy.run_path(str(RESEARCH / "original-accept-seller/verify.py"))
check, digest, canonical = (ORIGINAL[name] for name in ("check", "digest", "canonical"))
RELEASE = "d6e21aa0866c52252a004abc595aae800eb748b2567343298105b3ccb8bff163"
V13_SOURCE = "e21858c128b022736a3fbf1de4c56867ee6801014503a8caeb907d3baabaedfd"
POSITIVE_SOURCE = "e02d6e09fc72875e3430c3ad82c9ec6c123577fe10dec0a97e243deb7dccd120"
SOURCE = "fac5d474996d27be16d71e38985ff658296d2e98c0664d459551b69ab1e1eb70"
PARENT = "48b692003c375173a84acf179314caad44c75d750ff02455f1cec54c1a64e9db"
EVALUATOR = "6655df2eedb4ec086e0b8988ffd8b106f1fc391993589103549ae0d7a61530ce"
SELECTOR = "compact256-native-v11-scored-buyer-combined-positive-original-seller"
POSITIVE_TESTS = {
    "tests/test_native_positive_seller.py": "0c8d3afe59abcc903f471fe3b2f83ec307d49f03f86d07df88a47b44bde074d1",
    "tests/test_public_seller_opportunity.py": "3cf5ce597a737c6d92a56f9ec7fafb06d4fa8b5d3aaba7fb7deb06f8e490759c",
}


def checked(path, expected):
    raw = path.read_bytes()
    check(digest(raw) == expected, f"Fingerprint differs for {path.name}")
    return raw


def layer(path, expected, index_name, patch_name):
    with ZipFile(BytesIO(checked(path, expected))) as archive:
        index, patch = json.loads(archive.read(index_name)), archive.read(patch_name)
    check(digest(patch) == index["patch_sha256"], f"Patch fingerprint differs for {path.parent.name}")
    return index, patch


def layers():
    prior = ORIGINAL["source_index"]()
    signed_prior, original = layer(RESEARCH / "original-accept-seller/source.zip", ORIGINAL["SOURCE"],
                                   "source.json", "source.patch")
    positive, positive_patch = layer(RESEARCH / "positive-seller/source.zip", POSITIVE_SOURCE,
                                     "package.json", "native-positive-seller.patch")
    combined, combined_patch = layer(HERE / "source.zip", SOURCE, "source.json", "source.patch")
    stock = RESEARCH / "scored-buyer/source.zip"
    with ZipFile(BytesIO(checked(stock, V13_SOURCE))) as archive:
        released = json.loads(archive.read("inventory.json"))
    check(signed_prior == prior and positive["based_on"] == released["evaluator"]
          and canonical(positive["files"]) == positive["evaluator"] == prior["parent"]
          and prior["evaluator"] == combined["parent"] == PARENT
          and combined["parent_archive_sha256"] == ORIGINAL["SOURCE"]
          and canonical(combined["files"]) == combined["evaluator"] == EVALUATOR
          and len(prior["files"]) == len(combined["files"]) == 258
          and combined["policy"] == SELECTOR
          and set(positive["new_tests"]) == POSITIVE_TESTS.keys(),
          "Published source layers or test inventories differ")
    tests = released["tests"] | POSITIVE_TESTS | {
        "tests/test_original_accept_seller.py": prior["test_sha256"],
        "tests/test_combined_positive_original_seller.py": combined["test_sha256"],
    }
    return tests, [(positive, positive_patch), (prior, original), (combined, combined_patch)]


def verify_inventory(root, index):
    package = root / "src/colonist_rl"
    actual = {
        path.relative_to(package).as_posix(): digest(path.read_bytes())
        for path in package.rglob("*")
        if path.suffix in {".py", ".json", ".npz", ".pt"} or path.name == "v8_reference_sources.zip"
    }
    actual["pyproject.toml"] = digest((root / "pyproject.toml").read_bytes())
    check(actual == index["files"] and canonical(actual) == index["evaluator"],
          "Restored evaluator inventory differs")


def verify_tree(root, index, tests):
    verify_inventory(root, index)
    for name, pin in tests.items():
        checked(root / name, pin)
    return {"path": str(root), "evaluator": index["evaluator"], "files": len(index["files"]),
            "test_files": len(tests), "selector": SELECTOR}


def restore(archive_path, materials, destination, tests, patches):
    check(not destination.exists() and not destination.is_symlink(), "Choose a new destination")
    authenticated_release = checked(archive_path, RELEASE)
    with TemporaryDirectory(dir=destination.parent, prefix=".combined-seller-") as tmp:
        workspace = Path(tmp)
        with ZipFile(BytesIO(authenticated_release)) as archive:
            archive.extractall(workspace)
        released = workspace / "v13.0.0-scored-buyer"
        tree = workspace / "evaluator"
        assembler = [sys.executable, "-B", str(released / "v13.py"), "restore", str(tree),
                     "--materials", str(materials)]
        subprocess.run(assembler, check=True, stdout=subprocess.DEVNULL)
        for index, patch in patches:
            subprocess.run(["git", "apply", "--check", "-"], cwd=tree, input=patch, check=True)
            subprocess.run(["git", "apply", "-"], cwd=tree, input=patch, check=True)
            verify_inventory(tree, index)
        result = verify_tree(tree, patches[-1][0], tests)
        check(not destination.exists() and not destination.is_symlink(), "Destination is already in use")
        tree.rename(destination)
    return result | {"path": str(destination)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="operation", required=True)
    actions.add_parser("source", help="Verify the three adjacent public seller source layers")
    verify = actions.add_parser("verify", help="Check the restored 258 source and seven test files")
    verify.add_argument("directory", type=Path)
    create = actions.add_parser("restore", help="Assemble a fresh evaluator from the official V13 archive")
    create.add_argument("archive", type=Path, help="Official v13.0.0-scored-buyer.zip")
    create.add_argument("directory", type=Path)
    create.add_argument("--materials", required=True, type=Path, help="Authorized local V13 source inputs")
    args = parser.parse_args()
    try:
        tests, patches = layers()
        index = patches[-1][0]
        if args.operation == "source":
            result = {"archive": SOURCE, "evaluator": EVALUATOR, "files": len(index["files"]),
                      "test_files": len(tests), "selector": SELECTOR}
        elif args.operation == "verify":
            result = verify_tree(args.directory.resolve(), index, tests)
        else:
            result = restore(args.archive.resolve(), args.materials.resolve(), args.directory.absolute(),
                             tests, patches)
        print(json.dumps(result, indent=2, sort_keys=True))
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Source verification failed. {error}\n")


if __name__ == "__main__":
    main()
