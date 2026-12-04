"""Observe award ownership after the actual second and fourth subsequent focal turns."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import policy
from ledger import bank
from run import HERE, RetentionPolicy, base

from tools.fast_paired_study import _configure_worker, _single_thread_environment


def receipt(menu, edge, row, raw, changes, ledger_fraction):
    option = next(r for r in menu["continuations"] if r["edge"] == edge)
    after = [e for e in changes if e["version"] >= menu["version"]]
    assert (
        after[0]["version"] == menu["version"]
        and after[0]["target"] == edge
        and after[0]["holder"] == row["seat"]
    )
    result = []
    for idx, h in enumerate((2, 4)):
        through = menu["turn"] + 4 * h
        # Without the rest of that focal turn, the ownership label is censored.
        observed = None
        if raw["turn"] > through:
            observed = [e for e in after if e["turn"] <= through][-1]["holder"] == row["seat"]
        result.append(
            {
                "own_turns": h,
                "forecast_award_fraction": option["award_fraction"][idx],
                "ledger_award_fraction": ledger_fraction[idx],
                "owns_at_end_of_turn": observed,
            }
        )
    return {
        "board": row["board"],
        "seat": row["seat"],
        "version": menu["version"],
        "turn": menu["turn"],
        "edge": edge,
        "horizons": result,
        "award_at_end": after[-1]["holder"] == row["seat"],
    }


def replay(row):
    slot = {k: row[k] for k in base.SLOT}
    menu = next(m for m in row["menus"] if "continuations" in m)
    versions = {menu["version"]}
    root = row["root"]
    if root:
        versions.add(root["version"])

    class Observer(RetentionPolicy):
        def __init__(self, *, shadow=False):
            super().__init__(shadow=shadow)
            self.forecasts = {}

        def act(self, view):
            move = super().act(view)
            if view.context.version in versions:
                with patch.object(policy, "_initial_projection", bank):
                    masks = policy.funding(view)
                self.forecasts[view.context.version] = policy.evaluate(view, move.target, masks)[
                    "award_fraction"
                ]
            return move

    player = Observer(shadow=True)
    raw, _, events = base.game(slot, player)
    assert base.result(raw) == row["stock"]
    first = receipt(menu, menu["stock"], row, raw, events, player.forecasts[menu["version"]])
    pair = None
    if root:
        v = root["version"]
        pair = {"stock": receipt(root, root["stock"], row, raw, events, player.forecasts[v])}
        player = Observer()
        new, _, events = base.game(slot, player)
        assert base.result(new) == row["roads"]
        pair["candidate"] = receipt(root, root["selected"], row, new, events, player.forecasts[v])
    return {"first_stock_menu": first, "changed_root": pair}


def score(rows):
    groups = {"first_stock_menu": [r["first_stock_menu"] for r in rows]}
    for arm in ("stock", "candidate"):
        groups["changed_" + arm] = [r["changed_root"][arm] for r in rows if r["changed_root"]]
    output = {}
    for key, group in groups.items():
        output[key] = {}
        for i, h in enumerate((2, 4)):
            events = [
                r["horizons"][i]
                for r in group
                if r["horizons"][i]["owns_at_end_of_turn"] is not None
            ]
            total = len(events)
            output[key][str(h)] = {
                "boards": len(group),
                "observed": total,
                "held": sum(e["owns_at_end_of_turn"] for e in events),
                "mean_projected": sum(e["forecast_award_fraction"] for e in events) / total
                if total
                else None,
                "forecast_mse": sum(
                    (e["forecast_award_fraction"] - e["owns_at_end_of_turn"]) ** 2 for e in events
                )
                / total
                if total
                else None,
                "ledger_mean_projected": sum(e["ledger_award_fraction"] for e in events) / total
                if total
                else None,
                "ledger_mse": sum(
                    (e["ledger_award_fraction"] - e["owns_at_end_of_turn"]) ** 2 for e in events
                )
                / total
                if total
                else None,
                "always_hold_mse": sum(not e["owns_at_end_of_turn"] for e in events) / total
                if total
                else None,
            }
    return output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    panel = base.read_rows(HERE / "screen-games.jsonl.gz")
    selected = [r for r in panel if any("continuations" in m for m in r["menus"])]
    file = HERE / "ownership.json"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = list(pool.map(replay, selected))
        base.dump(
            file,
            {
                "source": base.sha((HERE / "screen-games.jsonl.gz").read_bytes()),
                "rows": rows,
                "summary": score(rows),
            },
        )
    data = json.loads(file.read_bytes())
    assert data["source"] == base.sha((HERE / "screen-games.jsonl.gz").read_bytes())
    assert [r["first_stock_menu"]["board"] for r in data["rows"]] == [r["board"] for r in selected]
    assert data["summary"] == score(data["rows"])
    if args.mode == "replay" and selected:
        i = next((i for i, r in enumerate(selected) if r["root"]), 0)
        assert replay(selected[i]) == data["rows"][i]
    print(data["summary"], flush=True)


if __name__ == "__main__":
    main()
