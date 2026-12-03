"""Test one qualified pricing policy against opponents that also use it."""
import argparse
import gzip
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
sys.path.insert(0, str(STUDY / "games"))
import run as games
from continuations import Chance, check_choice, offer_window
from colonist_rl.trades import validate_trade_offer


BOOK = json.loads((HERE / "boards.json").read_bytes())
SPECS = {row["board"]: row for row in BOOK["boards"]}
OUT = games.ROOT / "runs/v7-trade-promotion/adoption"


def choose_policy(winner):
    with (STUDY / "primary-verdict.json").open() as stream:
        verdict = json.load(stream)
    assert winner == verdict["provisional_policy"] and winner in ("learned", "candidate")
    for name, digest in verdict["inputs"].items():
        assert games.sha((STUDY / name).read_bytes()) == digest


def identity(winner):
    return dict(policy=winner, policy_lock=games.checked_lock(winner),
                default_lock=games.checked_lock("default"), board_book=games.sha((HERE/"boards.json").read_bytes()),
                source=games.sha(Path(__file__).read_bytes()))


def play_one(board, slot, focal_arm, winner):
    focal_seat = slot["seat"]
    agent = {p: games.native(focal_arm if p == focal_seat else winner) for p in range(4)}
    env = games.corrected_game(cache_observations=True)
    initial = env.reset(board)
    assert games.layout_hash(initial.board) == SPECS[board]["layout"]
    tape = Chance(env, slot["chance"])
    prefix = hashlib.sha256()
    setup, focal_windows = [], []
    used = set()
    sent = accepted = 0
    for _ in range(10000):
        view = env.observe()
        actor, turn = view.player_id, view.context.turn_number
        if offer_window(view) and (actor, turn) not in used:
            used.add((actor, turn))
            offer = agent[actor].propose(view)
            if actor == focal_seat:
                focal_windows.append([turn, prefix.hexdigest(), games.terms(offer)])
            if offer:
                assert validate_trade_offer(offer, view, view.context)
                check_choice(view, offer)
                prefix.update(games.encode([turn, actor, "offer", games.terms(offer)]))
                sent += actor == focal_seat
                env.offer_trade(offer)
                continue
        action = check_choice(view, agent[actor].act(view))
        if view.context.kind in ("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"):
            setup.append([actor, action.kind, action.target])
        if view.context.offer is not None and view.context.offer.proposer == focal_seat:
            accepted += action.kind == "ACCEPT_TRADE"
        prefix.update(games.encode([turn, actor, "act", games.asdict(action)]))
        result = tape.step(env, view, action)
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated and result.winner in range(4)
            assert len(setup) == 16
            assert env.observe(result.winner).own_victory_points >= view.rules.victory_points
            env.assert_resource_conservation()
            return dict(winner=result.winner, trace=prefix.hexdigest(), rolls=tape.rolls,
                        turns=turn, setup=setup, offers=sent, accepted=accepted, windows=focal_windows)
    raise RuntimeError("No terminal winner within the decision cap")


def play_job(args):
    board, slot, focal, winner = args
    path = OUT / winner / focal / f'{board}-{slot["seat"]}.json.gz'
    stamp = dict(board=board, slot=slot, role=focal, identity=identity(winner))
    if path.is_file():
        assert games.read(path)["stamp"] == stamp
        return
    record = play_one(board, slot, focal, winner)
    games.write_file(path, gzip.compress(games.encode(dict(stamp=stamp, run=record)), mtime=0))


def assigned(winner):
    for board, row in SPECS.items():
        for slot in row["slots"]:
            for arm in ("default", winner):
                yield board, slot, arm, winner


def summarize(rows, winner):
    lookup = {(r["board"], r["seat"]): r for r in rows}
    assert set(lookup) == {(b,s["seat"]) for b, spec in SPECS.items() for s in spec["slots"]}
    assert len(rows) == len(lookup) == 384
    margins = []
    counts = {k:0 for k in ("winner_only","default_only","both","neither","changed")}
    focal_wins = {a:0 for a in ("default", winner)}
    for board, spec in SPECS.items():
        score = 0
        for seat in range(4):
            r = lookup[board,seat]
            assert r["layout"] == spec["layout"] and r["chance"] == spec["slots"][seat]["chance"]
            a, b = r["arms"][winner], r["arms"]["default"]
            assert a["setup"] == b["setup"]
            common = min(len(a["rolls"]),len(b["rolls"]))
            assert a["rolls"][:common] == b["rolls"][:common]
            changed = False
            for wa, wb in zip(a["windows"], b["windows"]):
                assert wa[:2] == wb[:2]
                if wa[2] != wb[2]:
                    changed = True
                    break
            if not changed:
                assert a["windows"] == b["windows"] and a["trace"] == b["trace"] and a["winner"] == b["winner"]
            counts["changed"] += changed
            aw, bw = a["winner"] == seat, b["winner"] == seat
            score += int(aw)-int(bw)
            counts["both" if aw and bw else "winner_only" if aw else "default_only" if bw else "neither"] += 1
            focal_wins[winner] += aw
            focal_wins["default"] += bw
        margins.append(score/4)
    margins = np.array(margins)
    draws = np.random.default_rng(199204997).choice(margins, (20000,len(margins)), replace=True).mean(axis=1)
    low, high = np.quantile(draws,[.025,.975])
    return dict(adopted_policy=winner, boards=96, games_per_arm=384, wins=focal_wins,
                paired=counts, delta=float(margins.mean()), ci95=[float(low),float(high)],
                deployment_criterion_met=bool(low > -.04))


def publish(winner):
    rows = []
    for board, spec in SPECS.items():
        for slot in spec["slots"]:
            row = dict(board=board, seat=slot["seat"], layout=spec["layout"], chance=slot["chance"], arms={})
            for focal in ("default",winner):
                p = OUT / winner / focal / f'{board}-{slot["seat"]}.json.gz'
                rec = games.read(p)
                assert rec["stamp"] == dict(board=board, slot=slot, role=focal, identity=identity(winner))
                row["arms"][focal]=rec["run"]
            rows.append(row)
    data = gzip.compress(b"".join(games.encode(r)+b"\n" for r in rows),mtime=0)
    games.write_file(HERE/"cases.jsonl.gz",data)
    result = summarize(rows,winner) | dict(cases_sha256=games.sha(data), identity=identity(winner))
    games.write_file(HERE/"summary.json",(json.dumps(result,indent=2)+"\n").encode())
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation",choices=["run","publish","verify"])
    parser.add_argument("winner",choices=["learned","candidate"])
    parser.add_argument("--workers",type=int,default=8)
    args = parser.parse_args()
    choose_policy(args.winner)
    if args.operation == "run":
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for i, _ in enumerate(pool.map(play_job,assigned(args.winner)),1):
                if i%96==0:
                    print(i,"of 768 completed policy games",flush=True)
    elif args.operation == "publish":
        publish(args.winner)
    else:
        saved=json.loads((HERE/"summary.json").read_bytes())
        with gzip.open(HERE/"cases.jsonl.gz","rt") as stream:
            material=summarize(list(map(json.loads,stream)),args.winner)
        assert saved == material | dict(cases_sha256=games.sha((HERE/"cases.jsonl.gz").read_bytes()),identity=identity(args.winner))
        print("verified",material)
