"""Print a descriptive replay audit. Run with Python 3.11+ and redirect stdout to human-audit.json."""

import gzip
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
D1 = Path("docs/experiments/tournament-replays-2026-12-02")
STAC = Path("datasets/stac-gameplay-v1")
D1_REPLAY = D1 / "data/champs-s35-d1.jsonl.gz"
INPUTS = (
    D1_REPLAY,
    *(STAC / f"{name}.jsonl.gz" for name in ("games", "wire-trades", "actions", "public-states")),
)
sys.path.insert(0, str(ROOT / D1 / "report/elite-analysis"))
from events import RESOURCES, _setup_boundary


def read(path):
    with gzip.open(ROOT / path, "rt") as source:
        return [json.loads(line) for line in source]


def ordered_turns(game):
    events = game["events"]
    start = _setup_boundary(events)
    assert start is not None and game["sliderAtEnd"] == game["sliderMax"]
    owner = turn = 1
    for index in range(start, len(events)):
        event = events[index]
        if event[0] in ("roll", "end"):
            assert event[1] == owner
        if event[0] == "end" or index == len(events) - 1:
            yield turn, owner, events[start : index + 1]
            turn += 1
            owner = owner % 4 + 1
            start = index + 1


def domestic_deal(event, owner):
    if event[0] != "trade" or event[2] == "bank":
        return None
    _, actor, other, give, receive = event
    assert actor != other and owner in (actor, other)
    assert give and receive and set(give + receive) <= RESOURCES
    if other == owner:
        other, give, receive = actor, receive, give
    return other, tuple(sorted(give)), tuple(sorted(receive))


def fits(terms, paid, asked):
    _, give, receive = terms
    return len(give) <= paid and len(receive) <= asked and set(give).isdisjoint(receive)


def tournament():
    catalog, *games = read(D1_REPLAY)
    game_ids = {g["id"] for g in games}
    assert game_ids == {g["id"] for g in catalog["games"]} and len(game_ids) == len(games)
    count = Counter()
    capped = defaultdict(Counter)
    basket = Counter()
    deals_per_turn = Counter()
    multi_games = set()
    example = None
    for game in games:
        count["explicit_offer_or_reply_markers"] += game["explicitOfferRows"]
        for number, owner, events in ordered_turns(game):
            count["post_setup_turn_segments"] += 1
            deals = []
            previous = None
            reverse_pairs = 0
            for index, event in enumerate(events):
                terms = domestic_deal(event, owner)
                if terms:
                    other, give, receive = terms
                    deals.append((index, terms))
                    basket[f"{len(give)}_for_{len(receive)}"] += 1
                    if previous == (other, receive, give):
                        reverse_pairs += 1
                        previous = None  # Exclude this disjoint adjacent pair only.
                        continue
                previous = terms  # An intervening event breaks adjacency.
            n = len(deals)
            deals_per_turn[n] += 1
            count["completed_domestic_deals"] += n
            if not n:
                continue
            count["turns_with_domestic_deals"] += 1
            count["turns_with_both_domestic_and_bank_deals"] += any(
                event[:1] == ["trade"] and event[2] == "bank" for event in events
            )
            count["adjacent_exact_reverse_pairs"] += reverse_pairs
            count["turns_with_multiple_deals_after_removing_reverse_pairs"] += (
                n - reverse_pairs * 2 >= 2
            )
            count["deals_fitting_stock_basket"] += sum(fits(t, 2, 1) for i, t in deals)
            for paid, asked in ((2, 1), (2, 2), (4, 4)):
                if all(fits(t, paid, asked) for i, t in deals):
                    row = capped[f"give_up_to_{paid}_receive_up_to_{asked}"]
                    for budget in (1, 2, 3):
                        row[str(budget)] += n <= budget
                    row["unbounded"] += 1
            if n < 2:
                continue
            multi_games.add(game["id"])
            count["turns_with_multiple_domestic_deals"] += 1
            multiple_partners = len({t[0] for i, t in deals}) >= 2
            count["multiple_deal_turns_with_multiple_partners"] += multiple_partners
            subsequent = events[deals[1][0] + 1 :]
            built_city = ["build", owner, "city"] in subsequent
            count["multiple_deal_turns_with_later_city"] += built_city
            count["multiple_deal_turns_with_later_build_or_card_purchase"] += any(
                event[0] in ("buy_dev", "build") and event[1] == owner for event in subsequent
            )
            first_index, first_terms = deals[0]
            second_index, second_terms = deals[1]
            if (
                example is None
                and first_terms[0] != second_terms[0]
                and second_index == first_index + 1
                and subsequent[:1] == [["build", owner, "city"]]
            ):
                example = {
                    "game_id": game["id"],
                    "post_setup_turn_one_based": number,
                    "active_seat": owner,
                    "turn_events": events,
                }

    return {
        "games": len(games),
        "games_with_multiple_domestic_deals_on_one_turn": len(multi_games),
        **count,
        "completed_domestic_deals_per_turn": dict(sorted(deals_per_turn.items())),
        "domestic_baskets_oriented_to_turn_owner": basket,
        "whole_trade_turn_coverage": capped,
        "coverage_definition": (
            "Among all turns with a completed domestic deal, count turns where every observed deal "
            "fits the per-turn submission budget and term sizes shown. Assume the active seat sends "
            "all offers, every submission succeeds, and baskets are nonempty and disjoint. Actual "
            "submission counts, original proposers and broadcasts are unavailable."
        ),
        "sequence_definition": (
            "A post-setup turn ends at its end marker or the end of the recording, including a "
            "terminal segment with no roll. Later builds or card purchases occur strictly after "
            "the second domestic deal in the same turn. A build can include a free road. The "
            "reverse-pair sensitivity discards nonoverlapping consecutive event pairs with the "
            "same partner exchanging exactly the inverse multisets; no claim of intent."
        ),
        "example_two_consecutive_partner_trades_immediately_before_city": example,
    }


