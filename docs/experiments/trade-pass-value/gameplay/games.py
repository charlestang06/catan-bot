"""Play the frozen v5, learned and pass proposers through ordinary v5 entry points."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import gzip
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter_ns

from panels import HERE, EXPERIMENTS
from coupling import install_coupling

REPO = EXPERIMENTS.parents[1]
MODEL = HERE.parent / "model"
PREVIOUS = EXPERIMENTS / "trade-build-value/gameplay"
sys.path.insert(0, str(PREVIOUS))
from trial import Table, terms, offer_dict
import reference
from continuations import check_choice, encode, identity, offer_window, write_file
from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.goal_trade import propose_goal_trade
from learned_trade import HumanChoiceRanker, LearnedFallbackPolicy

BOOK = json.loads((HERE / "boards.json").read_bytes())
CACHE = REPO / "runs/trade-pass-value/gameplay"
ARMS = ("v5", "learned", "gate")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class RecordingRanker:
    """Remember which price originated from the learned fallback in this call."""
    def __init__(self):
        self.native = HumanChoiceRanker.load()
        self.last = None

    def fallback(self, view):
        self.last = self.native.fallback(view)
        return self.last


class GatePolicy(LearnedFallbackPolicy):
    def __init__(self):
        super().__init__(RecordingRanker())
        self.withheld = None

    def propose(self, view):
        from pass_model import should_pass

        self.ranker.last = None
        self.withheld = None
        offer = super().propose(view)
        if offer is not None and offer is self.ranker.last and should_pass(view, offer):
            self.withheld = offer
            return None
        return offer


def window(table, view, name, policy, auditor, keep_view):
    # Both actual policy.entrypoint and incumbent use the game's own warmed proof.
    if name == "learned":
        policy.ranker.last = None
    tick = perf_counter_ns()
    actual = policy.propose(view)
    elapsed = (perf_counter_ns() - tick) / 1e6
    withheld = policy.withheld if name == "gate" else None
    suggested = actual or withheld
    if suggested:
        check_choice(view, suggested)
    extra = name != "v5" and suggested is not None and suggested is policy.ranker.last
    if name == "gate":
        auditor._finisher = policy._finisher
        native = auditor.propose(view)
        assert terms(suggested) == terms(native), "gate altered learned dispatch"
        assert withheld is None or extra, "gate withheld a protected or nonexistent proposal"
    record = dict(turn=view.context.turn_number, trace=table.history.hexdigest(),
                  offer=offer_dict(actual) if actual else None, fallback=extra,
                  withheld=offer_dict(withheld) if withheld else None, elapsed_ms=elapsed)
    if withheld:
        from pass_model import explain
        record["explanation"] = explain(view, withheld)
        record["hand"] = view.hand
        record["vp"] = [p.victory_points for p in view.players]
        if keep_view:
            record["observation"] = observation_to_dict(view)
    return actual, record


def model_digest():
    return {n: sha(MODEL/n) for n in ("pass_model.py", "coefficients.json")}


def identity_lock():
    lock = json.loads((PREVIOUS / "inference-lock.json").read_bytes())
    for filename, expected in lock["files"].items():
        assert sha(REPO / filename) == expected, ("upstream file changed", filename)
    assert BOOK["baseline"] == identity() == lock["engine_and_v5"]
    return {n: sha(HERE/n) for n in ("games.py", "panels.py", "boards.json", "coupling.py")} | {
        "v5_study": sha(PREVIOUS / "inference-lock.json")}


def play(board, spec, slot, arm):
    install_coupling()
    if str(MODEL) not in sys.path:
        sys.path.insert(0, str(MODEL))
    reference.BOARDS["boards"][str(board)] = spec
    table = Table(board, slot, ())
    if arm == "v5":
        policy = PlannerPolicy()
    elif arm == "learned":
        policy = LearnedFallbackPolicy(RecordingRanker())
    else:
        policy = GatePolicy()
    table.ordinary[table.seat] = policy
    auditor = LearnedFallbackPolicy()
    windows = []
    first_withheld = True
    while True:
        view = table.env.observe()
        actor, turn = view.player_id, view.context.turn_number
        if offer_window(view) and (turn, actor) not in table.seen:
            table.seen.add((turn, actor))
            if actor == table.seat:
                offer, record = window(table, view, arm, policy, auditor, first_withheld and
                                       (spec["panel"] == "smoke" or board%32 == 0 and actor == 0))
                windows.append(record)
                if record["withheld"]:
                    first_withheld = False
            else:
                offer = (propose_goal_trade(view) if actor in table.specialists
                         else table.ordinary[actor].propose(view))
            if offer is not None:
                # Suppress the old study's irrelevant next-build predictions.
                # Its dispatcher validates the reply and logs newly legal spend.
                table.dispatch(view, check_choice(view, offer), incumbent=offer)
                if actor == table.seat:
                    table.offers[-1]["extra"] = windows[-1]["fallback"]
                continue
        result = table.play_action(view)
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated and result.winner in range(4)
            assert len(table.setup) == 16 and table.tape.rolls and table.pending is None
            table.env.assert_resource_conservation()
            return dict(board=board, seat=slot["seat"], chance=slot["chance"], clockwise=slot["clockwise"],
                        layout=spec["layout"], arm=arm, winner=result.winner, turns=turn,
                        setup=table.setup, rolls=table.tape.rolls, trace=table.history.hexdigest(),
                        windows=windows, offers=table.offers)


def run_one(job):
    board, spec, slot, arm, stamp = job
    path = CACHE / arm / f"{board}-{slot['seat']}.json.gz"
    if path.exists():
        with gzip.open(path,"rt") as f:
            record = json.load(f)
        assert record["source"] == stamp and record["board"] == board and record["seat"] == slot["seat"]
        return
    row = play(board,spec,slot,arm)
    row["source"] = stamp
    write_file(path,gzip.compress(encode(row)+b"\n", mtime=0))


def assignments(panel):
    return [(int(b), spec, slot) for b,spec in sorted(BOOK["boards"].items())
            if spec["panel"] == panel for slot in spec["slots"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel",choices=("smoke","pilot","confirmation"))
    parser.add_argument("--arms",nargs="+",choices=ARMS,default=ARMS)
    parser.add_argument("--workers",type=int,default=2)
    args = parser.parse_args()
    stamp = identity_lock()
    jobs = []
    for arm in args.arms:
        sources = {**stamp, **(model_digest() if arm == "gate" else {})}
        jobs.extend((b,spec,slot,arm,sources) for b,spec,slot in assignments(args.panel))
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i,task in enumerate(as_completed([pool.submit(run_one,j) for j in jobs]),1):
            task.result()
            if i%64 == 0 or i == len(jobs):
                print(args.panel,i,len(jobs),flush=True)


if __name__ == "__main__":
    main()
