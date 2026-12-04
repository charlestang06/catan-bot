"""Audit the final archive independently and count focal trade sequences from their receipts."""

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from fractions import Fraction
from math import isclose
from pathlib import Path

import numpy as np

RESOURCES = ("wood", "brick", "sheep", "wheat", "ore")
ARMS = ("stock", "dynamic")
BOARD_START = 497620000
BOARDS = 512


def require(condition, message):
    if not condition:
        raise ValueError(message)


def basket(vector):
    return {name: n for name, n in zip(RESOURCES, vector, strict=True) if n}


def binomial_test(gains, losses):
    """Exact probability from the unbiased coin's adjacent probability recurrence."""
    n = gains + losses
    mass = Fraction(1, 2**n)
    tail = mass
    for k in range(1, min(gains, losses) + 1):
        mass *= Fraction(n + 1 - k, k)
        tail += mass
    return float(min(1, 2 * tail))


def tally(column, replies, paid):
    column["quotes"] += 1
    column["replies"] += len(replies)
    column["willing_replies"] += sum(w for _, w in replies)
    column["settlements"] += paid is not None


class Receipts:
    def __init__(self):
        empty = Counter(quotes=0, replies=0, willing_replies=0, settlements=0)
        self.audience = {str(n): empty.copy() for n in (1, 2, 3)}
        self.baskets = {f"{a}_for_{b}": empty.copy() for a in (1, 2) for b in (1, 2)}
        self.request_mix = {
            kind: empty.copy()
            for kind in ("single_card", "two_of_one_resource", "two_distinct_resources")
        }
        self.confirmations = Counter(
            all_quotes=0,
            multi_recipient_quotes=0,
            quotes_with_multiple_willing=0,
            settled_with_multiple_willing=0,
            selected_after_first_willing=0,
        )
        self.turns = Counter()
        self.proposals_and_deals = defaultdict(Counter)
        self.incoming = Counter()
        self.example = None
        self.example_rank = (4,)

    def record(self, row):
        focal = row["focal"]
        own_turns = defaultdict(list)
        incoming_deals = Counter()
        for entry in row["quote_journal"]:
            turn, proposer, _, seats, give, get, replies, paid, _ = entry
            if paid == focal:
                incoming_deals[turn] += 1
            if proposer != focal:
                continue
            own_turns[turn].append(entry)
            tally(self.audience[str(len(seats))], replies, paid)
            tally(self.baskets[f"{sum(give)}_for_{sum(get)}"], replies, paid)
            if sum(get) == 1:
                shape = "single_card"
            else:
                shape = "two_of_one_resource" if max(get) == 2 else "two_distinct_resources"
            tally(self.request_mix[shape], replies, paid)
            if row["profile"] == "proposer_selects":
                yes = [s for s, willing in replies if willing]
                require(len(replies) == len(seats), "missing confirmation reply")
                self.confirmations["all_quotes"] += 1
                self.confirmations["multi_recipient_quotes"] += len(seats) > 1
                if len(yes) >= 2:
                    self.confirmations["quotes_with_multiple_willing"] += 1
                    self.confirmations["settled_with_multiple_willing"] += paid is not None
                    self.confirmations["selected_after_first_willing"] += paid not in (None, yes[0])
        self.incoming["settlements"] += sum(incoming_deals.values())
        self.incoming["turns_accepting_at_least_two_settled_deals"] += sum(
            n >= 2 for n in incoming_deals.values()
        )
        for turn, entries in own_turns.items():
            self._turn(row, turn, entries)

    def _turn(self, row, turn, entries):
        partners = [entry[7] for entry in entries if entry[7] is not None]
        invitations = len(entries)
        count = len(partners)
        self.proposals_and_deals[str(invitations)][str(count)] += 1
        self.turns["turns_with_any_quote"] += 1
        self.turns["turns_with_repeat_quotes"] += invitations >= 2
        self.turns["turns_with_multiple_settlements"] += count >= 2
        self.turns["turns_settling_with_two_or_more_distinct_partners"] += len(set(partners)) >= 2
        self.turns["turns_with_three_settlements"] += count == 3
        self.turns["turns_with_multi_partner_replies_to_one_quote"] += any(
            sum(w for _, w in e[6]) >= 2 for e in entries
        )
        if invitations < 2:
            return
        # A reproducible illustration of a mechanism, selected without observing game outcomes.
        tier = 1 if len(set(partners)) >= 2 else 2 if count >= 2 else 3
        rank = (tier, row["board_seed"], turn)
        if rank < self.example_rank:
            self.example_rank = rank
            self.example = {
                "board_seed": row["board_seed"],
                "field": row["field"],
                "profile": row["profile"],
                "turn": turn,
                "focal_seat": row["focal"],
                "quotes": [
                    {
                        "ordinal": ordinal,
                        "invited": seats,
                        "focal_offers": basket(give),
                        "focal_asks": basket(get),
                        "replies_in_order": [
                            {"seat": s, "willing": willing} for s, willing in replies
                        ],
                        "settled_with": paid,
                        "newly_legal_purchase_kinds_immediately_after_settlement": unlocked,
                    }
                    for _, _, ordinal, seats, give, get, replies, paid, unlocked in entries
                ],
            }

    def report(self):
        return {
            "audience_size": self.audience,
            "basket_card_counts_offered_for_requested": self.baskets,
            "requested_card_composition": self.request_mix,
            "proposer_selection": self.confirmations,
            "focal_proposer_turns": self.turns,
            "turns_by_number_of_quotes_then_settlements": self.proposals_and_deals,
            "focal_as_recipient": self.incoming,
        }


