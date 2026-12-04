"""Measure realized purchases, all four winners, forecast error, and paired decision value."""

import argparse
import json
from collections import Counter, defaultdict

import branches
import numpy as np
import panel

HERE = panel.HERE
ACTIONS = panel.forks.ARMS
EVENTS = ("claimed", "held_at_end", "city", "site", "focal_finished", "rival_finished")
TIMINGS = (
    "first_new_army_own_turn_capped_5",
    "first_city_own_turn_capped_5",
    "first_site_own_turn_capped_5",
    "rival_finish_table_turn_capped_17",
)


def observation(g, q):
    m = panel.prior_score.measure(g, q)
    d = dict(zip(panel.prior_score.FIELDS, m["flags"], strict=True))
    seat = q["seat"]
    early = g["turn"] <= q["turn"] + 16
    winner = g["winner"]
    exact = g["site"] if g["site"] and g["site"]["status"] == "exact_focal" else None
    window = [e for e in g["army_transfers"] if e["turn"] <= q["turn"] + 16]
    focal_settlements = [
        target
        for turn, actor, kind, target in g["purchases"]
        if turn <= q["turn"] + 16 and actor == seat and kind == "BUILD_SETTLEMENT"
    ]
    assert len(g["points"]) == 4 and g["points"][winner] >= 10 and g["purchases"][0][1] == seat
    return {
        "winner": winner,
        "won": int(winner == seat),
        "claimed": d["new_claim_by_four"] if seat != q["root_holder"] else 0,
        "held_at_end": d["held_army_at_four"],
        "held_at_finish": d["held_army_at_finish"],
        "army_at_finish": d["held_army_at_finish"],
        "claimed_unheld_army": int(any(e["from"] is None and e["to"] == seat for e in window)),
        "took_army_from_rival": int(any(e["from"] is not None and e["to"] == seat for e in window)),
        "lost_army": int(any(e["from"] == seat for e in window)),
        "award_changes": len(window),
        "city": d["built_city_by_four"],
        "site": d["settled_exact_by_four"],
        "next_city_at_target": int(
            bool(
                g["cities"]
                and g["cities"][0][0] <= q["turn"] + 16
                and g["cities"][0][1] == q["target"]
            )
        ),
        "next_settlement_at_target": int(
            bool(focal_settlements) and focal_settlements[0] == q["target"]
        ),
        "focal_finished": int(early and winner == seat),
        "rival_finished": int(early and winner != seat),
        "leading_rival_finished": int(early and winner in q["leaders"]),
        "third_party_finished": int(early and winner != seat and winner not in q["leaders"]),
        "public_leader_won": int(winner in q["leaders"]),
        "other_rival_won": int(winner != seat and winner not in q["leaders"]),
        "original_army_holder_won": int(winner == q["root_holder"]),
        "settled_by_two": int(exact is not None and exact["turn"] <= q["turn"] + 8),
        "first_new_army_own_turn_capped_5": (
            min(5, m["turns_until_claim"] // 4) if m["turns_until_claim"] is not None else 5
        ),
        "first_city_own_turn_capped_5": min(5, m["turns_until_city"] // 4)
        if m["turns_until_city"] is not None
        else 5,
        "first_site_own_turn_capped_5": min(5, (exact["turn"] - q["turn"]) // 4) if exact else 5,
        "rival_finish_table_turn_capped_17": min(17, g["turn"] - q["turn"])
        if winner != seat
        else 17,
        "later_focal_card_purchases_by_four": sum(
            turn <= q["turn"] + 16 and actor == seat and kind == "BUY_DEVELOPMENT_CARD"
            for turn, actor, kind, _ in g["purchases"][1:]
        ),
    }


def sums(data):
    if not data:
        return {}
    numeric = [k for k in data[0] if k != "winner" and k not in TIMINGS]
    return {
        **{k: sum(r[k] for r in data) for k in numeric},
        "winner_counts_by_seat": [sum(r["winner"] == s for r in data) for s in range(4)],
    }


def describe(rows):
    return {
        "positions": len(rows),
        "pairs": sum(len(r["card"]) for r in rows),
        **{arm: sums([a for r in rows for a in r[arm]]) for arm in ACTIONS},
    }


def winner_role(q, seat):
    if seat == q["seat"]:
        return "focal"
    if seat == q["root_holder"]:
        return "original_incumbent"
    return "other_leading_rival" if seat in q["leaders"] else "other_rival"


def winner_transitions(rows):
    all_cases = Counter()
    contributing = set()
    for r in rows:
        q = r["quote"]

        for i, claimed in enumerate(r["took_from_incumbent"]):
            if claimed:
                contributing.add(q["board"])
                all_cases[
                    winner_role(q, r["settlement"][i]["winner"]),
                    winner_role(q, r["card"][i]["winner"]),
                ] += 1
    return {
        "positions": sorted(contributing),
        "futures": sum(all_cases.values()),
        "switches": [
            {"settlement_winner": a, "card_winner": b, "pairs": n}
            for (a, b), n in sorted(all_cases.items())
        ],
    }


def decision_agreement(rows):
    result = {}
    for name in ("stock", "released", "army", "candidate"):
        calls = Counter()
        for r in rows:
            card = sum(a["won"] for a in r["card"])
            site = sum(a["won"] for a in r["settlement"])
            if card == site:
                calls["tied"] += 1
            elif r["quote"][name] == (card > site):
                calls["matched"] += 1
            else:
                calls["opposite"] += 1
        result[name] = {k: calls[k] for k in ("matched", "opposite", "tied")}
    return result


def estimates(rows, selection, eligible, starts):
    cells = defaultdict(list)
    for r in rows:
        cells[branches.cell(r["quote"])].append(r)
    out = {}
    for opponent in ("stock", "released", "army"):
        rng = np.random.default_rng(998733819)
        estimated = 0
        across = np.zeros(20000)
        within = np.zeros(20000)
        for cell in selection["cells"]:
            group = cells[tuple(cell["key"])]
            assert len(group) == cell["sampled"]
            population = cell["eligible"]
            dep = []
            for r in group:
                sign = int(r["quote"]["candidate"]) - int(r["quote"][opponent])
                d = sign * np.array(
                    [b["won"] - a["won"] for a, b in zip(r["settlement"], r["card"], strict=True)]
                )
                dep.append(d.mean())
                within += population / len(group) * rng.choice(d, size=(20000, len(d))).mean(axis=1)
            means = np.array(dep)
            estimated += population * means.mean()
            across += population * means[rng.integers(len(group), size=(20000, len(group)))].mean(
                axis=1
            )
        out[opponent] = {
            tag: {
                "boards": den,
                "delta_pp": 100 * estimated / den,
                "across_position_ci95_pp": np.quantile(100 * across / den, [0.025, 0.975]).tolist(),
                "fixed_position_ci95_pp": np.quantile(100 * within / den, [0.025, 0.975]).tolist(),
            }
            for tag, den in (("eligible", eligible), ("all_starts", starts))
        }
    return out


def forecast_metrics(entries):
    if not entries:
        return {"positions": 0, "futures": 0}
    by_key = defaultdict(list)
    timings = defaultdict(list)
    scores, correct, seat_scores = [], [], []
    counts = np.zeros(4, dtype=int)
    prices = np.zeros(4)
    for _, p, a in entries:
        for k in EVENTS + (
            "leading_rival_finished",
            "third_party_finished",
            "settled_by_two",
            "won",
            "public_leader_won",
            "other_rival_won",
            "original_army_holder_won",
            "claimed_unheld_army",
            "took_army_from_rival",
            "lost_army",
            "army_at_finish",
            "next_city_at_target",
            "next_settlement_at_target",
        ):
            if k in p:
                by_key[k].append((p[k], a[k]))
        for k in (*TIMINGS, "award_changes"):
            if k in p:
                timings[k].append((p[k], a[k]))
        if "win_by_seat" not in p:
            continue
        prob = np.asarray(p["win_by_seat"], dtype=float)
        assert prob.shape == (4,) and (prob >= 0).all() and np.isclose(prob.sum(), 1)
        y = np.eye(4)[a["winner"]]
        per_seat = np.square(prob - y)
        scores.append(per_seat.sum())
        seat_scores.append(per_seat)
        best = np.isclose(prob, max(prob), rtol=0, atol=1e-10)
        correct.append(float(best[a["winner"]]) / best.sum())
        counts[a["winner"]] += 1
        prices += prob
    metrics = {}
    for k, pairs in by_key.items():
        pred, actual = np.asarray(pairs).T
        metrics[k] = {
            "forecast": float(pred.mean()),
            "observed": float(actual.mean()),
            "count": int(actual.sum()),
            "brier": float(np.square(pred - actual).mean()),
        }
    out = {"positions": len({r[0] for r in entries}), "futures": len(entries), "events": metrics}
    out["timing"] = {}
    for k, pairs in timings.items():
        pred, actual = np.asarray(pairs).T
        out["timing"][k] = {
            "forecast": float(pred.mean()),
            "observed": float(actual.mean()),
            "mean_absolute_error": float(np.abs(pred - actual).mean()),
        }
    if scores:
        assert len(scores) == len(entries)
        out["eventual_winner"] = {
            "four_seat_brier": float(np.mean(scores)),
            "uniform_brier": 0.75,
            "top_choice_accuracy_with_ties": float(np.mean(correct)),
            "seat_brier": np.mean(seat_scores, axis=0).tolist(),
            "mean_probabilities_by_seat": (prices / len(scores)).tolist(),
            "observed_counts_by_seat": counts.tolist(),
        }
    return out


def with_outcome_groups(line, q):
    prob = line["win_by_seat"]
    leaders = q["leaders"]
    seat = q["seat"]
    tagged = {
        **line,
        "won": prob[seat],
        "public_leader_won": sum(prob[s] for s in leaders),
        "other_rival_won": sum(prob[s] for s in range(4) if s != seat and s not in leaders),
    }
    if q["root_holder"] is not None:
        tagged["original_army_holder_won"] = prob[q["root_holder"]]
    return tagged


def calibrated(rows):
    entries = defaultdict(list)
    co_errors = defaultdict(lambda: defaultdict(list))
    for r in rows:
        q = r["quote"]
        new = q["rollout_price"]
        prior = q["army_price"]
        for i, face in enumerate(r["faces"]):
            for arm in ACTIONS:
                a = r[arm][i]
                source = (q["board"], {"settled_by_two": q["source_quote"]["recovery_by_two"]}, a)
                if arm == "card":
                    entries["released_all_faces_card_two_turns"].append(source)
                if new["evaluated"]:
                    line = with_outcome_groups(new["lines"][arm], q)
                    entries["rollout_all_faces_" + arm].append((q["board"], line, a))
                    points = list(q["player_points"].values())
                    best = max(points)
                    baseline = {
                        "win_by_seat": [
                            int(q["player_points"][str(s)] == best) / points.count(best)
                            for s in range(4)
                        ]
                    }
                    entries["current_score_leaders_" + arm].append((q["board"], baseline, a))
                if face != "KNIGHT" or not prior["evaluated"]:
                    continue
                old = prior["lines"]["card" if arm == "card" else prior["settlement_followup"]]
                old_actual = (
                    a
                    if q["root_holder"] != q["seat"]
                    else {**a, "first_new_army_own_turn_capped_5": 5}
                )
                entries["army_given_knight_" + arm].append((q["board"], old, old_actual))
                if not new["evaluated"] or "KNIGHT" not in new["by_face"]:
                    continue
                line = with_outcome_groups(new["by_face"]["KNIGHT"][arm], q)
                entries["rollout_given_knight_" + arm].append((q["board"], line, a))
                for k in EVENTS:
                    co_errors[arm, k][q["board"]].append(
                        (line[k] - a[k]) ** 2 - (old[k] - a[k]) ** 2
                    )
    out = {name: forecast_metrics(v) for name, v in entries.items()}
    paired = {}
    for (arm, k), boards in co_errors.items():
        rng = np.random.default_rng(998733820)
        sums = np.array([[np.sum(v), len(v)] for v in boards.values()])
        indices = rng.integers(len(sums), size=(20000, len(sums)))
        totals = sums[indices].sum(axis=1)
        paired.setdefault(arm, {})[k] = {
            "positions": len(boards),
            "pairs": int(sums[:, 1].sum()),
            "rollout_minus_army_brier": float(sums[:, 0].sum() / sums[:, 1].sum()),
            "position_ci95": np.quantile(totals[:, 0] / totals[:, 1], [0.025, 0.975]).tolist(),
        }
    out["paired_knight_forecast_errors"] = paired
    return out


def summarize():
    starts, ss = panel.forks.read_rows(HERE / "screen.jsonl.gz")
    quotes, qs = panel.forks.read_rows(HERE / "quotes.jsonl.gz")
    paired, ps = panel.forks.read_rows(HERE / "pairs.jsonl.gz")
    selection = json.loads((HERE / "selection.json").read_bytes())
    assert selection == {"screen_sha256": ss, "quotes_sha256": qs, **branches.choose(quotes)}
    lookup = {q["board"]: q for q in quotes}
    roots = []
    for r, assignment in zip(paired, selection["selected"], strict=True):
        q = lookup[r["board"]]
        depth = assignment["depth"]
        assert r["board"] == assignment["board"] and len(r["futures"]) == depth
        root = {"quote": q, "faces": [], "settlement": [], "card": [], "took_from_incumbent": []}
        for i, pair in enumerate(r["futures"]):
            assert pair["seed"] == panel.parent.arena["_key"](
                panel.DOMAIN, r["board"], q["seat"], i, 1
            )
            a, b = pair["settlement"], pair["card"]
            assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
            assert b["first_card"] and a["first_card"] is None
            root["faces"].append(b["first_card"])
            root["took_from_incumbent"].append(
                q["root_holder"] is not None
                and q["root_holder"] != q["seat"]
                and any(
                    e["from"] == q["root_holder"]
                    and e["to"] == q["seat"]
                    and e["turn"] <= q["turn"] + 16
                    for e in b["army_transfers"]
                )
            )
            for arm in ACTIONS:
                root[arm].append(observation(pair[arm], q))
        roots.append(root)
    groups = {
        "all": roots,
        "model_evaluated": [r for r in roots if r["quote"]["rollout_price"]["evaluated"]],
        "public_races": [r for r in roots if r["quote"]["race"]],
        "new_vs_army_disagreement": [
            r for r in roots if r["quote"]["candidate"] != r["quote"]["army"]
        ],
        "new_vs_released_disagreement": [
            r for r in roots if r["quote"]["candidate"] != r["quote"]["released"]
        ],
    }
    return {
        "screen_sha256": ss,
        "quotes_sha256": qs,
        "pairs_sha256": ps,
        "assigned": len(starts),
        "eligible": len(quotes),
        "sample": selection["cells"],
        "rollout_evaluated": sum(q["rollout_price"]["evaluated"] for q in quotes),
        "forecast_reasons": dict(Counter(q["rollout_price"]["reason"] for q in quotes)),
        "buy_calls": {
            a: sum(q[a] for q in quotes) for a in ("stock", "released", "army", "candidate")
        },
        "decision_patterns": [
            {"priced_army_rollout": list(k), "boards": n}
            for k, n in sorted(
                Counter((q["released"], q["army"], q["candidate"]) for q in quotes).items()
            )
        ],
        "groups": {label: describe(rs) for label, rs in groups.items()},
        "empirical_decision_agreement": {
            label: decision_agreement(rs) for label, rs in groups.items()
        },
        "candidate_minus": estimates(roots, selection, len(quotes), len(starts)),
        "forecast_calibration": calibrated(roots),
        "forecast_calibration_by_field": {
            field: calibrated([r for r in roots if r["quote"]["field"] == field])
            for field in panel.forks.FIELDS
        },
        "wins_when_card_line_took_army_from_root_incumbent_by_four": winner_transitions(roots),
        "positions": [
            {
                "board": r["quote"]["board"],
                "sample_group": branches.cell(r["quote"])[0],
                "target": r["quote"]["target"],
                "seat": r["quote"]["seat"],
                "turn": r["quote"]["turn"],
                "root_holder": r["quote"]["root_holder"],
                "leaders": r["quote"]["leaders"],
                "policy_buys": {
                    k: r["quote"][k] for k in ("stock", "released", "army", "candidate")
                },
                "forecast_winner_by_seat": {
                    k: v["win_by_seat"] for k, v in r["quote"]["rollout_price"]["lines"].items()
                },
                "first_draws": dict(Counter(r["faces"])),
                **{arm: sums(r[arm]) for arm in ACTIONS},
            }
            for r in roots
        ],
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    result = summarize()
    path = HERE / "summary.json"
    if args.verify:
        assert json.loads(path.read_bytes()) == result
    else:
        panel.forks.dump(path, result)
    print(
        result["assigned"],
        "assigned,",
        result["eligible"],
        "eligible",
        result["buy_calls"],
        flush=True,
    )


if __name__ == "__main__":
    main()
