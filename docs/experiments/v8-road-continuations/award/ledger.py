"""Tighten the bank floor from the public resource ledger on identical continuation forecasts."""

import argparse
import gzip
import json
import runpy
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import policy
import run as primary

from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
base = primary.base
PUBLIC_BANK = runpy.run_path(str(HERE.parents[1] / "v8-routes-to-ten/finish/cards.py"))[
    "public_bank"
]
INITIAL = policy._initial_projection


def bank(view):
    return PUBLIC_BANK(view, INITIAL(view), view.legal_actions)


class LedgerRetention(policy.RetentionPolicy):
    def act(self, view):
        with patch.object(policy, "_initial_projection", bank):
            move = super().act(view)
        if (
            self.menus
            and self.menus[-1]["version"] == view.context.version
            and "continuations" in self.menus[-1]
        ):
            row = self.menus[-1]
            row["base_bank_floor"] = INITIAL(view).bank_lower
            row["ledger_bank_floor"] = bank(view).bank_lower
            row["ledger_bank_ceiling"] = bank(view).bank_upper
        return move


def play(task):
    with patch.object(primary, "RetentionPolicy", LedgerRetention):
        return primary.play(task)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument("--stage", choices=("screen", "confirmation", "archive"), default="screen")
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    pin = {
        "primary": base.sha((HERE / "freeze.json").read_bytes()),
        "files": {f: base.sha((HERE / f).read_bytes()) for f in ("ledger.py", "LEDGER.md")},
        "bank_source": base.sha(
            (HERE.parents[1] / "v8-routes-to-ten/finish/cards.py").read_bytes()
        ),
    }
    lock = HERE / "ledger-freeze.json"
    assert primary.pin() == json.loads((HERE / "freeze.json").read_bytes())["pin"]
    if args.mode == "lock":
        assert not lock.exists()
        schedules = {
            stage: base.PANEL["schedule"](domain, n)
            for stage, domain, n in (("screen", 811357, 32), ("confirmation", 811358, 64))
        }
        others = json.loads((HERE / "freeze.json").read_bytes())["schedule"]
        sets = list(schedules.values()) + list(others.values())
        assert len({row["layout"] for group in sets for row in group}) == sum(map(len, sets))
        base.dump(lock, {"pin": pin, "schedule": schedules})
        return
    frozen = json.loads(lock.read_bytes())
    assert frozen["pin"] == pin
    if args.stage == "confirmation":
        assert base.gate(base.score(base.read_rows(HERE / "ledger-screen-games.jsonl.gz")))
    if args.stage == "archive":
        archives = primary.archives()
        tasks = [
            ({k: r[k] for k in base.SLOT}, r["root"]["version"], None)
            for board in primary.KNOWN
            for r in [archives[board]]
        ]
    else:
        tasks = [(s, None, None) for s in frozen["schedule"][args.stage]]
    path = HERE / f"ledger-{args.stage}-games.jsonl.gz"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for r in pool.map(play, tasks):
                rows.append(r)
                if len(rows) % 8 == 0:
                    print(f"Played {len(rows)}/{len(tasks)}", flush=True)
        base.write_rows(path, rows)
    rows = base.read_rows(path)
    for row, (slot, version, _) in zip(rows, tasks, strict=True):
        assert all(row[k] == v for k, v in slot.items())
        if version is not None:
            assert row["stock"] == archives[row["board"]]["stock"]
    result = {
        "boards": len(rows),
        "manifest_sha256": base.sha(lock.read_bytes()),
        "journal_sha256": base.sha(gzip.decompress(path.read_bytes())),
    }
    if args.stage == "archive":
        result["cases"] = [
            {"board": r["board"], "stock": r["stock"], "roads": r["roads"], "menu": r["menus"][0]}
            for r in rows
        ]
    else:
        result["groups"] = base.score(rows)
        result["screen_gate"] = base.gate(result["groups"])
    output = HERE / f"ledger-{args.stage}-summary.json"
    if args.mode == "run":
        base.dump(output, result)
    else:
        assert base.encode(result) == base.encode(json.loads(output.read_bytes()))
    if args.mode == "replay" and rows:
        i = next((i for i, r in enumerate(rows) if r["root"]), 0)
        assert base.encode(play(tasks[i])) == base.encode(rows[i])
    print(result.get("groups", {}).get("all", {"archive": len(rows)}), flush=True)


if __name__ == "__main__":
    main()
