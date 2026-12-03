"""Isolate focal second-window triggers while reusing the locked full-game runner."""
import argparse
import gzip
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parents[1] / "v7-parallel-studies" / "trade"
sys.path.insert(0, str(PREVIOUS))
import confirm
import run as legacy
from colonist_rl.engine_identity import verify_engine_installation
from tools.fast_paired_study import _configure_worker, _single_thread_environment

ARMS = ("base", "after_abstention", "after_refusal", "full_second")
FIELDS = confirm.FIELDS
DOMAIN = 941360
BOARDS = range(DOMAIN * 1000, DOMAIN * 1000 + 256)
SPOOL = HERE / ".progress"
FREEZE = HERE / "freeze.json"


class IsolatedFocal(legacy.Focal):
    """Filter the single optional call made by the original scheduler."""

    def __init__(self, wide, mode):
        super().__init__(wide)
        self.mode = mode
        self.first_turn = None
        self.first_recipient = None
        self.used_second = False

    def propose(self, view):
        ctx = view.context
        assert ctx.kind == "PLAY_TURN" and ctx.actor == ctx.turn_owner == view.player_id
        assert ctx.has_rolled and not ctx.free_roads
        others = {s for s in range(4) if s != view.player_id}
        if self.first_turn != ctx.turn_number:
            assert set(ctx.eligible_partners) == others
            self.first_turn = ctx.turn_number
            self.used_second = False
            proposal = super().propose(view)
            self.first_recipient = None if proposal is None else proposal.recipient
            return proposal
        assert not self.used_second
        self.used_second = True
        # The original scheduler excludes precisely the recipient of a refused first offer.
        excluded = others - set(ctx.eligible_partners)
        assert not excluded or excluded == {self.first_recipient}
        eligible = (
            self.mode == "after_abstention" and self.first_recipient is None
        ) or (self.mode == "after_refusal" and bool(excluded))
        if eligible:
            return super().propose(view)
        self.windows += 1
        self.proposal_goal = None
        return None


def key(board):
    offset = board - BOARDS.start
    return board, (offset // 4) % 4, FIELDS[offset % 4]


def configure():
    _configure_worker()
    legacy.DOMAIN = DOMAIN
    confirm.key = key
    legacy.new_match = confirm.assigned_match


def frozen_state():
    for name, checksum in json.loads((PREVIOUS / "freeze.json").read_bytes())["sources"].items():
        assert legacy.digest((PREVIOUS / name).read_bytes()) == checksum
    subprocess.run(["git", "-C", str(legacy.CANONICAL), "diff", "--exit-code", legacy.RELEASE,
                    "--", "src", "tools", "uv.lock"], check=True)
    return dict(release=legacy.RELEASE, engine=verify_engine_installation(), domain=DOMAIN,
                boards=[key(b) for b in BOARDS], arms=ARMS,
                sources={name: legacy.digest((HERE / name).read_bytes())
                         for name in ("study.py", "PROTOCOL.md")},
                inherited={name: legacy.digest((PREVIOUS / name).read_bytes())
                           for name in ("confirm.py", "policy.py", "run.py")})


def validate(row):
    board, seat, field = key(row["board"])
    assert (board, seat, field) == (row["board"], row["seat"], row["field"])
    base = row["arms"]["base"]
    for arm in ARMS:
        game = row["arms"][arm]
        assert base["deck"] == game["deck"]
        assert all(x == y for x, y in zip(base["rolls"], game["rolls"]))
        assert game["scores"][game["winner"]] >= 10
        original = {}
        second_turns = set()
        for offer in game["offers"]:
            turn = offer["turn"]
            if offer["occasion"] == "first":
                assert turn not in original and turn not in second_turns
                original[turn] = offer
                continue
            assert turn not in second_turns and arm != "base"
            second_turns.add(turn)
            if offer["occasion"] == "refusal":
                assert arm != "after_abstention" and not original[turn]["accepted"]
                assert original[turn]["recipient"] != offer["recipient"]
            else:
                assert offer["occasion"] == "changed_position" and arm != "after_refusal"
                assert turn not in original or (arm == "full_second" and original[turn]["accepted"])


def job(board):
    board, seat, field = key(board)
    games = {}
    for arm in ARMS:
        if arm in ("base", "full_second"):
            games[arm] = legacy.play(board, seat, field, "base" if arm == "base" else "second")
        else:
            with patch.object(legacy, "Focal", partial(IsolatedFocal, mode=arm)):
                games[arm] = legacy.play(board, seat, field, "second")
    row = dict(board=board, seat=seat, field=field, arms=games)
    validate(row)
    return row


def checkpoint(board):
    return SPOOL / f"{board}.json.gz"


def run(workers):
    SPOOL.mkdir(exist_ok=True)
    (SPOOL / ".gitignore").write_text("*\n")
    todo = [board for board in BOARDS if not checkpoint(board).exists()]
    with _single_thread_environment(), ProcessPoolExecutor(workers, initializer=configure) as pool:
        for i, row in enumerate(pool.map(job, todo, chunksize=1), 1):
            out = checkpoint(row["board"])
            tmp = out.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(legacy.encode(row), mtime=0))
            tmp.replace(out)
            if i % 16 == 0 or i == len(todo):
                print(f"Finished {i}/{len(todo)} four-arm boards", flush=True)
    rows = [json.loads(gzip.decompress(checkpoint(board).read_bytes())) for board in BOARDS]
    for row in rows:
        validate(row)
    (HERE / "games.jsonl.gz").write_bytes(gzip.compress(legacy.journal(rows), mtime=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "run"))
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    args = parser.parse_args()
    state = legacy.encode(frozen_state()) + b"\n"
    if args.mode == "freeze":
        if FREEZE.exists():
            assert FREEZE.read_bytes() == state
        else:
            assert not SPOOL.exists()
            FREEZE.write_bytes(state)
    else:
        assert FREEZE.read_bytes() == state
        run(args.workers)
