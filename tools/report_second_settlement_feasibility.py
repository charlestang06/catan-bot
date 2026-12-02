"""Read a complete frozen TRAIN feasibility packet and write its board-unit gate."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from tools.second_settlement_counterfactual import write_exclusive_json
from tools.second_settlement_readout import feasibility_readout, load_verified_packet

ROOT = Path(__file__).resolve().parents[1]


def _git(*args: str) -> str:
    return subprocess.run(
        ("git", "-C", str(ROOT), *args), check=True, text=True, capture_output=True
    ).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--result-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / "runs"):
        raise ValueError("opening readout must live under this checkout's ignored runs/")
    if _git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("opening readout source checkout is dirty")
    commit = _git("rev-parse", "HEAD")
    tree = _git("rev-parse", "HEAD^{tree}")
    cases = load_verified_packet(
        args.packet,
        manifest_sha256=args.manifest_sha256,
        result_sha256=args.result_sha256,
    )
    report = feasibility_readout(cases)
    if _git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("opening readout source changed while reading outcomes")
    report.update(
        {
            "packet_manifest_sha256": args.manifest_sha256,
            "runner_result_sha256": args.result_sha256,
            "readout_source_commit": commit,
            "readout_source_tree": tree,
            "readout_module_sha256": hashlib.sha256(
                (ROOT / "tools" / "second_settlement_readout.py").read_bytes()
            ).hexdigest(),
            "case_count": len(cases),
        }
    )
    sha = write_exclusive_json(output, report)
    print(
        json.dumps(
            {
                "gate": report["gate"],
                "headroom": report["headroom"],
                "changed_roots": report["leave_one_board_out"]["changed_roots"],
                "paired_net_wins": report["leave_one_board_out"]["paired_net_wins"],
                "readout_sha256": sha,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
