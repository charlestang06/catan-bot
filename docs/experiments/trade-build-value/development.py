"""Inspect frozen build-value ranks only on the five previously exposed STAC games."""
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from itertools import zip_longest
from pathlib import Path

import candidate
from colonist_rl.adapters.observation_io import view_from_dict
from forecast import PublicPrefixTracker
from learned_trade import HumanChoiceRanker, offer_key


HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2] / "datasets/stac-decisions-v1/development"
MODES = ("learned", "prior", "terms", "history")


def rows(name):
    digest = json.loads((DATA / "manifest.json").read_text())["file_sha256"][name]
    content = (DATA / name).read_bytes()
    assert hashlib.sha256(content).hexdigest() == digest
    return map(json.loads, gzip.decompress(content).splitlines())


def detail(row):
    offer = row["offer"]
    return {**row, "offer": {"recipient": offer.recipient, "give": offer.give, "receive": offer.receive}}


def inspect():
    counts = Counter()
    examples = {}
    trackers = defaultdict(PublicPrefixTracker)
    native = HumanChoiceRanker.load()
    games = set()
    term_counts = Counter()
    for item, label in zip_longest(rows("decisions.jsonl.gz"), rows("labels.jsonl.gz")):
        assert item["id"] == label["id"]
        if item["kind"] != "ordinary":
            continue
        game = item["game_id"]
        games.add(game)
        assert game in {f"s2-league5-game{i}" for i in range(1, 6)}
        view = view_from_dict(item["observation"])
        tracker = trackers[game, view.player_id]
        tracker.observe(view)
        if not item["deployment_window"]:
            continue
        counts["first_windows"] += 1
        if label["reference_offer"] is not None:
            counts["protected_proposals"] += 1
            continue
        rankings = {mode: candidate.ranked_offers(view, mode, tracker=tracker) for mode in MODES}
        options = {offer_key(row["offer"]) for row in rankings["learned"]}
        assert all({offer_key(row["offer"]) for row in ranking} == options for ranking in rankings.values())
        expected = native.fallback(view)
        if not options:
            assert expected is None
            continue
        assert offer_key(expected) == offer_key(rankings["learned"][0]["offer"])
        counts["nonempty_fallback_menus"] += 1
        term_counts[len({(give, get) for _, give, get in options})] += 1
        full = rankings["history"][0]
        if tracker.prefix(view) is not None:
            counts["complete_history_among_nonempty"] += 1
        # Compare the entire partner ordering within each set of identical resource terms.
        for ranking in rankings.values():
            for give, get in {(g, r) for _, g, r in options}:
                def ordered(rs):
                    return [row["offer"].recipient for row in rs
                            if (row["offer"].give, row["offer"].receive) == (give, get)]
                assert ordered(ranking) == ordered(rankings["learned"])
        for mode in MODES[:-1]:
            comparator = rankings[mode][0]
            if offer_key(comparator["offer"]) == offer_key(full["offer"]):
                continue
            counts[f"history_different_from_{mode}"] += 1
            if mode not in examples:
                examples[mode] = {
                    "id": item["id"], "seat": view.player_id, "hand": view.hand,
                    "prefix": tracker.prefix(view), "safe_menu": len(options),
                    "history_top": detail(full), "comparator_top": detail(comparator),
                }
    assert len(games) == 5 and counts["first_windows"] == 329 and counts["protected_proposals"] == 54
    return {
        "development_games": sorted(games),
        "state_counts": counts,
        "number_of_distinct_safe_prices_per_nonempty_fallback": dict(sorted(term_counts.items())),
        "first_changed_rank_per_reference": examples,
        "scope": "Fallback rankings after incumbent abstention, before the final own-win veto. "
                 "The five historic development games supply deterministic sanity checks only.",
        "candidate_sha256": hashlib.sha256((HERE / "candidate.py").read_bytes()).hexdigest(),
    }


if __name__ == "__main__":
    (HERE / "candidate-development.json").write_text(json.dumps(inspect(), indent=2) + "\n")
