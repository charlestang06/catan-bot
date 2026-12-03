"""Recover feature values, probabilities and acceptance contrasts from the public case archive."""

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from collect import BOOK, collect
from fit import read, sha
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer
from colonist_rl.incoming_trade_risk import possible_trade_hands
from colonist_rl.opponents import HeuristicPolicy
from policy import PartnerPlanner, candidates


HERE = Path(__file__).resolve().parent


def independent_inputs(view, offer):
    who = offer.recipient
    player = next(p for p in view.players if p.player_id == who)
    belief = next((b for b in view.beliefs if b.player_id == who), None)
    expected = belief.expected if belief else (player.resource_count / 5,) * 5
    available = [max(0, min(1, n)) for n in expected]
    possible = possible_trade_hands(view, who)
    proxy = SimpleNamespace(player_id=who, players=view.players, buildings=view.buildings)
    baseline = HeuristicPolicy(0)
    diffs = []
    for hand in possible:
        if any(n < v for n, v in zip(hand, offer.receive, strict=True)):
            continue
        after = tuple(n - r + g for n, r, g in zip(hand, offer.receive, offer.give, strict=True))
        diffs.append(baseline._utility(proxy, after) - baseline._utility(proxy, hand))
    return [
        available[offer.receive.index(1)],
        len(diffs) / len(possible) if possible else 0,
        sum(d >= 0 for d in diffs) / len(possible) if possible else 0,
        sum(diffs) / len(diffs) if diffs else 0,
        sum(n * (1 - p) for n, p in zip(offer.give, available, strict=True)) / sum(offer.give),
        player.resource_count / 8,
        player.victory_points / view.rules.victory_points,
    ]


def main():
    lock = json.loads((HERE / "source-lock.json").read_bytes())
    assert all(sha(HERE.parent / path) == h for path, h in lock.items())
    coef = json.loads((HERE / "coefficients.json").read_bytes())
    assert coef["data_sha256"] == sha(HERE / "fit.jsonl.gz")
    counts = {}
    for panel in ("fit", "validation"):
        stats = json.loads((HERE / (panel + "-results.json")).read_bytes())
        counts[panel] = dict(boards=0, origins=0, pairs=0, actually_cannot_pay=0, guarded_choices=0)
        checked = counts[panel]
        diffs = []
        probability = []
        replayed = []
        cases = read(panel)
        for case in cases:
            spec = BOOK[str(case["board"])]
            assert case["slot"] == spec["slots"][0] and spec["panel"] == panel
            checked["boards"] += 1
            success = total = 0
            for root in case["origins"]:
                checked["origins"] += 1
                total += 1
                view = view_from_dict(root["observation"])
                who, give, receive = root["original"]
                native = TradeOffer(
                    f"choice-{view.player_id}-{view.context.version}",
                    view.player_id,
                    who,
                    give,
                    receive,
                )
                legal = candidates(view, native)
                assert [a.recipient for a in legal] == [r["recipient"] for r in root["rows"]]
                predicted = []
                actual = []
                for offer, r in zip(legal, root["rows"], strict=True):
                    checked["pairs"] += 1
                    label = r["accepted"]
                    assert not label or r["can_actually_pay"]
                    checked["actually_cannot_pay"] += not r["can_actually_pay"]
                    x = independent_inputs(view, offer)
                    np.testing.assert_allclose(x, r["features"], rtol=0, atol=1e-10)
                    z = coef["intercept"] + sum(
                        (v - c) / s * beta
                        for v, c, s, beta in zip(
                            x, coef["center"], coef["scale"], coef["slope"], strict=True
                        )
                    )
                    predicted.append(float(1 / (1 + np.exp(-max(-40, min(40, z))))))
                    actual.append(int(label))
                original = [a.recipient for a in legal].index(who)
                best = max(range(len(legal)), key=predicted.__getitem__)
                chosen = best if predicted[best] >= predicted[original] + 0.10 else original
                probability.append(np.mean((np.array(actual) - predicted) ** 2))
                success += actual[chosen] - actual[original]
                if panel == "validation":
                    action = PartnerPlanner().propose(view)
                    assert action == legal[chosen]
                    checked["guarded_choices"] += 1
            diffs.append((success, total))
        assert np.isclose(np.mean(probability), stats["metrics"]["brier_model"])
        offset, denominator = np.sum(diffs, axis=0)
        assert np.isclose(
            offset / denominator, stats["contrasts"]["partner_minus_learned"]["difference"]
        )
        # Regenerate the first fixed board and every cloned outcome, including all
        # factual response checks along the complete warm trajectory.
        rec = cases[0]
        fresh = collect(rec["board"], BOOK[str(rec["board"])], rec["slot"])
        assert json.dumps(fresh, sort_keys=True) == json.dumps(rec, sort_keys=True)
        checked["regenerated_board"] = rec["board"]
    out = dict(
        source_lock_sha256=sha(HERE / "source-lock.json"),
        coefficient_sha256=sha(HERE / "coefficients.json"),
        panels=counts,
    )
    (HERE / "verification.json").write_text(json.dumps(out, sort_keys=True, indent=2) + "\n")
    print(out, flush=True)


if __name__ == "__main__":
    main()
