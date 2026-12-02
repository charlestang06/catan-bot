"""Verify the separate Knight-default panel or assemble its archive from a frozen replay."""

import argparse
import gzip
import json
import runpy
from itertools import islice, product
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRIMARY = HERE.parent
PANEL = runpy.run_path(str(PRIMARY / "analyze.py"))
digest = PANEL["digest"]


def analyze(raw=None):
    protocol = json.loads((HERE / "protocol.json").read_text())
    boards, seats, cells = (protocol[k] for k in ("panel", "seats", "lineups"))
    keys = list(product(boards, seats, cells))
    journal = HERE / "games.jsonl.gz"
    manifest = HERE / "identity.json"
    source = raw / "identity.json" if raw is not None else manifest
    identity = json.loads(source.read_text())
    hashes = identity["source_sha256"]
    assert identity["base"] == protocol["base"] and identity["role"] == "panel"
    assert hashes["docs/experiments/protected-price-confirmation/protocol.json"] == digest(
        HERE / "protocol.json"
    )
    assert digest(PRIMARY / "source-overlay.patch") == protocol["overlay_sha256"]
    assert hashes["tools/protected_price_study.py"] == protocol["runner_sha256"]
    primary_hashes = json.loads((PRIMARY / "smoke/identity.json").read_text())["source_sha256"]
    assert primary_hashes.keys() == hashes.keys()
    assert {k for k in hashes if hashes[k] != primary_hashes[k]} == {
        "src/colonist_rl/planner/policy.py",
        "docs/experiments/protected-price-confirmation/protocol.json",
    }
    if raw is not None:
        names = [f"{b}-{s}-{c}.jsonl.gz" for b, s, c in keys]
        assert set(names) == {p.name for p in raw.glob("*.jsonl.gz")}
        pending = journal.with_suffix(".pending")
        with (
            pending.open("wb") as file,
            gzip.GzipFile(filename="", mode="wb", fileobj=file, mtime=0) as stream,
        ):
            for name in names:
                stream.write(gzip.decompress((raw / name).read_bytes()))
        pending.replace(journal)
    blocks, vetoes = [], []
    with gzip.open(journal, "rt") as stream:
        for key in keys:
            block, veto = PANEL["inspect_block"]([json.loads(l) for l in islice(stream, 3)], key)
            blocks.append(block)
            if veto:
                vetoes.append(veto)
        assert not stream.read(1)
    groups = {
        **{cell: [cell] for cell in cells},
        "guarded": [c for c in cells if c.endswith("-guarded")],
        "pooled": cells,
    }
    results = {
        label: PANEL["aggregate"](
            [b for b in blocks if b["lineup"] in members], boards, len(members) * len(seats)
        )
        for label, members in groups.items()
    }
    results["changed_proposal_roots"] = vetoes
    bindings = {
        "games_gzip_sha256": digest(journal),
        "witness_sha256": digest(HERE / "witness-result.json"),
        "analysis_sha256": digest(Path(__file__).resolve()),
        "primary_analysis_sha256": digest(PRIMARY / "analyze.py"),
        "source_overlay_sha256": digest(PRIMARY / "source-overlay.patch"),
        "matched_triples": len(keys),
    }
    result_file = HERE / "summary.json"
    if raw is None:
        assert all(identity[k] == v for k, v in bindings.items())
        assert json.loads(result_file.read_text()) == results
    else:
        manifest.write_text(json.dumps({**identity, **bindings}, indent=2) + "\n")
        result_file.write_text(json.dumps(results, indent=2) + "\n")
    print(f"Verified {len(keys)} matched triples and {len(vetoes)} diverging priced trajectories.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-run", type=Path, help="per-triple output from the frozen runner")
    analyze(parser.parse_args().archive_run)
