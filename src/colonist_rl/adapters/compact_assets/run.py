#!/usr/bin/env python3
"""Run or verify the local compact Open Seat player on Apple Silicon."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
GRAPH = "weights/full-gptq4-g128.onnx"
LAYOUT = "weights/full-gptq-single-graph.layout"
READOUT = "weights/original-readout-233562e.fp16"
PROFILE = "weights/compact-transferred.search.json"


def sha(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else block_sha(src)


def block_sha(src):
    h = hashlib.sha256()
    for block in iter(lambda: src.read(1 << 20), b""):
        h.update(block)
    return h.hexdigest()


def verify(root):
    metadata = json.loads((root / "manifest.json").read_bytes())
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    if actual != set(metadata["files"]) | {"manifest.json"}:
        raise ValueError("The local player inventory differs from its installation manifest.")
    for name, expected in metadata["files"].items():
        path = root / name
        if path.is_symlink() or sha(path) != expected:
            raise ValueError(f"Unexpected contents in {name}")
    return metadata


def launch(root, visits, receipt):
    env = os.environ.copy()
    env.update(
        DOTNET_ROOT=str(root / "dotnet"),
        DOTNET_MULTILEVEL_LOOKUP="0",
        COLONIST_PRACTICE_SEARCH_GRAPH=str(root / GRAPH),
        COLONIST_FACTORED_NATIVE=str(root / "worker/price-readout-mapped.dylib"),
        COLONIST_FACTORED_PACK=str(root / LAYOUT),
        COLONIST_FACTORED_READOUT=str(root / READOUT),
        COLONIST_PROPOSER_AUDIT="0",
        COLONIST_PROPOSER_RECEIPT=str(receipt) if receipt else os.devnull,
    )
    cmd = [root / "dotnet/dotnet", root / "worker/OpenSeat.dll", "agent", "--net", root / GRAPH,
           "--provider", "cpu", "--threads", "1", "--serial", "--fair", "--iterations", str(visits),
           "--leaves-per-batch", "16", "--search", root / PROFILE]
    return list(map(str, cmd)), env


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true", help="Verify every file and print the installation size.")
    p.add_argument("--visits", type=int, choices=(64, 128, 256), default=64)
    p.add_argument("--receipt", type=Path, help="Optional path outside the installation for native pricing counters.")
    args = p.parse_args()
    if args.verify:
        metadata = verify(ROOT)
        print(json.dumps({k:metadata[k] for k in ("upstream","model_bytes","payload_bytes","embedded_runtime_bytes","abi")}, indent=2))
        return
    receipt = args.receipt.resolve() if args.receipt else None
    if receipt and (ROOT == receipt or ROOT in receipt.parents):
        p.error("Write the optional receipt outside the installed player directory.")
    if receipt:
        receipt.parent.mkdir(parents=True, exist_ok=True)
    cmd, env = launch(ROOT, args.visits, receipt)
    os.execve(cmd[0], cmd, env)


if __name__ == "__main__":
    main()
