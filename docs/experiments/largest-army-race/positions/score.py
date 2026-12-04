"""Measure purchases, award possession, cities and wins on the paired continuations."""

import json
from collections import Counter, defaultdict

import forks
import numpy as np

panel, HERE = forks.panel, forks.HERE
ARMS = panel.ARMS
FIELDS = (
    "won",
    "held_army_ever",
    "claimed_army",
    "new_claim_by_four",
    "held_army_at_four",
    "held_army_at_finish",
    "lost_army",
    "held_from_first_possession_to_finish",
    "built_city_by_four",
    "built_city",
    "target_city_by_four",
    "settled_exact_by_four",
    "rival_won_by_four",
    "root_leading_rival_won",
)


def measure(game, q):
    seat, start, initial = q["seat"], q["turn"], q["root_holder"]
    end = game["turn"]
    assert game["points"][game["winner"]] >= 10 and start <= end
    until = start + 16
    current = at_four = initial
    wins = game["winner"] == seat
    claimed, lost = [], []
    for change in game["army_transfers"]:
        assert current == change["from"] and start <= change["turn"] <= end
        current = change["to"]
        if change["turn"] <= until:
            at_four = current
        if current == seat:
            claimed.append(change["turn"] - start)
        if change["from"] == seat:
            lost.append(change["turn"] - start)
    assert current == game["terminal_holder"]
    cities = game["cities"]
    assert cities == sorted(cities, key=lambda e: e[0])
    assert all(start <= turn <= end for turn, _ in cities)
    exact = game["site"] and game["site"]["status"] == "exact_focal"
    held_ever = bool(claimed) or seat == initial
    values = (
        wins,
        held_ever,
        bool(claimed),
        bool(claimed) and claimed[0] <= 16,
        at_four == seat,
        current == seat,
        bool(lost),
        held_ever and not lost,
        bool(cities) and cities[0][0] <= until,
        bool(cities),
        any(turn <= until and vertex == q["target"] for turn, vertex in cities),
        bool(exact) and game["site"]["turn"] <= until,
        not wins and end <= until,
        game["winner"] in q["leaders"],
    )
    return {
        "flags": [int(x) for x in values],
        "turns_until_claim": claimed[0] if claimed else None,
        "turns_until_city": cities[0][0] - start if cities else None,
        "rival_finish_turns": end - start if not wins else None,
    }


def interval(x):
    return np.quantile(x, [0.025, 0.975]).tolist()


def stats(rows):
    if not rows:
        return {"positions": 0, "pairs": 0}
    rng = np.random.default_rng(998614565)
    out = {"positions": len(rows), "pairs": len(rows) * forks.FUTURES}
    means = {}
    for arm in ARMS:
        entries = [x for r in rows for x in r[arm]]
        out[arm] = dict(
            zip(FIELDS, np.sum([x["flags"] for x in entries], axis=0).tolist(), strict=True)
        )
        for key in ("turns_until_claim", "turns_until_city", "rival_finish_turns"):
            delay = sorted(e[key] for e in entries if e[key] is not None)
            out[arm][key] = {
                "observed": len(delay),
                "median": float(np.median(delay)) if delay else None,
            }
        means[arm] = np.array([np.mean([e["flags"] for e in r[arm]], axis=0) for r in rows])
    win_futures = np.array(
        [
            [b["flags"][0] - a["flags"][0] for a, b in zip(r["settlement"], r["card"], strict=True)]
            for r in rows
        ]
    )
    values = means["card"] - means["settlement"]
    between = values[rng.integers(len(rows), size=(20000, len(rows)))].mean(axis=1)
    conditional = np.zeros(20000)
    for d in win_futures:
        conditional += rng.choice(d, size=(20000, len(d))).mean(axis=1) / len(rows)
    out["card_minus_settlement_pp"] = {
        k: {
            "delta": float(100 * values[:, i].mean()),
            "position_ci95": interval(100 * between[:, i]),
        }
        for i, k in enumerate(FIELDS)
    }
    out["card_minus_settlement_pp"]["won"]["fixed_position_ci95"] = interval(100 * conditional)
    out["card_only_wins"] = int((win_futures > 0).sum())
    out["settlement_only_wins"] = int((win_futures < 0).sum())
    return out


def design_estimates(rows, sample, starts):
    cells = defaultdict(list)
    for r in rows:
        cells[tuple(forks.cell(r["quote"]))].append(r)
    eligible = sum(cell["eligible"] for cell in sample["cells"])
    estimates = {}
    for name, comparator in (("stock", lambda q: False), ("released", lambda q: q["released"])):
        rng = np.random.default_rng(998614921)
        expected = np.zeros(2)
        between = np.zeros((20000, 2))
        future_noise = np.zeros(20000)
        for cell in sample["cells"]:
            group = cells[tuple(cell["cell"])]
            assert len(group) == cell["sampled"] and group
            total = cell["eligible"]
            v, d = [], []
            for r in group:
                q = r["quote"]
                sign = int(q["candidate"]) - int(comparator(q))
                pairs = np.asarray(
                    [
                        np.asarray(b["flags"]) - a["flags"]
                        for a, b in zip(r["settlement"], r["card"], strict=True)
                    ]
                )
                val = sign * pairs[:, [0, FIELDS.index("held_army_at_finish")]]
                d.append(val[:, 0])
                v.append(val.mean(axis=0))
            values = np.asarray(v)
            expected += total * values.mean(axis=0)
            between += total * values[rng.integers(len(group), size=(20000, len(group)))].mean(
                axis=1
            )
            for diff in d:
                future_noise += (
                    total / len(group) * rng.choice(diff, size=(20000, len(diff))).mean(axis=1)
                )
        estimates[name] = {
            label: {
                "boards": den,
                "win_delta_pp": float(100 * expected[0] / den),
                "win_position_ci95_pp": interval(100 * between[:, 0] / den),
                "win_fixed_position_ci95_pp": interval(100 * future_noise / den),
                "army_at_finish_delta_pp": float(100 * expected[1] / den),
                "army_at_finish_position_ci95_pp": interval(100 * between[:, 1] / den),
            }
            for label, den in (("eligible", eligible), ("all_starts", starts))
        }
    return estimates


