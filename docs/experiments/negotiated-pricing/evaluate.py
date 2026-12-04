"""Run the registered candidate against immutable archived pricing controls."""

from __future__ import annotations

import argparse
import copy
import gzip
import importlib
import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "dynamic-market-arena"
sys.path.insert(0, str(OLD))

import arena

ARCHIVE = OLD / "games.jsonl.gz"
ARCHIVE_SHA = "48290aa5e74efafea4738bdb99a04cad51352fcf19cd281c510b7c1d147ecf66"
START = 497620000
N = 512
PARITY = (32, 37, 42, 47, 48, 53, 58, 63)
DEVELOPMENT = (0, 1, 6, 16, 18)
STAGES = {"parity": PARITY, "challenger": range(N)}
ORIGINAL_PLAYERS = arena.make_players
ORIGINAL_GROUP = arena.group_quote


def controls():
    if arena.sha(ARCHIVE) != ARCHIVE_SHA:
        raise ValueError("published game archive changed")
    rows = {}
    with gzip.open(ARCHIVE, "rt") as f:
        for line in f:
            row = json.loads(line)
            if row["arm"] == "dynamic":
                i = row["index"]
                if i in rows or any(
                    row[k] != v for k, v in arena.assignment(i, START, "dynamic").items()
                ):
                    raise ValueError("duplicated or invalid full-policy control")
                rows[i] = row
    if set(rows) != set(range(N)):
        raise ValueError("incomplete published controls")
    return rows


def identity(overlay, original):
    current = arena.source(overlay, True)
    reference = copy.deepcopy(original)
    reference["files"]["dynamic_market.py"] = current["files"]["dynamic_market.py"]
    if current != reference:
        raise ValueError("release, engine, runner or incumbent pricing differs from control")
    return {
        "runtime": current,
        "control": original,
        "control_archive_sha256": ARCHIVE_SHA,
        "candidate_sha256": arena.sha(overlay / "negotiated_pricing.py"),
        "evaluate_sha256": arena.sha(__file__),
        "protocol_sha256": arena.sha(HERE / "PROTOCOL.md"),
    }


def build_roster(roster, overlay, job, signatures):
    expected = arena.assignment(job["index"], START, "dynamic")["roster"]
    if roster != expected:
        raise ValueError("unexpected matchup")
    players, outgoing = ORIGINAL_PLAYERS(roster, overlay)
    module = importlib.import_module("colonist_rl.negotiated_pricing")
    if Path(module.__file__).resolve() != overlay / "negotiated_pricing.py":
        raise ValueError("candidate imported from outside the frozen overlay")
    if job["stage"] == "challenger":
        outgoing[job["focal"]] = module.NegotiatedPricePolicy(players[job["focal"]])
    for seat in range(4):
        if seat in outgoing:
            identity = outgoing[seat].trade_identity
            want = (
                "purchase-market-v2"
                if seat == job["focal"] and job["stage"] == "challenger"
                else "purchase-market-v1"
            )
            if identity != want or (
                isinstance(outgoing[seat], module.NegotiatedPricePolicy)
                != (want == "purchase-market-v2")
            ):
                raise ValueError("outgoing policy leaked across seats")
        else:
            identity = roster[seat]
        signatures.append(
            {
                "seat": seat,
                "ordinary_and_response": f"{type(players[seat]).__module__}.{type(players[seat]).__qualname__}",
                "outgoing": identity,
            }
        )
    return players, outgoing


def reference_fill(market, view, request, players, reference, seed):
    # Isolated market ledger shares the untouched board only for observing recipients.
    branch = copy.deepcopy(
        market, {id(market.game): market.game, id(market.game.game): market.game.game}
    )
    quote = branch.post(
        view.player_id, view.context.version, request.audience, request.give, request.receive
    )
    order = list(quote.audience)
    random.Random(seed).shuffle(order)
    replies = []
    for seat in order:
        observed = branch.response_view(quote, seat)
        reply = copy.deepcopy(players[seat]).act(observed)
        if reply not in observed.legal_actions or reply.kind not in (
            "ACCEPT_TRADE",
            "REJECT_TRADE",
        ):
            raise ValueError("unavailable reference reply")
        yes = reply.kind == "ACCEPT_TRADE"
        replies.append((seat, yes))
        if yes and market.profile == "first_accept":
            return seat, replies
    willing = [seat for seat, yes in replies if yes]
    return reference.choose_partner(view, quote, willing), replies


