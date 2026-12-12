"""Trace V13 or V13.1 posted prices from visible offers to verified exchanges.

From the checkout, pass ranked .jsonl.gz or corresponding .review.json files.
  python -m tools.audit_ranked_offers runs/colonist-replays/*.review.json
Use --details offers.jsonl to save each post and its observed stages. Supply
only ranked games to measure ranked behavior. The logs do not certify mode.
"""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from catan_bot.adapters.colonist.archive import records
from catan_bot.adapters.colonist.canvas_counter import TAKE_COUNTER
from catan_bot.adapters.colonist.open_seat import cards


def _same_terms(offer, action):
    return offer["give"] == action["give"] and offer["receive"] == action["receive"]


def posts(timeline, *, policy="v13"):
    """Count each invitation once, including retries of the partner decision."""
    header = next(timeline)
    worker = post = None
    for row in timeline:
        kind = row["kind"]
        if kind == "worker":
            if post and post["posted"]:
                yield post
            post = None
            worker = row["worker"] if row["policy"] == policy else None
            continue
        if not worker or row["worker"] != worker:
            continue
        if kind == "policy_selected":
            action = row["action"] or {}
            if action.get("kind") in ("FINALIZE_TRADE", TAKE_COUNTER):
                continue
            if post and post["posted"]:
                yield post
            post = None
            if action.get("kind") == "OFFER_TRADE":
                post = {
                    "url": header["url"],
                    "worker": worker,
                    "policy": policy,
                    "version": row["version"],
                    "give": action["give"],
                    "receive": action["receive"],
                    "row_id": None,
                    "posted": False,
                    "willing": False,
                    "menu": False,
                    "confirm": False,
                    "cancel": False,
                    "sale": False,
                    "revised_sale": False,
                }
                requests = set()
                revisions = {}
            continue
        if post is None:
            continue
        if kind == "visible_ledger":
            ledger = row["ledger"]
            guest = next((p["color"] for p in ledger["players"] if p["guest"]), None)
            for offer in ledger["offers"]:
                if guest is None or offer["proposer"] != guest or not _same_terms(offer, post):
                    continue
                if post["row_id"] is not None and post["row_id"] != offer["row_id"]:
                    continue
                post["row_id"] = offer["row_id"]
                post["posted"] = True
                post["willing"] |= bool(offer["willing"])
        elif post["posted"] and kind == "buyer_menu" and row["quote_id"] == post["row_id"]:
            # A counter uses its own row and the seller's perspective.
            revisions = {offer["offer_id"]: offer for offer in row["counters"]}
        elif post["posted"] and kind == "native_request":
            payload = row["payload"]
            offer = payload.get("state", {}).get("offer") or {}
            if (
                any(move[0] == "confirm" for move in payload.get("legal", ()))
                and offer.get("give") == cards(post["give"])
                and offer.get("get") == cards(post["receive"])
            ):
                requests.add((payload["game_id"], payload["n"]))
                post["menu"] = True
        elif post["menu"] and kind == "native_reply":
            payload = row["payload"]
            action = payload.get("action")
            if (
                (payload.get("game_id"), payload.get("n")) in requests
                and action
                and action[0] in ("confirm", "cancel")
            ):
                post[action[0]] = True
        elif post["posted"] and kind == "execution" and row["status"] == "committed":
            action = row["action"]
            if (
                action["kind"] == "FINALIZE_TRADE"
                and action["offer_id"] == post["row_id"]
                and _same_terms(action, post)
            ):
                post["sale"] = True
            elif action["kind"] == TAKE_COUNTER:
                offer = revisions.get(action["offer_id"])
                if offer and (
                    action["partner"], action["give"], action["receive"]
                ) == (offer["proposer"], offer["receive"], offer["give"]):
                    post["revised_sale"] = True
    if post and post["posted"]:
        yield post


def summarize(invitations, details=None):
    counts = defaultdict(Counter)
    for post in invitations:
        size = f"{sum(post['give'])}:{sum(post['receive'])}"
        for key in ("posted", "willing", "menu", "confirm", "cancel", "sale", "revised_sale"):
            counts[size][key] += int(post[key])
            counts["total"][key] += int(post[key])
        if details:
            details.write(json.dumps(post, sort_keys=True) + "\n")
    return counts


def _archive(path):
    if path.name.endswith(".review.json"):
        path = path.with_name(path.name.removesuffix(".review.json") + ".jsonl.gz")
    return path.resolve()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replays", type=Path, nargs="+")
    parser.add_argument("--policy", choices=("v13", "v13.1"), default="v13")
    parser.add_argument("--details", type=Path)
    args = parser.parse_args()
    paths = sorted({_archive(path) for path in args.replays})
    sources = {}
    for path in paths:
        with path.open("rb") as stream:
            sources[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    invitations = (post for path in paths for post in posts(records(path), policy=args.policy))
    if args.details:
        with args.details.open("x") as details:
            counts = summarize(invitations, details)
    else:
        counts = summarize(invitations)
    print(
        json.dumps(
            {
                "schema": 1,
                "policy": args.policy,
                "archives": sources,
                "offer_counts": counts,
                "definitions": {
                    "price": "cards given by the bot : cards requested",
                    "posted": "matching visible guest offer after V13 selected the price",
                    "willing": "at least one willing partner observed, even briefly",
                    "menu": "at least one native request offered confirm",
                    "confirm": "at least one native confirmation reply",
                    "cancel": "at least one native cancellation reply",
                    "sale": "committed FINALIZE_TRADE on the same row and original terms",
                    "revised_sale": "committed counter matched to the buyer menu by row, partner and terms",
                },
                "limits": [
                    "Missing visible willingness does not establish rejection.",
                    "Counts are per post. A retry may yield both a confirm and a cancel.",
                    "Revised sales require buyer_menu records, which older archives lack.",
                ],
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
