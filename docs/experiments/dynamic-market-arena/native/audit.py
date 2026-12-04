"""Audit a completed JSettlers process and export its public journal."""

import argparse
import gzip
import hashlib
import json
import re
from collections import Counter
from pathlib import Path


def checked(condition, message):
    if not condition:
        raise ValueError(message)


def report(journal, transcript, source):
    rows = [json.loads(line) for line in journal.splitlines()]
    kinds = Counter(row["type"] for row in rows)
    first, last = rows[0], rows[-1]
    checked(first["type"] == "start" and kinds["start"] == 1, "missing unique game start")
    checked(last["type"] == "finish" and kinds["finish"] == 1, "missing official native finish")
    checked(first["occupied"] == first["robots"] == [True] * 4, "expected four robot seats")
    checked(first["practice_opponent"] == "v9-dynamic", "wrong practice opponent")
    checked(
        0 <= last["winner"] < 4 and last["scores"][last["winner"]] >= first["target"],
        "winner did not reach native victory target",
    )
    log = transcript.decode()
    seats = re.findall(
        r"^Catan Practice seat=(\d+) policy=DesktopMarketPolicy "
        r"model=public-planner-v9\+purchase-market-v1$",
        log,
        re.MULTILINE,
    )
    checked(sorted(seats) == list("0123"), "expected exactly one live dynamic worker per seat")
    checked("fell back" not in log.lower() and "Traceback" not in log, "worker failure")
    checked("All Robot-only games have finished" in log, "native server did not finish")
    offers, settlements, widths, prices = Counter(), Counter(), Counter(), Counter()
    purchases = 0
    pending = {}
    turn_actions = {}
    for row in rows:
        kind = row["type"]
        if kind not in {"offer", "trade", "build", "buy_dev"}:
            continue
        checked(row["seat"] in range(4), "invalid native seat")
        key = (row["turn"], row["seat"])
        turn_actions.setdefault(key, []).append(
            {
                field: row[field]
                for field in ("type", "to", "give", "get", "partner", "piece")
                if field in row
            }
        )
        if kind == "offer":
            to = row["to"]
            give, get = row["give"], row["get"]
            checked(
                row["seat"] == row["active"]
                and len(to) == 4
                and not to[row["seat"]]
                and any(to)
                and len(give) == len(get) == 5
                and 1 <= sum(give) <= 2
                and 1 <= sum(get) <= 2
                and all(g >= 0 and r >= 0 and not (g and r) for g, r in zip(give, get)),
                "invalid published offer",
            )
            offers[key] += 1
            widths[sum(to)] += 1
            prices[f"{sum(give)}:{sum(get)}"] += 1
            pending[key] = row
        elif kind == "trade":
            quote = pending.pop(key, None)
            checked(
                quote
                and row["seat"] == row["active"]
                and row["partner"] in range(4)
                and quote["to"][row["partner"]]
                and (quote["give"], quote["get"]) == (row["give"], row["get"]),
                "server settlement did not match an open quoted price and recipient",
            )
            settlements[key] += 1
        elif row["seat"] == row["active"] and settlements[key]:
            purchases += 1
    checked(max(offers.values(), default=0) <= 3, "native per-turn budget exceeded")
    first_multi = next((key for key in settlements if settlements[key] > 1), None)
    return {
        "deployment_check": "one native four-robot classic Practice game",
        "source": source,
        "journal_sha256": hashlib.sha256(journal).hexdigest(),
        "transcript_sha256": hashlib.sha256(transcript).hexdigest(),
        "model_by_native_seat": ["public-planner-v9+purchase-market-v1"] * 4,
        "fallbacks": 0,
        "turns": last["turn"],
        "target": first["target"],
        "winner_native_seat": last["winner"],
        "final_scores": last["scores"],
        "public_events": dict(sorted(kinds.items())),
        "offers_by_audience_size": dict(sorted(widths.items())),
        "offers_by_cards_given_and_requested": dict(sorted(prices.items())),
        "turns_with_multiple_offers": sum(n > 1 for n in offers.values()),
        "most_offers_in_a_turn": max(offers.values(), default=0),
        "turns_with_multiple_completed_trades": sum(n > 1 for n in settlements.values()),
        "most_completed_trades_in_a_turn": max(settlements.values(), default=0),
        "builds_or_development_purchases_later_in_same_turn_as_trade": purchases,
        "first_multiple_settlement_turn": {
            "turn": first_multi[0],
            "proposer_native_seat": first_multi[1],
            "public_offers_deals_and_purchases": turn_actions[first_multi],
        }
        if first_multi
        else None,
    }


def summarize(run, publish):
    (path,) = (run / "replays").glob("practice-*.jsonl")
    journal = path.read_bytes()
    # Remove the machine-specific path while retaining every server and robot message.
    transcript = re.sub(
        rb"^Practice public replay: [^\r\n]*",
        b"Practice public replay: public-replay.jsonl",
        (run / "server.log").read_bytes(),
        flags=re.MULTILINE,
    )
    result = report(journal, transcript, json.loads((run / "source.json").read_text()))
    publish.mkdir(parents=True, exist_ok=True)
    (publish / "public-replay.jsonl.gz").write_bytes(gzip.compress(journal, mtime=0))
    (publish / "server.log.gz").write_bytes(gzip.compress(transcript, mtime=0))
    (publish / "receipt.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("publish", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.run, args.publish), indent=2))