def capture_quote(market, view, request, players, policy, seed, *, focal, probes):
    if view.player_id == focal and sum(request.give) == sum(request.receive) == 1:
        history = market.history_for(view)
        if history.remaining == 3:
            from colonist_rl.dynamic_trade_policy import DynamicTradePolicy

            reference = DynamicTradePolicy(copy.deepcopy(players[focal]))
            priced = reference.propose_quote(view, history)
            comparison = {
                "turn": view.context.turn_number,
                "version": view.context.version,
                "reference": None,
            }
            if priced is not None:
                comparison["reference"] = {
                    "audience": priced.audience,
                    "give": priced.give,
                    "receive": priced.receive,
                }
                if priced.receive == request.receive and sum(priced.give) == 2:
                    seat, replies = reference_fill(market, view, priced, players, reference, seed)
                    comparison["reference"]["partner"] = seat
                    comparison["reference"]["replies"] = replies
            probes.append(comparison)
    return ORIGINAL_GROUP(market, view, request, players, policy, seed)


def check_parity(row, old):
    # Timing and source receipts differ. All original game data and outcomes must reproduce.
    for key in old.keys() - {"source", "focal_timing"}:
        if json.loads(json.dumps(row[key])) != old[key]:
            raise ValueError(f"archived control mismatch {old['index']}/{key}")


def work(job, old, overlay, fingerprint, out):
    signatures = []
    probes = []
    focal_versions = []
    if identity(overlay, old["source"]) != fingerprint:
        raise ValueError("frozen worker source changed")

    def factory(roster, path):
        return build_roster(roster, path, job, signatures)

    def quotes(market, view, request, players, policy, seed):
        if view.player_id == job["focal"]:
            focal_versions.append(view.context.version)
        if job["stage"] == "challenger":
            return capture_quote(
                market, view, request, players, policy, seed, focal=job["focal"], probes=probes
            )
        return ORIGINAL_GROUP(market, view, request, players, policy, seed)

    with patch.object(arena, "make_players", factory), patch.object(arena, "group_quote", quotes):
        row = arena.play(job, overlay, fingerprint)
    row["policies"] = signatures
    row["matched_price_probes"] = probes
    row["focal_quote_versions"] = focal_versions
    if job["stage"] == "parity":
        check_parity(row, old)
    if identity(overlay, old["source"]) != fingerprint:
        raise ValueError("source changed during game")
    arena.save_atomic(out, row)
    return job["index"], job["stage"]


def path_for(output, i, stage):
    return output / stage / f"{i:04d}.json.gz"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overlay", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    overlay = args.overlay.resolve()
    originals = controls()
    fingerprint = identity(overlay, originals[0]["source"])
    args.output.mkdir(parents=True, exist_ok=True)
    marker = args.output / "source.json"
    if marker.exists() and json.loads(marker.read_text()) != fingerprint:
        raise ValueError("output directory belongs to a different candidate")
    marker.write_text(json.dumps(fingerprint, indent=2, sort_keys=True) + "\n")
    todo = []
    for stage, indices in STAGES.items():
        for i in indices:
            old = originals[i]
            if old["source"] != originals[0]["source"]:
                raise ValueError("mixed original policy sources")
            job = {**arena.assignment(i, START, "dynamic"), "stage": stage}
            path = path_for(args.output, i, stage)
            if path.exists():
                row = arena.read(path)
                if row["source"] != fingerprint or any(row[k] != v for k, v in job.items()):
                    raise ValueError(f"incompatible resume row {path}")
                if stage == "parity":
                    check_parity(row, old)
                continue
            if stage == "challenger":
                # Workers only need the source and assignment for challenger games.
                old = {"source": old["source"]}
            todo.append((job, old, overlay, fingerprint, path))
    print(f"Playing {len(todo)} remaining games with {args.workers} workers", flush=True)
    if todo:
        with ProcessPoolExecutor(args.workers, initializer=arena.setup_worker) as pool:
            futures = [pool.submit(work, *item) for item in todo]
            for n, f in enumerate(as_completed(futures), 1):
                _, stage = f.result()
                if n % 16 == 0 or stage == "parity" or n == len(todo):
                    print(f"Completed {n}/{len(todo)}; {stage} game verified", flush=True)


if __name__ == "__main__":
    main()