def matched_win_interval(pairs, bootstrap_seed, replicates):
    """Compute the same interval by summing the per-stratum win differences directly."""
    strata = defaultdict(list)
    for left, right in pairs:
        seat = left["focal"]
        key = left["field"], seat, left["profile"]
        strata[key].append(int(right["winner"] == seat) - int(left["winner"] == seat))
    rng = np.random.default_rng(bootstrap_seed)
    samples = np.zeros(replicates, dtype=int)
    for differences in strata.values():
        n = len(differences)
        samples += rng.multinomial(n, np.full(n, 1 / n), size=replicates) @ differences
    return np.quantile(samples / len(pairs), (0.025, 0.975))


def audit_scores(groups, score):
    for name, pairs in groups.items():
        report = score["overall"] if name == "overall" else score[name[0]][name[1]]
        result = Counter()
        for a, b in pairs:
            seat = a["focal"]
            for row in (a, b):
                arm = row["arm"]
                result[arm, "win"] += row["winner"] == seat
                result[arm, "points"] += row["points"][seat]
                for metric, amount in row["seats"][seat].items():
                    result[arm, metric] += amount
                result[arm, "censored"] += row["censored"]
            if a["winner"] is not None and b["winner"] is not None:
                result["gains"] += a["winner"] != seat and b["winner"] == seat
                result["losses"] += a["winner"] == seat and b["winner"] != seat
        require(report["pairs"] == len(pairs), f"pair count mismatch for {name}")
        require(report["matched_gains"] == result["gains"], f"paired gains mismatch for {name}")
        require(report["matched_losses"] == result["losses"], f"paired losses mismatch for {name}")
        for arm in ARMS:
            require(result[arm, "censored"] == report[arm + "_censored"], "censor count mismatch")
        require(
            isclose(
                binomial_test(result["gains"], result["losses"]),
                report["exact_two_sided_p_on_resolved_pairs"],
            ),
            f"exact sign test differs for {name}",
        )
        for metric, values in report["metrics"].items():
            for arm in ARMS:
                require(result[arm, metric] == values[arm + "_total"], f"{arm}/{metric} total")
                require(
                    isclose(result[arm, metric] / len(pairs), values[arm + "_per_game"]), "mean"
                )
            delta = (result["dynamic", metric] - result["stock", metric]) / len(pairs)
            require(
                isclose(delta, values["difference_per_game"]), f"paired difference for {metric}"
            )
        interval = matched_win_interval(
            pairs, score["bootstrap_seed"], score["bootstrap_resamples"]
        )
        require(
            np.allclose(interval, report["metrics"]["win"]["paired_95"]), f"interval for {name}"
        )


def analyze(archive, scores):
    require(scores["boards"] == BOARDS and scores["board_start"] == BOARD_START, "incomplete run")
    groups = defaultdict(list)
    receipts = {arm: Receipts() for arm in ARMS}
    common_turns = 0
    physical_boards = set()
    with gzip.open(archive, "rt") as stream:
        for i in range(BOARDS):
            pair = []
            for arm in ARMS:
                row = json.loads(next(stream))
                require(
                    (row["arm"], row["index"], row["board_seed"]) == (arm, i, BOARD_START + i),
                    "unscheduled row or out-of-order archive",
                )
                receipts[arm].record(row)
                pair.append(row)
            a, b = pair
            for key in (
                "focal",
                "field",
                "profile",
                "chance_seed",
                "initial_board_sha256",
                "initial_deck_sha256",
            ):
                require(a[key] == b[key], f"pair mismatch in {key}")
            require(a["initial_board_sha256"] not in physical_boards, "duplicate physical board")
            physical_boards.add(a["initial_board_sha256"])
            left_rolls, right_rolls = dict(a["rolls"]), dict(b["rolls"])
            common = left_rolls.keys() & right_rolls.keys()
            require(
                common and all(left_rolls[t] == right_rolls[t] for t in common), "mismatched dice"
            )
            common_turns += len(common)
            groups["overall"].append(pair)
            for key in ("field", "profile"):
                groups[key, a[key]].append(pair)
        require(next(stream, None) is None, "extra rows")
    require(scores["matching_dice_on_common_turns"] == common_turns, "wrong matched dice count")
    require(len(groups) == 7, "missing field or settlement profile")
    audit_scores(groups, scores)
    with archive.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return {
        "archive_sha256": digest,
        "checked_score_groups": len(groups),
        "checked_board_pairs": BOARDS,
        "checked_common_dice_turns": common_turns,
        "focal_by_arm": {arm: r.report() for arm, r in receipts.items()},
        "example_selection": (
            "Earliest board and turn with at least two settled focal quotes with distinct partners. "
            "Fallback priority is multiple settlements, then multiple submissions."
        ),
        "dynamic_focal_turn_example": receipts["dynamic"].example,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--scores", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = analyze(args.archive, json.loads(args.scores.read_text()))
    args.output.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
