"""Independently replay all three controls on one predeclared board per field and seat."""

import argparse
import json
from pathlib import Path

import baseline as base


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("collect", "compare"))
    cli.add_argument("--work", type=Path, required=True, help="isolated replay output")
    cli.add_argument("--original", type=Path, help="the original control run")
    args = cli.parse_args()
    schedule = base.schedule()
    slots = schedule[64:72]
    assert len({(s["field"], s["seat"]) for s in slots}) == 8
    if args.mode == "collect":
        base.run_workers(base.controls, slots, 2, args.work)
        return
    if args.original is None:
        cli.error("comparison requires --original")
    rows = []
    for s in slots:
        name = f"{s['board']}-controls.json.gz"
        expected = base.read(args.original, name)
        actual = base.read(args.work, name)
        assert expected == actual
        rows.append({**s, "complete_records_sha256": base.sha(base.encode(actual))})
    base.dump(
        base.HERE / "control-audit.json",
        {
            "revision": base.SOURCE_REVISION,
            "schedule": base.sha((base.HERE / "schedule.json").read_bytes()),
            "audit_script": base.sha(Path(__file__).read_bytes()),
            "control_record_digest_by_slot": rows,
        },
    )
    print(json.dumps({"boards": len(rows), "exact_native_records": 3 * len(rows)}))


if __name__ == "__main__":
    main()