def stac():
    games = {r["game_id"]: r for r in read(STAC / "games.jsonl.gz")}
    wire = read(STAC / "wire-trades.jsonl.gz")
    original = {}
    echos = Counter()
    for msg in wire:
        if msg["message"] != "SOCMakeOffer":
            continue
        g = msg["game_id"]
        earlier = msg["confirmed_offer_echo_of"]
        if earlier is None:
            original[g, msg["wire_line"]] = msg
        else:
            source = original[g, earlier]
            assert earlier < msg["wire_line"]
            assert all(source[k] == msg[k] for k in ("proposer", "recipients", "give", "receive"))
            echos[g] += 1

    # The exporter attaches a prior state only inside a matched wire/SQL turn.
    turn_for_state = {}
    current = {}
    for action in sorted(
        read(STAC / "actions.jsonl.gz"), key=lambda a: (a["game_id"], a["action_id"])
    ):
        gid = action["game_id"]
        if action["kind"] == "turn_boundary":
            current[gid] = action["action_id"]
        if gid in current:
            key = (gid, action["after_state_id"])
            assert key not in turn_for_state
            turn_for_state[key] = current[gid]
    owners = {
        (s["game_id"], s["state_id"]): s["source_current_seat"]
        for s in read(STAC / "public-states.jsonl.gz")
    }

    result = {}
    for scope in ("all_seat_counts", "four_seats"):
        grouped = defaultdict(list)
        audience = Counter()
        with_offers = set()
        aligned = active = 0
        linked = {
            g
            for g, row in games.items()
            if row["wire_archive_id"] and (scope == "all_seat_counts" or len(row["seats"]) == 4)
        }
        for msg in original.values():
            g = msg["game_id"]
            if g not in linked:
                continue
            with_offers.add(g)
            recipients = set(msg["recipients"])
            assert recipients and recipients <= set(games[g]["seats"]) - {msg["proposer"]}
            assert len(recipients) == len(msg["recipients"])
            audience[len(recipients)] += 1
            anchor = (g, msg["prior_sql_anchor"])
            if anchor in turn_for_state:
                aligned += 1
                if msg["proposer"] == owners[anchor]:
                    grouped[g, turn_for_state[anchor]].append(recipients)
                    active += 1
        result[scope] = {
            "wire_linked_games": len(linked),
            "games_with_offers": len(with_offers),
            "confirmed_offer_echoes_removed": sum(echos[g] for g in linked),
            "offers_after_echo_removal": sum(audience.values()),
            "offers_by_recipient_count": audience,
            "turn_aligned_offers": aligned,
            "turn_aligned_offers_by_active_seat": active,
            "turns_with_aligned_active_seat_offers": len(grouped),
            "aligned_active_offers_per_offer_turn": dict(
                sorted(Counter(map(len, grouped.values())).items())
            ),
            "multiple_active_offer_turns": sum(len(group) >= 2 for group in grouped.values()),
            "multiple_active_offer_turns_addressing_distinct_seats": sum(
                len(group) >= 2 and len(set.union(*group)) >= 2 for group in grouped.values()
            ),
        }
    result["definitions"] = (
        "Offers are wire SOCMakeOffer records after removal of confirmed server echoes. "
        "Audience is the explicit recipient mask. Per-turn grouping uses only the earlier SQL "
        "anchor exported for messages in an aligned source turn, grouping by the SQL turn boundary "
        "and game. Unaligned offers contribute to audience counts only. No inference from silence "
        "or clears and no coverage of negotiation that occurred only in conversation."
    )
    return result


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "inputs_sha256": {
                    str(p): hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in INPUTS
                },
                "tournament": tournament(),
                "stac_wire": stac(),
            },
            indent=2,
            sort_keys=True,
        )
    )
