"""Account for every opponent at each development offer, including public exclusions."""

from collections import Counter
import gzip
import json
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer
from colonist_rl.incoming_trade_risk import possible_trade_hands
from colonist_rl.planner.learned_trade import _recipient_can_trade
from colonist_rl.trades import validate_trade_offer
from fit import read, sha

HERE = Path(__file__).resolve().parent


def main():
    rows = []
    totals = {}
    for panel in ("fit", "validation"):
        labels = Counter()
        for b in read(panel):
            for root in b["origins"]:
                view = view_from_dict(root["observation"])
                original, give, receive = root["original"]
                known = {r["recipient"]: r for r in root["rows"]}
                names = {}
                for other in view.players:
                    seat = other.player_id
                    if seat == view.player_id:
                        continue
                    offer = TradeOffer(
                        f"choice-{view.player_id}-{view.context.version}",
                        view.player_id,
                        seat,
                        tuple(give),
                        tuple(receive),
                    )
                    if seat not in view.context.eligible_partners:
                        status = "outside_eligible_partners"
                    elif not validate_trade_offer(offer, view, view.context):
                        status = "illegal_proposal"
                    elif not possible_trade_hands(view, seat, required=offer.receive):
                        status = "no_public_compatible_paying_hand"
                    elif not _recipient_can_trade(view, offer):
                        status = "recipient_finish_guard"
                    elif not known[seat]["can_actually_pay"]:
                        assert not known[seat]["accepted"]
                        status = "unaffordable_decline"
                    elif not known[seat]["accepted"]:
                        status = "voluntary_decline"
                    else:
                        status = "accepted"
                    assert (seat in known) == (
                        status in ("unaffordable_decline", "voluntary_decline", "accepted")
                    )
                    labels[status] += 1
                    names[seat] = status
                assert len(names) == 3
                rows.append(
                    {
                        "panel": panel,
                        "board": b["board"],
                        "seat": view.player_id,
                        "turn": root["turn"],
                        "original": original,
                        "statuses": names,
                    }
                )
        totals[panel] = dict(labels)
    data = b"".join(
        json.dumps(r, sort_keys=True, separators=(",", ":")).encode() + b"\n" for r in rows
    )
    (HERE / "eligibility.jsonl.gz").write_bytes(gzip.compress(data, mtime=0))
    summary = dict(
        counts=totals,
        origins=len(rows),
        source_sha256={p: sha(HERE / (p + ".jsonl.gz")) for p in totals},
        receipt_sha256=sha(HERE / "eligibility.jsonl.gz"),
    )
    (HERE / "eligibility.json").write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n")
    print(totals, flush=True)


if __name__ == "__main__":
    main()
