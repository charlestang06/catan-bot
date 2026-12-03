"""Check every archived quote against both sources and optimized Python."""

import gzip
import hashlib
import importlib.util
import json
import sys
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner.waiting_cost import price_waiting_cost

HERE = Path(__file__).resolve().parent
ORIGINAL = "b5e555879f33a72f19fdd6a70ca4238a05ae2fe1b2032c88615292654a5a17ac"


def main():
    source = gzip.decompress((HERE.parent / "arena/original-screen-scorer.py.gz").read_bytes())
    if hashlib.sha256(source).hexdigest() != ORIGINAL:
        raise ValueError("Unexpected pre-portability scorer")
    scorers = [price_waiting_cost]
    if __debug__:
        # Compare the reference in the mode used to collect the original quotes.
        with TemporaryDirectory() as directory:
            path = Path(directory) / "reference.py"
            path.write_bytes(source)
            name = "colonist_rl.planner._waiting_price_reference"
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            scorers.append(module.price_waiting_cost)
    checked = []
    with gzip.open(HERE / "games.jsonl.gz", "rt") as stream:
        for row in map(json.loads, stream):
            if not row["futures"]:
                continue
            view, target = view_from_dict(row["observation"]), row["target"]
            for scorer in scorers:
                quote = scorer(view, target)
                actual = json.loads(json.dumps(asdict(quote))) if quote is not None else None
                if actual != row["price"]:
                    raise ValueError(f"Quote differs on board {row['board']}")
            checked.append(row["board"])
    if not checked:
        raise ValueError("No eligible prices found")
    print(f"{len(scorers)} source(s) reproduced {len(checked)} quotes (optimized={not __debug__}).")


if __name__ == "__main__":
    main()
