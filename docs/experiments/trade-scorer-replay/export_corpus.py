"""Export public player observations and separately keyed human labels from the fixed STAC split."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, replace
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import pickle
import re
from zipfile import ZipFile
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PRIOR = HERE.parent / "second-tournament-replay"
DATA = ROOT / "datasets/stac-decisions-v1"
sys.path.insert(0, str(PRIOR))

from colonist_rl.adapters.observation_io import observation_to_dict, view_from_dict
from colonist_rl.contracts import Action, TradeOffer
from stac_eval import Omit, extract_games
from stac_native import SOURCE, evaluate, load_games
from stac_join import messages, paired_groups
from stac_native_trade_overlap import compare
from trade_eval import _ordinary_reason


def write_lines(path, rows):
    contents = b"".join((json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n").encode() for row in rows)
    path.write_bytes(gzip.compress(contents, compresslevel=9, mtime=0))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exact_action(record, view):
    if record is None:
        return None
    fields = dict(record["human"])
    for basket in ("give", "receive"):
        if basket in fields:
            fields[basket] = tuple(fields[basket])
    action = Action(**fields)
    if action not in view.legal_actions:
        raise ValueError("historical action outside its saved legal menu")
    return asdict(action)


def declared_monopolies(game, record):
    # Publicly declared Monopoly with zero payout has no SQL resource delta.
    # Pair request, named public announcement and server result to one SQL row.
    with ZipFile(SOURCE / "data/stac-situated-2018-05-04.zip") as archive:
        member, = [n for n in archive.namelist()
                   if n.endswith(".soclog") and PurePosixPath(n).parts[4] == game]
        wire = messages(archive.read(member).decode(errors="replace"))
    states = {str(i): row for i, row in record[1].items()}
    actions = [(str(i), k, str(b), str(a), None) for i,k,b,a in record[2]]
    mapping = {"clay": "BRICK", "ore": "ORE", "sheep": "SHEEP", "wheat": "WHEAT", "wood": "WOOD"}
    after_to_id = {after: int(i) for i, kind, before, after, _ in actions if kind == 9.2}
    result = {}
    for _, group, anchors in paired_groups(wire, actions, states):
        if anchors is None:
            continue
        picked = announcement = None
        for ln, kind, fields, _ in group["lines"]:
            if kind == "SOCMonopolyPick":
                n = int(fields["resource"])
                picked = tuple(mapping)[n - 1] if 1 <= n <= 5 else None
                announcement = None
            if kind != "SOCGameTextMsg" or fields.get("nickname") != "Server":
                continue
            text = fields.get("text", "")
            stated = re.fullmatch(r".+ monopolized (clay|ore|sheep|wheat|wood)[.]", text)
            if stated:
                announcement = stated[1]
            totals = re.fullmatch(r"You monopolized (\d+) (clay|ore|sheep|wheat|wood)[.]", text)
            if totals and ln in anchors:
                _, after, kind_id = anchors[ln]
                if kind_id == 9.2 and picked == announcement == totals[2] and int(states[after][9]) == group["seat"]:
                    result[after_to_id[after]] = (mapping[picked], int(totals[1]))
                picked = announcement = None
    return result


def build_game(game, record, split, source_manifest):
    # Raw directed negotiations are anchored separately to source before-state IDs.
    wanted = defaultdict(list)
    exclusions = Counter()
    def outgoing(gid, state, line, view, offer):
        wanted[state].append(("proposal", line, view, offer, None))
    def incoming(gid, state, line, view, offer, accept):
        wanted[state].append(("response", line, view, offer, accept))
    freeze = {
        "games": [game], "sql_sha256": source_manifest["source_sql_sha256"],
        "zip_sha256": source_manifest["source_zip_sha256"], "policy_source_sha256": source_manifest["baseline_snapshot_sha256"],
    }
    try:
        audit, wire_rows = extract_games(freeze, outgoing, incoming)
        wire_coverage = audit[0]["counts"]
        for role, rows in wire_rows.items():
            for row in rows:
                if not row["eligible"]:
                    exclusions[role + "/" + row["reason"]] += 1
    except (Omit, ValueError) as error:
        # Strict extractor may fail on a whole-game SQL/wire alignment. Ordinary
        # native replay has separate self-checks and remains eligible.
        wanted.clear()
        wire_coverage = {"wire_whole_game_exclusion": str(error)}

    seen_source = set()
    joined = []
    reference_offers = {}
    def visit(gid, idx, state, env, start, policies):
        native_view = env.observe()
        if _ordinary_reason(native_view) is None:
            predicted = policies[native_view.player_id].propose(native_view)
            reference_offers[idx] = asdict(predicted) if predicted else None
        for kind, line, wire, offer, accept in wanted.get(state, []):
            key = (kind, line)
            if key in seen_source:
                raise ValueError("ambiguous SQL state-to-wire join")
            seen_source.add(key)
            convert = lambda seat: (seat - start) % 4
            terms = replace(offer, proposer=convert(offer.proposer), recipient=convert(offer.recipient))
            view = native_view
            reason = None
            if kind == "response":
                if _ordinary_reason(native_view) or terms.proposer != native_view.player_id:
                    reason = "outside_native_proposer_window"
                elif any(n > h for n, h in zip(terms.give, native_view.hand)):
                    reason = "native_proposer_cannot_fund_offer"
                else:
                    # Serialize only our in-memory referee clone; a response probe
                    # cannot create a negotiation in the actual historical prefix.
                    ephemeral = pickle.loads(pickle.dumps(env, protocol=5))
                    view = ephemeral.offer_trade(terms)
            reason = reason or compare(wire, view, start, incoming=kind == "response")
            if reason:
                exclusions[kind + "/" + reason] += 1
            else:
                joined.append((kind, line, idx, state, view, terms, accept))

    capture = io.StringIO()
    result = evaluate(game, record, None, capture=capture, visit=visit,
                      declared_monopolies=declared_monopolies(game, record))
    captures = {r["sql_action"]: r for r in map(json.loads, capture.getvalue().splitlines())}
    acts = {r["event_index"]: r for r in result["actions"]}
    trades = {r["event_index"]: r for r in result["trades"] if r["eligible"]}
    decisions, labels = [], []
    def emit(kind, event_index, idx, before_state, view, observation, label, deployment):
        key = f"{game}:{kind}:{event_index}"
        captures_row = captures[idx]
        decisions.append({"id": key, "game_id": game, "kind": kind,
                          "event_index": event_index, "sql_action": idx, "source_before_state": before_state,
                          "strict_public_prefix": captures_row["strict_public_prefix"],
                          "after_implicit_robber": captures_row["after_implicit_robber"],
                          "deployment_window": deployment, "observation": observation})
        labels.append({"id": key, "game_id": game, "kind": kind, "event_index": event_index, **label})
        assert view.player_id == view.context.actor and view.legal_actions
    for idx, line in captures.items():
        v = view_from_dict(line["observation"])
        a = acts.get(idx)
        trade = trades.get(idx)
        human = exact_action(a, v)
        reference_action = exact_action({"human": a["planner"]}, v) if a else None
        if trade is None:
            deal = None
            positive = None
        else:
            offer = trade["human_deal"]
            positive = bool(trade["next_completed_domestic"])
            deal = (asdict(TradeOffer(f"executed-{idx}", v.player_id, offer["partner"],
                                     tuple(offer["give"]), tuple(offer["receive"]))) if positive else None)
        if human is None and trade is None:
            # Keep pre-label states for auditing but never present an unsupported
            # transition as a verified action or implicit no-trade observation.
            phase = None
        else:
            phase = a["phase"] if a else "normal"
        emit("ordinary", idx, idx, line["before_state"], v, line["observation"],
             {"phase": phase, "human_action": human, "planner_action": reference_action,
              "reference_offer": reference_offers.get(idx), "next_offer": deal, "next_completed_domestic": positive,
              "human_action_kind": a["human"]["kind"] if a else (trade["human_action_kind"] if trade else None),
              "target_evidence": a["target_evidence"] if a else None},
             trade["deployment_window"] if trade is not None else None)
    for kind, line, idx, state, view, terms, accept in joined:
        c = captures[idx]
        if state > result["last_validated_sql_state"] or c["after_implicit_robber"]:
            exclusions[kind + "/outside_validated_source_prestate"] += 1
            continue
        trade = trades.get(idx)
        if kind == "proposal" and trade is None:
            exclusions[kind + "/ineligible_native_decision_context"] += 1
            continue
        value = ({"human_offer": asdict(terms), "reference_offer": reference_offers.get(idx)}
                 if kind == "proposal" else {"human_accept": accept})
        emit(kind, line, idx, state, view, observation_to_dict(view), value,
             trade["deployment_window"] if kind == "proposal" else None)
    for requests in wanted.values():
        for kind, line, *_ in requests:
            if (kind, line) not in seen_source:
                exclusions[kind + "/outside_native_prefix"] += 1
    order = lambda r: (r["game_id"], r["kind"], r["event_index"])
    decisions.sort(key=order)
    labels.sort(key=order)
    assert [d["id"] for d in decisions] == [r["id"] for r in labels]
    assert len({r["id"] for r in labels}) == len(labels)
    stats = {"game_id": game, "board_sha256": result["layout_id"], "split": split,
             "source_starting_seat": result["source_starting_seat"],
             "source_action_count": result["source_action_count"], "last_verified_state": result["last_validated_sql_state"],
             "normalizations": result["normalized"], "native_stop_event": result["stop_index"], "native_stop_reason": result["reason"], "wire_coverage": wire_coverage,
             "rows": dict(Counter(r["kind"] for r in labels)),
             "labelled_native_actions": sum(r.get("human_action") is not None for r in labels),
             "executions": sum(r.get("next_completed_domestic") is True for r in labels),
             "eligible_postroll_decisions": sum(r.get("next_completed_domestic") is not None for r in labels),
             "wire_voluntary_refusals": sum(r.get("human_accept") is False for r in labels),
             "excluded_wire_labels": dict(sorted(exclusions.items()))}
    return decisions, labels, stats


def build_split(name, games, manifest, directory):
    data = load_games(games)
    decisions, labels, games_info = [], [], []
    for game in games:
        d, l, stats = build_game(game, data[game], name, manifest)
        decisions.extend(d)
        labels.extend(l)
        games_info.append(stats)
        print(name, game, stats["rows"], stats["native_stop_reason"], flush=True)
    directory.mkdir(parents=True, exist_ok=True)
    md = write_lines(directory/"decisions.jsonl.gz", decisions)
    ml = write_lines(directory/"labels.jsonl.gz", labels)
    board_ids = [r["board_sha256"] for r in games_info]
    assert len(board_ids) == len(set(board_ids))
    summary = {"split": name, "games": games_info, "rows": len(decisions), "file_sha256": {
        "decisions.jsonl.gz": md, "labels.jsonl.gz": ml}}
    (directory/"manifest.json").write_text(json.dumps(summary, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--partition", choices=["development", "holdout"], required=True)
    parser.add_argument("--output-dir", type=Path, default=DATA)
    args = parser.parse_args()
    spec = json.loads((DATA/"split.json").read_text())
    assert len(set(spec["development"] + spec["development_fixture_only"] + spec["holdout"])) == 13
    build_split(args.partition, spec[args.partition], spec, args.output_dir/args.partition)
