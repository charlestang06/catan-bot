"""Durable, compressed logs of observed Colonist games and policy exchanges."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
from base64 import b64encode
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import time_ns
from uuid import UUID, uuid4

from ...contracts import DEVELOPMENT_CARDS
from ...consequences import PUBLIC_BUILD_COSTS
from ...settlement_sites import connected_settlement_sites
from ..observation_io import observation_to_dict, view_from_dict

FORMAT = "catan-colonist-replay"
VERSION = 1
_NATIVE_DEVELOPMENT = {"play_knight", "play_year_of_plenty", "play_monopoly", "play_road_building"}
_DEVELOPMENT_ACTIONS = {"PLAY_KNIGHT_CARD", "PLAY_YEAR_OF_PLENTY", "PLAY_MONOPOLY", "PLAY_ROAD_BUILDING"}


def _source_identity():
    root = Path(__file__).resolve().parents[4]
    try:
        def git(*args):
            return subprocess.check_output(("git", *args), cwd=root, stderr=subprocess.DEVNULL)
        revision = git("rev-parse", "HEAD").decode().strip()
        diff = git("diff", "--binary", "HEAD")
        untracked = git("ls-files", "--others", "--exclude-standard", "-z", "--", "src")
    except (OSError, subprocess.CalledProcessError):
        return None
    digest = hashlib.sha256(diff)
    for path in filter(None, untracked.split(b"\0")):
        contents = (root / os.fsdecode(path)).read_bytes()
        digest.update(path + b"\0" + hashlib.sha256(contents).digest())
    return {"revision": revision, "worktree_sha256": digest.hexdigest()}


def _digest(stream):
    return hashlib.file_digest(stream, "sha256").digest()


class MatchArchive:
    def __init__(self, directory: Path, match_url: str, *, seat: int, policy: str, checkpoint=None):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        match_id = uuid4().hex
        if checkpoint is not None and checkpoint.exists():
            previous = json.loads(checkpoint.read_text())
            if previous["url"] == match_url and previous["seat"] == seat:
                match_id = UUID(previous["id"]).hex
        self.path = directory / f"{match_id}.jsonl"
        self.worker = uuid4().hex
        self._previous_frame = None
        self._previous_ledger = None
        self._last_turn = None
        self._last_evidence = None
        if self.path.with_suffix(".jsonl.gz").exists():
            # A verified terminal can be followed by a crash before the bridge clears the pin.
            match_id = uuid4().hex
            self.path = directory / f"{match_id}.jsonl"
        self.stream = open(os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600), "r+b")
        try:
            size = self.stream.seek(0, os.SEEK_END)
            # A killed writer can leave a partial last record. Keep every complete record.
            while size:
                self.stream.seek(max(0, size - 8192))
                block = self.stream.read(min(size, 8192))
                newline = block.rfind(b"\n")
                if newline >= 0:
                    self.stream.truncate(max(0, size - 8192) + newline + 1)
                    break
                size -= len(block)
            else:
                self.stream.truncate(0)
                self.record("match", {
                    "format": FORMAT, "schema": VERSION, "match_id": match_id,
                    "url": match_url, "seat": seat,
                }, sync=True)
            if size:
                self.stream.seek(0)
                header = json.loads(self.stream.readline())
                if (header.get("format"), header.get("schema"), header.get("match_id"),
                    header.get("url"), header.get("seat")) != (FORMAT, VERSION, match_id, match_url, seat):
                    raise ValueError("archive header does not match the attached game")
            if checkpoint is not None:
                staged = checkpoint.with_suffix(".tmp")
                staged.write_text(json.dumps({"id": match_id, "url": match_url, "seat": seat}))
                staged.replace(checkpoint)
            self.record("worker", {
                "policy": policy, "python": sys.version.split()[0], "source": _source_identity(),
            }, sync=True)
        except BaseException:
            self.stream.close()
            raise

    def record(self, kind, fields, *, sync=False):
        row = {"kind": kind, "worker": self.worker, "time_ns": time_ns(), **fields}
        self.stream.write((json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n").encode())
        self.stream.flush()
        if sync:
            os.fsync(self.stream.fileno())

    def ledger(self, ledger):
        if ledger != self._previous_ledger:
            self._previous_ledger = ledger
            self.record("visible_ledger", {"ledger": asdict(ledger)})

    def frame(self, frame):
        view = frame.capture.observation
        signature = (
            view, frame.ui, frame.controls, frame.stages, frame.capture.stable,
            frame.capture.target_mode, frame.bank_visible, frame.deck_visible,
        )
        if signature == self._previous_frame:
            return
        self._previous_frame = signature
        turn = (view.context.turn_number, view.context.turn_owner)
        self.record("frame", {
            "observation": observation_to_dict(view), "ui": asdict(frame.ui),
            "controls": [asdict(control) for control in frame.controls],
            "stages": [asdict(stage) for stage in frame.stages],
            "stable": frame.capture.stable, "target_mode": frame.capture.target_mode,
            "bank_visible": frame.bank_visible, "deck_visible": frame.deck_visible,
            "capture_sha256": frame.capture.screenshot_sha256,
        }, sync=turn != self._last_turn)
        self._last_turn = turn

    def failure_evidence(self, evidence, reason):
        if evidence is None:
            return
        digest = hashlib.sha256(evidence).hexdigest()
        if digest == self._last_evidence:
            return
        self._last_evidence = digest
        self.record("failure_evidence", {
            "reason": reason, "sha256": digest, "base64": b64encode(evidence).decode("ascii"),
        })

    def close(self):
        if not self.stream.closed:
            try:
                os.fsync(self.stream.fileno())
            finally:
                self.stream.close()

    def finish(self):
        self.close()
        target = self.path.with_suffix(".jsonl.gz")
        staged = NamedTemporaryFile(dir=target.parent, prefix=f".{target.name}.", delete=False)
        temporary = Path(staged.name)
        try:
            with staged:
                with gzip.GzipFile(fileobj=staged, mode="wb", filename="", mtime=0) as packed, self.path.open("rb") as raw:
                    shutil.copyfileobj(raw, packed)
                staged.flush()
                os.fsync(staged.fileno())
            with self.path.open("rb") as raw, gzip.open(temporary, "rb") as unpacked:
                if _digest(raw) != _digest(unpacked):
                    raise OSError("replay archive verification failed")
            temporary.replace(target)
            self.path.unlink()
        finally:
            temporary.unlink(missing_ok=True)
        return target


def records(path: Path):
    compressed = path.suffix == ".gz"
    open_archive = gzip.open if compressed else open
    with open_archive(path, "rb") as stream:
        header = json.loads(stream.readline())
        if (header.get("kind"), header.get("format"), header.get("schema")) != ("match", FORMAT, VERSION):
            raise ValueError("unsupported Colonist replay archive")
        yield header
        for line in stream:
            if not line.endswith(b"\n"):
                if compressed:
                    raise ValueError("compressed replay ends inside a record")
                break
            yield json.loads(line)


def _settlement_alternatives(encoded):
    view = view_from_dict(encoded)
    direct = [action.target for action in view.legal_actions if action.kind == "BUILD_SETTLEMENT"]
    if direct:
        return {"sites": direct, "trades": []}
    own = next(player for player in view.players if player.player_id == view.player_id)
    if not own.settlements_left:
        return None
    sites = connected_settlement_sites(view.board, view.buildings, view.roads, view.player_id)
    if not sites:
        return None
    cost = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]
    trades = [
        {"give": action.give, "receive": action.receive}
        for action in view.legal_actions
        if action.kind == "MARITIME_TRADE"
        and all(
            owned - give + receive >= needed
            for owned, give, receive, needed in zip(view.hand, action.give, action.receive, cost, strict=True)
        )
    ]
    if trades:
        return {"sites": sites, "trades": trades}
    return None


def gameplay_summary(header, timeline):
    """Summarize observed action outcomes and offer sizes from one match."""
    actions = {}
    offer_sizes = Counter()
    visible_offers = {}
    finalized_offers = set()
    trade_replies = {}
    domestic_transfers = 0
    seen_transfers = None
    wait_reasons = Counter()
    development_menus = Counter()
    development_selections = Counter()
    development_decisions = {}
    settlement_alternatives = []
    build_decisions = {}
    pending_sites = {}
    committed_rolls = 0
    policy_menu = None
    worker_sessions = 0
    own_cards = None
    own_score = None
    result = None
    turns = Counter()
    turn = None
    other_turn_started = False
    check_post_roll_attach = True
    prompt = None

    def count_turn(*, interrupted=False):
        if turn is None:
            return
        if turn == {"ROLL", "END_TURN"}:
            turns["rolled_and_ended"] += 1
        elif "END_TURN" in turn:
            turns["missing_roll_receipt"] += 1
        elif other_turn_started:
            turns["missing_end_receipt" if "ROLL" in turn else "missing_both_receipts"] += 1
        elif interrupted:
            turns["interrupted"] += 1
        elif result is not None:
            turns["match_ended"] += 1
        else:
            turns["in_progress"] += 1

    for row in timeline:
        if row["kind"] == "game_end":
            result = row
        elif row["kind"] == "worker":
            check_post_roll_attach = turn is None or other_turn_started or "END_TURN" in turn
            prompt = None
            count_turn(interrupted=True)
            turn = None
            other_turn_started = False
            policy_menu = None
            seen_transfers = None
            worker_sessions += 1
        elif row["kind"] == "visible_ledger":
            prompt = row["ledger"]["prompt"]
            if prompt == "Roll Dice" and (turn is None or other_turn_started or "END_TURN" in turn):
                count_turn()
                turn = set()
                other_turn_started = False
            elif prompt.casefold().endswith(" is rolling dice") and turn is not None:
                other_turn_started = True
        elif row["kind"] == "wait" and row.get("action") and row.get("reason"):
            wait_reasons[(row["action"], row["reason"])] += 1
        elif row["kind"] == "frame":
            view = row["observation"]["observation"]
            context = view.get("context", {})
            player_id = view.get("player_id")
            transfers = Counter(
                (event["sequence"], event["actor"], event["recipient"], tuple(event["give"]), tuple(event["receive"]))
                for event in view.get("events", ())
                if event["kind"] == "DOMESTIC_TRADE" and player_id in (event["actor"], event["recipient"])
            )
            if seen_transfers is None:
                # A newly attached worker can start with old transfers in its visible feed.
                seen_transfers = transfers
            else:
                domestic_transfers += (transfers - seen_transfers).total()
                seen_transfers |= transfers
            if (
                check_post_roll_attach and prompt == "Your Turn" and turn is None
                and context.get("kind") == "PLAY_TURN" and context.get("has_rolled")
                and player_id is not None and player_id == context.get("actor") == context.get("turn_owner")
            ):
                # A worker can attach after the roll. Keep the observed turn
                # without attributing a roll to this worker.
                turn = set()
            check_post_roll_attach = False
            own_cards = view["development"]
            own = next((p for p in view.get("players", ()) if p["player_id"] == player_id), None)
            if own is not None:
                hidden = own_cards[DEVELOPMENT_CARDS.index("VICTORY_POINT")]
                own_score = {
                    "public": own["victory_points"],
                    "hidden": hidden,
                    "total": own["victory_points"] + hidden,
                    "terminal_frame": context.get("kind") == "GAME_END",
                }
        elif row["kind"] == "native_request" and row["payload"].get("type") == "decide":
            development_menus.update({move[0] for move in row["payload"]["legal"]} & _NATIVE_DEVELOPMENT)
        elif row["kind"] == "native_reply" and row["payload"].get("type") == "decide":
            action = row["payload"].get("action")
            if action and action[0] in _NATIVE_DEVELOPMENT:
                development_selections[action[0]] += 1
        elif row["kind"] == "policy_observation":
            # Count choices from the menu autoplay actually passed to the policy.
            # A prepared choice can be used without another native request.
            view = row["observation"]["observation"]
            context = view["context"]
            phase = "after_roll" if context["has_rolled"] else "before_roll"
            legal = {action["kind"] for action in view["legal_actions"]} & _DEVELOPMENT_ACTIONS
            policy_menu = (context["version"], phase, legal, row["observation"])
        elif row["kind"] == "policy_selected":
            action = row["action"]
            if policy_menu is not None and row["version"] == policy_menu[0] and action is not None:
                _, phase, legal, encoded = policy_menu
                for card in sorted(legal):
                    choices = development_decisions.setdefault(card, {}).setdefault(phase, Counter())
                    choices[action["kind"]] += 1
                # Count each physical option once per decision, even if several
                # sites are available or the policy reused a prepared choice.
                if encoded["observation"]["context"].get("kind") == "PLAY_TURN":
                    menu = encoded["observation"]["legal_actions"]
                    for build in ("BUILD_SETTLEMENT", "BUILD_CITY"):
                        if any(move["kind"] == build for move in menu):
                            build_decisions.setdefault(build, Counter())[action["kind"]] += 1
                if action["kind"] in ("BUY_DEVELOPMENT_CARD", "MARITIME_TRADE"):
                    alternate = _settlement_alternatives(encoded)
                    funds_settlement = alternate is not None and action["kind"] == "MARITIME_TRADE" and any(
                        tuple(action["give"]) == trade["give"] and tuple(action["receive"]) == trade["receive"]
                        for trade in alternate["trades"]
                    )
                    if alternate is not None and not funds_settlement:
                        settlement_alternatives.append({
                            "worker": row.get("worker"), "version": row["version"], "selected": action, **alternate,
                        })
                        for site in alternate["sites"]:
                            pending_sites.setdefault(site, []).append((settlement_alternatives[-1], committed_rolls))
            policy_menu = None
        elif row["kind"] == "execution":
            action = row["action"]
            actions.setdefault(action["kind"], Counter())[row["status"]] += 1
            if row["status"] == "committed" and action["kind"] == "ROLL":
                committed_rolls += 1
            if row["status"] == "committed" and action["kind"] == "BUILD_SETTLEMENT":
                # Only a verified receipt closes a deferred opportunity. Missing
                # receipts (including during reconnects) cannot establish a miss.
                for choice, rolls_at_choice in pending_sites.pop(action.get("target"), ()):
                    choice.setdefault("later_verified_settlement", {
                        "worker": row.get("worker"), "version": row.get("version"),
                        "site": action["target"], "intervening_roll_receipts": committed_rolls - rolls_at_choice,
                    })
            if turn is not None and row["status"] == "committed" and action["kind"] in ("ROLL", "END_TURN"):
                turn.add(action["kind"])
            if action["kind"] in ("ACCEPT_TRADE", "REJECT_TRADE", "COUNTER_TRADE"):
                receipt = next(iter(row.get("evidence", ())), None)
                outcome = {
                    "visible reply marker": "reply_marked",
                    "accept control cleared on the same offer": "accept_control_cleared",
                    "reject control cleared on the same offer": "reject_control_cleared",
                    "offer panel closed": "offer_closed",
                    "verified directed counteroffer receipt": "counter_posted",
                    "visible revised row matches the submitted counteroffer": "counter_row_visible",
                    "original offer expired without a verified counteroffer": "counter_expired",
                }.get(receipt, row["status"])
                if outcome == "pending" and row.get("reason") in (
                    "Rejection acknowledgement did not appear", "Counteroffer acknowledgement did not appear",
                ):
                    outcome = "unacknowledged"
                trade_replies.setdefault(action["kind"], Counter())[outcome] += 1
            if action["kind"] == "OFFER_TRADE":
                for evidence in row["evidence"]:
                    if not evidence.startswith("visible offer "):
                        continue
                    identity = (row["worker"], evidence.removeprefix("visible offer "))
                    if identity not in visible_offers:
                        size = sum(action["give"]), sum(action["receive"])
                        visible_offers[identity] = size
                        offer_sizes[size] += 1
            elif action["kind"] == "FINALIZE_TRADE" and row["status"] == "committed":
                finalized_offers.add((row["worker"], action["offer_id"]))

    count_turn()
    finalized_sizes = Counter(visible_offers[identity] for identity in finalized_offers & visible_offers.keys())
    return {
        "url": header["url"],
        "result": result,
        "worker_sessions": worker_sessions,
        "committed_actions": sum(outcomes["committed"] for outcomes in actions.values()),
        "actions": actions,
        "observed_regular_turns": turns,
        "own_score_at_last_frame": own_score,
        "trade_replies": trade_replies,
        "verified_domestic_transfers": domestic_transfers,
        "development_at_last_frame": (
            dict(zip(DEVELOPMENT_CARDS, own_cards, strict=True)) if own_cards is not None else None
        ),
        "native_development_menus": development_menus,
        "native_development_selections": development_selections,
        "development_decisions": development_decisions,
        "direct_build_decisions": build_decisions,
        "settlement_alternatives_at_purchase_or_trade": settlement_alternatives,
        "posted_offer_sizes": [
            {"cards_offered": give, "cards_requested": receive, "count": count}
            for (give, receive), count in sorted(offer_sizes.items())
        ],
        "finalized_posted_offer_sizes": [
            {"cards_offered": give, "cards_requested": receive, "count": count}
            for (give, receive), count in sorted(finalized_sizes.items())
        ],
        "action_waits": [
            {"action": action, "reason": reason, "count": count}
            for (action, reason), count in wait_reasons.most_common()
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--events", action="store_true", help="emit all records as JSONL")
    mode.add_argument("--native-wire", action="store_true", help="emit exact native worker requests and replies")
    mode.add_argument("--win-odds", action="store_true", help="emit four-player win estimates by verified position")
    mode.add_argument("--search-depth", action="store_true", help="emit recorded native search depths as JSONL")
    mode.add_argument("--gameplay", action="store_true", help="summarize action outcomes, posted offers, and waits")
    args = parser.parse_args(argv)
    try:
        timeline = records(args.archive)
        header = next(timeline)
        if args.gameplay:
            print(json.dumps(gameplay_summary(header, timeline)))
        elif args.search_depth:
            for row in timeline:
                if row["kind"] == "native_reply" and row["payload"].get("search_depth") is not None:
                    payload = row["payload"]
                    print(json.dumps({
                        "worker": row["worker"], "game_id": payload["game_id"], "n": payload["n"],
                        "action": payload["action"], "search_depth": payload["search_depth"],
                    }))
        elif args.win_odds:
            for row in timeline:
                if row["kind"] == "win_odds":
                    print(json.dumps(row))
        elif args.events or args.native_wire:
            if args.events:
                print(json.dumps(header))
            for row in timeline:
                if args.events or row["kind"] in ("native_request", "native_reply"):
                    print(json.dumps(row))
        else:
            counts = Counter()
            result = None
            for row in timeline:
                counts[row["kind"]] += 1
                if row["kind"] == "game_end":
                    result = row
            print(json.dumps({"match_id": header["match_id"], "url": header["url"], "counts": counts, "result": result}))
    except (OSError, ValueError, EOFError) as error:
        parser.error(str(error))
    return 0
