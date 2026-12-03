"""Public-prefix and probability checks for the championship inference adapter."""

import json
import unittest
from types import SimpleNamespace

import numpy as np
from forecast import (
    CLASSES,
    PARAMETERS,
    PublicPrefixTracker,
    forecast_probabilities,
    probabilities_from_prefix,
)

from colonist_rl.contracts import ZERO, Building, Road, VisibleEvent

PRICE = [((0, 1, 1, 0, 0), (0, 0, 0, 0, 1))]


def view(events, *, roads=2, levels=(1, 1), owner=0):
    return SimpleNamespace(
        player_id=0,
        events=tuple(events[-64:]),
        roads=tuple(Road(i, 0) for i in range(roads)),
        buildings=tuple(Building(i, 0, k) for i, k in enumerate(levels)),
        context=SimpleNamespace(
            version=events[-1].sequence if events else 0, has_rolled=True, turn_owner=owner, actor=0
        ),
    )


def setup():
    records = []
    for i, actor in enumerate((0, 1, 2, 3, 3, 2, 1, 0)):
        grant = (1, 0, 1, 0, 0) if i > 3 else ZERO
        records.append(VisibleEvent(2 * i + 1, "BUILD_SETTLEMENT", actor, actor, receive=grant))
        records.append(VisibleEvent(2 * i + 2, "BUILD_ROAD", actor))
    return records


class ForecastTest(unittest.TestCase):
    def test_native_multirow_transfer_and_turn_boundary(self):
        events = setup()
        events.extend(
            [
                VisibleEvent(17, "PLAY_YEAR_OF_PLENTY", 0, 0, receive=(0, 0, 0, 1, 1)),
                VisibleEvent(18, "DICE_ROLL", 0, count=6),
                VisibleEvent(18, "ROLL", 0, 0, receive=(1, 0, 0, 2, 0)),
                VisibleEvent(18, "ROLL", 0, 3, receive=(1, 0, 0, 0, 0)),
                VisibleEvent(19, "BUY_DEVELOPMENT_CARD", 0, 0, give=(0, 0, 1, 1, 1)),
                VisibleEvent(20, "DOMESTIC_TRADE", 1, 0, receive=(1, 0, 0, 0, 0)),
                VisibleEvent(20, "DOMESTIC_TRADE", 1, 1, give=(1, 0, 0, 0, 0)),
                VisibleEvent(21, "MARITIME_TRADE", 0, 0, receive=(0, 1, 0, 0, 0)),
                VisibleEvent(22, "REJECT_TRADE", 1),
                VisibleEvent(23, "PLAY_MONOPOLY", 0, 0, receive=(0, 0, 0, 0, 6)),
                VisibleEvent(23, "PLAY_MONOPOLY", 0, 2, give=(0, 0, 0, 0, 6)),
                VisibleEvent(24, "BUILD_ROAD", 0),  # Free road has no payment row.
            ]
        )
        v = view(events, roads=3, levels=(2, 1))
        tracker = PublicPrefixTracker()
        self.assertEqual(tracker.prefix(v), (1, 1, 1, 1, 1, 5, 2, 2))
        self.assertEqual(tracker.prefix(v), (1, 1, 1, 1, 1, 5, 2, 2))
        events.extend(
            [
                VisibleEvent(25, "END_TURN", 0),
                VisibleEvent(26, "DICE_ROLL", 1, count=8),
                VisibleEvent(26, "ROLL", 1, 0, receive=(1, 0, 0, 0, 0)),
            ]
        )
        self.assertIsNone(tracker.prefix(view(events, owner=1)))

    def test_clipped_history_falls_back_and_shared_stream_reconstructs(self):
        events = setup() + [VisibleEvent(17, "BUY_DEVELOPMENT_CARD", 0)]
        t = PublicPrefixTracker()
        t.observe(view(events))
        for version in range(18, 150):
            events.append(VisibleEvent(version, "END_TURN", 1))
            if version % 20 == 0:
                t.observe(view(events))
        events += [
            VisibleEvent(150, "DICE_ROLL", 0, count=6),
            VisibleEvent(150, "ROLL", 0, 0, receive=(1, 0, 0, 0, 0)),
        ]
        late = view(events)
        self.assertEqual(t.prefix(late), (1, 0, 2, 0, 1, 1, 0, 0))
        self.assertIsNone(PublicPrefixTracker().prefix(late))
        self.assertTrue(
            np.allclose(
                forecast_probabilities(late, PRICE, "history"),
                forecast_probabilities(late, PRICE, "terms"),
            )
        )
        gap = PublicPrefixTracker()
        gap.observe(view(setup()))
        self.assertIsNone(gap.prefix(late))

    def test_weight_and_resource_orientation(self):
        spec = json.loads(PARAMETERS.read_bytes())
        self.assertEqual(list(CLASSES), spec["classes"])
        prefix = (5, 3, 2, 1, 2, 1, 0, 0)
        weights = np.asarray(spec["terms_and_prefix"]["weights"])
        expected = (
            np.r_[1, PRICE[0][0], PRICE[0][1], np.asarray(prefix) / [10, 5, 3, 2, 5, 4, 2, 2]]
            @ weights
        )
        expected = np.exp(expected - expected.max())
        np.testing.assert_allclose(
            probabilities_from_prefix(PRICE, "history", prefix)[0], expected / expected.sum()
        )
        different = probabilities_from_prefix([(PRICE[0][1], PRICE[0][0])], "history", prefix)
        self.assertFalse(np.allclose(expected / expected.sum(), different[0]))
        self.assertEqual(probabilities_from_prefix([], "history", prefix).shape, (0, 5))
        np.testing.assert_allclose(
            probabilities_from_prefix(PRICE, "prior")[0], spec["class_prior"]
        )


if __name__ == "__main__":
    unittest.main()
