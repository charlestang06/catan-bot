"""Compare archived V13 decisions with the experimental V13.1 refinements.

Run from the checkout with
  python -m tools.audit_v13_1_replays runs/colonist-replays/*.review.json
Supply .jsonl[.gz] archives or their adjacent .review.json files. Use
--details changes.jsonl to save the changed decisions and their view versions.
No browser, policy package, search worker or model service is needed.
"""

import argparse
import hashlib
import inspect
import json
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from catan_bot.adapters.colonist.archive import records
from catan_bot.adapters.observation_io import view_from_dict
from catan_bot.contracts import Action
from catan_bot.dynamic_market import QuoteRequest, TurnLedger
from catan_bot.v13_1.opening import choose_opening
from catan_bot.v13_1.play import choose_play, urgent_road, urgent_settlement
from catan_bot.v13_1.trading import select_quote

LIMITS = [
    "Decision-local comparisons on original observations. Changed positions are not simulated.",
    (
        "Offer audiences assume all eligible seats. Only visible original submissions inform history. "
        "Unlogged declines, worker restarts, hidden hands, timing and alternative responses are unknown."
    ),
    (
        "A suppressed invitation has no known follow-up action. Urgent roads before quoting are "
        "tested only on saved offers. This is neither acceptance nor win-rate evidence."
    ),
    "The overnight games informed the offer prior, so these are development diagnostics.",
]


def _price(action):
    return f"{sum(action.give)}:{sum(action.receive)}"


def _compare(view, native, ledger):
    if view.context.kind.startswith("BUILD_INITIAL_"):
        return "opening", choose_opening(view, native)
    if native.kind == "OFFER_TRADE":
        # The browser appends this synthetic action after propose_quote.
        view = replace(
            view, legal_actions=tuple(a for a in view.legal_actions if a.kind != "OFFER_TRADE")
        )
        if (site := urgent_settlement(view)) is not None:
            return "urgent_settlement", site
        if (road := urgent_road(view)) is not None:
            return "urgent_road", road
        quote = QuoteRequest(view.context.eligible_partners, native.give, native.receive)
        selected = select_quote(view, ledger.history_for(view), quote)
        if selected is None:
            return "offer", None
        return "offer", replace(native, give=selected.give, receive=selected.receive)
    return "play", choose_play(view, native)


def audit(timeline, counts, details=None):
    """Pair the policy menu and selection by worker and revision, in log order."""
    header = next(timeline)
    worker = menu = posted = None
    proven = set()
    for row in timeline:
        kind = row["kind"]
        if kind == "worker":
            worker = row["worker"] if row["policy"] == "v13" else None
            menu = posted = None
            proven.clear()
            ledger = TurnLedger()
            continue
        if worker is None or row.get("worker") != worker:
            continue
        if kind == "policy_observation":
            menu = row["observation"]
        elif kind == "proven_finish":
            proven.add(row["version"])
        elif kind == "execution" and posted is not None:
            view, offer = posted
            if (
                row["version"] == view.context.version
                and Action(**row["action"]) == offer
                and any(e.startswith("visible offer ") for e in row["evidence"])
            ):
                ledger.submitted(
                    view, QuoteRequest(view.context.eligible_partners, offer.give, offer.receive)
                )
                counts["verified_posts"] += 1
                posted = None
        elif kind == "policy_selected":
            encoded, menu = menu, None
            if encoded is None or row["version"] != encoded["observation"]["context"]["version"]:
                counts["unmatched"] += 1
                continue
            if not row["action"]:
                continue
            view = view_from_dict(encoded)
            ctx = view.context
            native = Action(**row["action"])
            if ctx.kind not in ("BUILD_INITIAL_ROAD", "BUILD_INITIAL_SETTLEMENT") and not (
                ctx.kind == "PLAY_TURN"
                and ctx.actor == ctx.turn_owner == view.player_id
                and ctx.has_rolled
                and not ctx.free_roads
                and not ctx.discard_remaining
                and ctx.offer is None
                and native.kind != "FINALIZE_TRADE"
            ):
                continue
            if row["version"] in proven:
                counts["protected_finish"] += 1
                continue
            if native not in view.legal_actions:
                counts["outside_menu"] += 1
                continue
            if native.kind == "OFFER_TRADE":
                posted = view, native
                counts[f"original_{_price(native)}"] += 1
            route, selected = _compare(view, native, ledger)
            group = "offer" if native.kind == "OFFER_TRADE" else route
            counts[f"{group}_compared"] += 1
            if selected is not None and selected.kind == "OFFER_TRADE":
                counts[f"proposed_{_price(selected)}"] += 1
            elif selected is not None and selected not in view.legal_actions:
                raise ValueError(f"outside archived menu at {header['url']} version {ctx.version}")
            if selected == native:
                continue
            counts[f"{group}_changed"] += 1
            result = selected.kind if selected else "SUPPRESS_OFFER"
            counts[f"{route}:{native.kind}->{result}"] += 1
            if details is not None:
                details.write(
                    json.dumps(
                        {
                            "schema": 1,
                            "url": header["url"],
                            "worker": worker,
                            "version": ctx.version,
                            "turn": ctx.turn_number,
                            "route": route,
                            "native": asdict(native),
                            "candidate": asdict(selected) if selected else None,
                        },
                        sort_keys=True,
                    )
                    + "\n"
                )


def _archive(path):
    if path.name.endswith(".review.json"):
        path = path.with_name(path.name.removesuffix(".review.json") + ".jsonl.gz")
    return path.resolve()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replays", type=Path, nargs="+")
    parser.add_argument("--details", type=Path)
    args = parser.parse_args()
    counts = Counter()
    sources = []
    modules = [
        Path(__file__),
        *(Path(inspect.getfile(f)) for f in (choose_opening, choose_play, select_quote)),
    ]
    fingerprints = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in modules}
    paths = sorted({_archive(path) for path in args.replays})
    details = args.details.open("x") if args.details else None
    try:
        for path in paths:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            sources.append({"name": path.name, "sha256": digest})
            audit(records(path), counts, details)
    finally:
        if details:
            details.close()
    print(
        json.dumps(
            {
                "schema": 1,
                "sources": fingerprints,
                "archives": sources,
                "counts": counts,
                "limits": LIMITS,
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
