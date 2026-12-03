import gzip
import json
import unittest
from pathlib import Path

import candidate
import numpy as np
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from learned_trade import HumanChoiceRanker, LearnedFallbackPolicy, offer_key


class BuildValueTest(unittest.TestCase):
    def setUp(self):
        self.value = candidate.BuildValues(
            {candidate.KINDS[0]: candidate.ROAD}, ((candidate.ROAD_SETTLEMENT, 1.2),),
            direct_payoff=0.0, expansion_payoff=1.1, city_payoff=1.0,
            dev_payoff=0.4, road_points=0,
        )

    def test_impossible_actions_fall_back_to_the_post_offer_reserve(self):
        hand = (1, 0, 1, 1, 1)
        self.assertEqual(self.value.for_hand(hand).tolist(), [self.value.reserve(hand)] * 5)

    def test_real_road_funds_future_site_using_cards_left_after_paying(self):
        hand = (2, 2, 1, 1, 0)
        after_road = (1, 1, 1, 1, 0)
        self.assertAlmostEqual(self.value.for_hand(hand)[0], 0.55 + self.value.reserve(after_road))
        self.value.direct_payoff = 1.1
        self.assertAlmostEqual(self.value.for_hand(hand)[0], self.value.reserve(after_road))
        self.value.road_points = 2
        self.assertAlmostEqual(self.value.for_hand(hand)[0], 2 + self.value.reserve(after_road))

    def test_challengers_inherit_exact_ordinary_and_proposal_guard(self):
        for mode in ("history", "terms", "prior", "learned"):
            policy = candidate.make_policy(mode)
            self.assertIs(type(policy).act, PlannerPolicy.act)
            self.assertIs(type(policy).propose, LearnedFallbackPolicy.propose)

    def test_shared_development_menus_and_equal_terms_preserve_partner_scores(self):
        from forecast import PublicPrefixTracker
        folder = Path(__file__).resolve().parents[3] / "datasets/stac-decisions-v1/development"
        with gzip.open(folder / "decisions.jsonl.gz", "rt") as stream:
            checked = 0
            trackers = {}
            for row in map(json.loads, stream):
                if row["kind"] != "ordinary":
                    continue
                view = view_from_dict(row["observation"])
                key = (row["game_id"], view.player_id)
                tracker = trackers.setdefault(key, PublicPrefixTracker())
                tracker.observe(view)
                if not row["deployment_window"]:
                    continue
                learned = candidate.ranked_offers(view, "learned", tracker=tracker)
                native = HumanChoiceRanker.load().fallback(view)
                if not learned:
                    self.assertIsNone(native)
                    continue
                self.assertEqual(offer_key(learned[0]["offer"]), offer_key(native))
                expected = {offer_key(r["offer"]) for r in learned}
                for mode in ("history", "terms", "prior"):
                    ranked = candidate.ranked_offers(view, mode, tracker=tracker)
                    self.assertEqual({offer_key(r["offer"]) for r in ranked}, expected)
                    for r in ranked:
                        self.assertAlmostEqual(sum(r["probabilities"]), 1)
                        self.assertAlmostEqual(r["payoff"], np.dot(r["probabilities"], r["values"]))
                    def by_terms(rs):
                        grouped = {}
                        for r in rs:
                            o = r["offer"]
                            grouped.setdefault((o.give, o.receive), []).append(o.recipient)
                        return grouped
                    self.assertEqual(by_terms(ranked), by_terms(learned))
                checked += 1
                if checked == 5:
                    break
        self.assertEqual(checked, 5)


if __name__ == "__main__":
    unittest.main()
