"""Veto one observed deal on the turn a rival took the site, with the original deal and dice."""

import argparse
import gzip
import json
import runpy
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
H = runpy.run_path(str(HERE.parents[1] / "v8-road-continuations/horizon/study.py"))
ARENA = H["ARENA"]


def jobs():
    capture = {
        r["board"]: r
        for r in map(
            json.loads,
            gzip.decompress((HERE.parent / "forecast/holdout.jsonl.gz").read_bytes()).splitlines(),
        )
    }
    original = json.loads((HERE / "receipts.json").read_bytes())
    return [(capture[e["board"]], e) for e in original if e["funding"]["completed_domestic"]]


def game(row, receipt, intervene):
    seat, board, chance = [row[k] for k in ("seat", "board", "chance")]
    d = ARENA["new_match"](board, seat, "heuristics")
    assert ARENA["layout"](d.view.board) == row["layout"]
    roles = ["v8"] * 3 if row["field"] == "peers" else ["v8", "ore_wheat_sheep", "port"]
    shift = (seat + board) % 3
    for i, role in enumerate(roles[shift:] + roles[:shift], 1):
        d.policies[(seat + i) % 4] = (
            PlannerPolicy() if role == "v8" else ARENA["Specialist"](role, chance)
        )
    focal = PlannerPolicy()
    tape = ARENA["ChanceTape"](chance, d, reuse_observations=True)
    assert (
        ARENA["sha"](ARENA["encode"](d.env.game.state.development_listdeck))
        == row["native"]["deck"]
    )
    events = []
    sites = []
    trade = receipt["trades"][0]
    decision = None
    for _ in range(5000):
        view = H["menu"](d, focal, events)
        action = focal.act(view) if view.player_id == seat else d.opponent_action()
        if (
            view.context.offer
            and view.context.turn_number == receipt["turn"]
            and view.context.offer.offer_id == trade["offer_id"]
            and action.kind == "ACCEPT_TRADE"
        ):
            assert decision is None and view.player_id == trade["recipient"]
            decision = {
                "turn": view.context.turn_number,
                "version": view.context.version,
                "recipient": view.player_id,
            }
            if intervene:
                action = next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
        if action.kind == "BUILD_SETTLEMENT":
            sites.append(
                [view.context.turn_number, view.player_id, action.target, view.context.version]
            )
        end = H["step"](d, tape, view, action, events)
        assert not end.truncated
        if end.terminated:
            assert decision
            out = {
                "winner": end.winner,
                "points": list(d.env._actual_vp()),
                "turn": view.context.turn_number,
                "trace": ARENA["sha"](ARENA["encode"](events)),
            }
            assert out["points"][out["winner"]] >= 10
            return out, events, sites, decision
    raise RuntimeError("Game did not finish")


def one(job):
    row, receipt = job
    left = game(row, receipt, False)
    right = game(row, receipt, True)
    assert left[0]["trace"] == row["native"]["trace"] and left[3] == right[3]
    a, b = next((a, b) for a, b in zip(left[1], right[1]) if a != b)
    assert (
        a[:4] == b[:4]
        and a[0] == right[3]["version"]
        and (a[4]["kind"], b[4]["kind"]) == ("ACCEPT_TRADE", "REJECT_TRADE")
    )
    original = next(
        pr
        for pr in row["projects"]
        if pr["first"]
        and pr["first"]["version"] == receipt["version"]
        and pr["site"] == receipt["projects"][0]["site"]
    )
    site = original["site"]
    near = {site, *(w for edge in row["public_board"]["edges"] if site in edge for w in edge)}
    root = original["view"]["context"]

    def first(data):
        h = next((r for r in data[2] if r[3] >= root["version"] and r[2] in near), None)
        return {
            "first": h,
            "within_eight": h if h and h[0] < root["turn_number"] + 8 else None,
            "end": data[0],
        }

    baseline, changed = first(left), first(right)
    assert baseline["within_eight"] == [receipt[k] for k in ("turn", "actor", "settled", "version")]
    return {
        "board": row["board"],
        "seat": row["seat"],
        "site": site,
        "root_turn": root["turn_number"],
        "rival_seat": receipt["actor"],
        "offer": receipt["trades"][0],
        "intervention": left[3],
        "baseline": baseline,
        "one_rejection": changed,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    tasks = jobs()
    out = HERE / "trade-forks.json"
    if a.mode in ("run", "replay"):
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(a.workers, initializer=_configure_worker) as ex,
        ):
            rows = list(ex.map(one, tasks if a.mode == "run" else tasks[:1]))
        if a.mode == "run":
            ARENA["dump"](out, rows)
        else:
            assert rows[0] == json.loads(out.read_bytes())[0]
    observed = json.loads(out.read_bytes())
    assert [r["board"] for r in observed] == [s["board"] for s, _ in tasks]

    def closed_by(r, key):
        f = r[key]["within_eight"]
        return f[1] if f else None

    s = {
        "selected_closures": len(observed),
        "boards": len({r["board"] for r in observed}),
        "same_rival_by_eight_after_rejection": sum(
            closed_by(r, "one_rejection") == r["rival_seat"] for r in observed
        ),
        "same_rival_same_vertex_same_turn": sum(
            r["one_rejection"]["first"] is not None
            and r["baseline"]["first"][:3] == r["one_rejection"]["first"][:3]
            for r in observed
        ),
        "open_after_rejection": sum(closed_by(r, "one_rejection") is None for r in observed),
        "focal_first_after_rejection": sum(
            closed_by(r, "one_rejection") == r["seat"] for r in observed
        ),
        "stock_focal_wins": sum(r["baseline"]["end"]["winner"] == r["seat"] for r in observed),
        "one_rejection_focal_wins": sum(
            r["one_rejection"]["end"]["winner"] == r["seat"] for r in observed
        ),
    }
    dest = HERE / "trade-summary.json"
    if a.mode == "run":
        ARENA["dump"](dest, s)
    else:
        assert s == json.loads(dest.read_bytes())
    print(s, flush=True)


if __name__ == "__main__":
    main()
