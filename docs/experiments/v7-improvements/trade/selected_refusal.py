"""Suppress only the previously observed refusal retry on one selected peer board."""

import json
from dataclasses import asdict

from analyze import HERE, published_rows
from study import IsolatedFocal, configure
from trace_cases import replay

BOARD, TURN, SEAT = 941360014, 57, 3


def main():
    rows, digest = published_rows()
    row = next(r for r in rows if r["board"] == BOARD)
    assert row["seat"] == SEAT and row["field"] == "peer"
    reference = row["arms"]["after_refusal"]
    first, retry = [o for o in reference["offers"] if o["turn"] == TURN]
    assert first["occasion"] == "first" and first["recipient"] == 1 and not first["accepted"]
    assert retry["occasion"] == "refusal" and retry["recipient"] == 0 and retry["accepted"]
    omitted = []

    class SkipOneRetry(IsolatedFocal):
        def propose(self, view):
            targeted = view.context.turn_number == TURN and self.first_turn == TURN
            proposal = super().propose(view)
            if targeted:
                assert not omitted
                assert self.first_recipient == first["recipient"]
                assert proposal is not None and proposal.offer_id == retry["id"]
                assert proposal.recipient == retry["recipient"] and proposal.proposer == SEAT
                assert (
                    list(proposal.give) == retry["give"]
                    and list(proposal.receive) == retry["receive"]
                )
                omitted.append(asdict(proposal))
                return None
            return proposal

    configure()
    saved = next(
        x
        for x in json.loads((HERE / "case-traces.json").read_bytes())
        if x["board"] == BOARD and x["turn"] == TURN and x["arm"] == "after_refusal"
    )
    branch = replay(row, "after_refusal", TURN, policy_type=SkipOneRetry)
    assert len(omitted) == 1
    assert branch["turn"] == saved["base"]["turn"]
    result = {
        "selected_after_outcomes": True,
        "board": BOARD,
        "focal_seat": SEAT,
        "turn": TURN,
        "field": row["field"],
        "source_journal_sha256": digest,
        "omitted_proposals": omitted,
        "single_window": saved["base"],
        "refusal_retry": saved["alternative"],
        "skip_only_this_retry": branch,
    }
    (HERE / "selected-refusal.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