def knight_calibration(played, quotes):
    """Compare the known-Knight model line to actual card-first futures that drew it."""
    predictions, outcomes, contributing = [], [], []
    for r in played:
        q = quotes[r["board"]]
        if not q["price"]["evaluated"]:
            continue
        line = q["price"]["lines"]["card"]
        draws = [p["card"] for p in r["futures"] if p["card"]["first_card"] == "KNIGHT"]
        if draws:
            contributing.append(r["board"])
        for g in draws:
            flags = dict(zip(FIELDS, measure(g, q)["flags"], strict=True))
            predictions.append(line)
            outcomes.append(
                {
                    "claimed": flags["new_claim_by_four"] if q["root_holder"] != q["seat"] else 0,
                    "held_at_end": flags["held_army_at_four"],
                    "city": flags["built_city_by_four"],
                    "site": flags["settled_exact_by_four"],
                    "rival_finished": flags["rival_won_by_four"],
                    "focal_finished": int(g["winner"] == q["seat"] and g["turn"] <= q["turn"] + 16),
                }
            )
    return {
        "roots": contributing,
        "knight_draws": len(outcomes),
        "metrics": {
            key: {
                "forecast": float(np.mean([p[key] for p in predictions])),
                "observed": float(np.mean([o[key] for o in outcomes])),
            }
            for key in (outcomes[0] if outcomes else ())
        },
    }


def summarize():
    starts, screen_hash = panel.read_rows(HERE / "screen.jsonl.gz")
    quotes, quote_hash = panel.read_rows(HERE / "quotes.jsonl.gz")
    played, futures_hash = panel.read_rows(HERE / "pairs.jsonl.gz")
    sample = json.loads((HERE / "selection.json").read_bytes())
    assert {
        "screen_sha256": screen_hash,
        "quotes_sha256": quote_hash,
        **forks.select(quotes),
    } == sample
    assert [r["board"] for r in played] == sample["selected"]
    by_board = {q["board"]: q for q in quotes}
    rows, positions = [], []
    for r in played:
        q = by_board[r["board"]]
        assert len(r["futures"]) == forks.FUTURES
        for i, pair in enumerate(r["futures"]):
            assert pair["seed"] == forks.parent.arena["_key"](
                forks.screen.DOMAIN, q["board"], q["seat"], i, 1
            )
            a, b = [pair[arm] for arm in ARMS]
            assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
            assert a["site"]["vertex"] == q["target"] and a["site"]["turn"] == q["turn"]
        measured = {
            "quote": q,
            **{arm: [measure(p[arm], q) for p in r["futures"]] for arm in ARMS},
        }
        rows.append(measured)
        compact = {k: v for k, v in q.items() if k != "price"}
        compact["candidate_margin"] = q["price"]["margin"]
        for arm in ARMS:
            compact[arm] = dict(
                zip(
                    FIELDS,
                    np.sum([s["flags"] for s in measured[arm]], axis=0).tolist(),
                    strict=True,
                )
            )
        positions.append(compact)
    return {
        "candidate_lock_sha256": panel.sha((HERE / "candidate-lock.json").read_bytes()),
        "screen_sha256": screen_hash,
        "quotes_sha256": quote_hash,
        "pairs_sha256": futures_hash,
        "assigned": len(starts),
        "eligible": len(quotes),
        "selection": sample["cells"],
        "policy_menu_counts": dict(
            Counter(f"candidate_{q['candidate']}_released_{q['released']}" for q in quotes)
        ),
        "selected": {
            k: stats(group)
            for k, group in {
                "all": rows,
                "disagree": [r for r in rows if r["quote"]["candidate"] != r["quote"]["released"]],
                "candidate_only_buy": [
                    r for r in rows if r["quote"]["candidate"] and not r["quote"]["released"]
                ],
                "released_only_buy": [
                    r for r in rows if not r["quote"]["candidate"] and r["quote"]["released"]
                ],
                "joint_buy": [
                    r for r in rows if r["quote"]["candidate"] and r["quote"]["released"]
                ],
                "joint_settle": [
                    r for r in rows if not r["quote"]["candidate"] and not r["quote"]["released"]
                ],
                "under_two": [r for r in rows if r["quote"]["played"] < 2],
                "two_or_more": [r for r in rows if r["quote"]["played"] >= 2],
            }.items()
        },
        "candidate_minus": design_estimates(rows, sample, len(starts)),
        "evaluated_knight_draws": knight_calibration(played, by_board),
        "positions": positions,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    result = summarize()
    path = HERE / "summary.json"
    if parser.parse_args().verify:
        assert json.loads(path.read_bytes()) == result
    else:
        panel.dump(path, result)
    print(
        json.dumps(
            {
                "eligible": result["eligible"],
                "selected": len(result["positions"]),
                "effect": result["candidate_minus"],
            }
        )
    )
