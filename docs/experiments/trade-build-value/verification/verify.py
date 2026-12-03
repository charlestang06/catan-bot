"""Independently verify study cases, first changed offers, matched win contrasts and full reruns."""

from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
GAME = STUDY / "gameplay"
ROOT = STUDY.parents[2]
sys.path[:0] = [str(GAME), str(STUDY)]
import reference
from candidate import ranked_offers
from continuations import encode, identity, layout_hash, seed
from forecast import probabilities_from_prefix
from trial import Table, play

from colonist_rl.adapters.observation_io import observation_to_dict, view_from_dict
from colonist_rl.simulator import corrected_game

FIRST_REPLAYS = {"pilot": [(198965000, 2)], "confirmation": [(198966000, 0), (198966001, 3)]}
PAIRS = (
    "full_minus_learned",
    "full_minus_v5",
    "learned_minus_v5",
    "full_minus_terms",
    "full_minus_prior",
    "terms_minus_prior",
)
AUDITED_PAIRS = {"full_minus_learned", "full_minus_terms", "full_minus_prior", "terms_minus_prior"}
BOOT_SEED = 198964301


def require(x, why):
    if not x:
        raise ValueError(why)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        from hashlib import file_digest

        return file_digest(stream, "sha256").hexdigest()


def normalized(x):
    return json.loads(encode(x))


def key(offer):
    return (offer["recipient"], tuple(offer["give"]), tuple(offer["receive"]))


def raw_offer(offer):
    return {"recipient": offer.recipient, "give": offer.give, "receive": offer.receive}


def confirm_source():
    lock_path = GAME / "inference-lock.json"
    locked = read(lock_path)
    require(locked["engine_and_v5"] == identity(), "loaded v5 source or engine identity differs")
    for file, expected in locked["files"].items():
        require(digest(ROOT / file) == expected, ("source digest", file))
    archive = STUDY.parent / "second-tournament-replay/policy-source.tar.gz"
    require(
        digest(archive) == "9576433c7dd66c5122f2b3743b17f2ed6acef60e51b0c140a4f9ddb707bfa7bc",
        "frozen public v5 source archive",
    )
    manifest = read(GAME / "boards.json")
    require(manifest["baseline"] == locked["engine_and_v5"], "board identity")
    previous = STUDY.parent / "trade-scorer-replay"
    old = {
        s["layout"]
        for path in (previous / "boards.json", previous / "price-ablation/boards.json")
        for s in read(path)["boards"].values()
    }
    all_layouts = [s["layout"] for s in manifest["boards"].values()]
    require(
        not old.intersection(all_layouts) and len(set(all_layouts)) == len(all_layouts),
        "non-distinct or previously evaluated physical layout",
    )
    protocol = read(GAME / "protocol.json")
    for panel, (start, count) in protocol["panels"].items():
        require(
            {int(b) for b, s in manifest["boards"].items() if s["panel"] == panel}
            == set(range(start, start + count)),
            ("panel board coverage", panel),
        )
    for b, s in manifest["boards"].items():
        require(
            layout_hash(corrected_game(cache_observations=True).reset(int(b)).board) == s["layout"],
            ("regenerated public layout", b),
        )
    return digest(lock_path), manifest["boards"]


class RecordedPrefix:
    def __init__(self, raw):
        self.raw = raw

    def prefix(self, view):
        return self.raw


def check_changed_row(left, right, row, record):
    view = view_from_dict(record["observation"])
    require(
        view.player_id == row["seat"] == view.context.actor == view.context.turn_owner
        and view.context.turn_number == record["turn"]
        and layout_hash(view.board) == row["layout"],
        "wrong actor-visible root",
    )
    tracker = RecordedPrefix(record["prefix"])
    pair = {key(record["offers"][arm]) for arm in (left, right)}
    for arm in (left, right):
        ranked = ranked_offers(view, arm, tracker=tracker)
        prices = [key(raw_offer(p["offer"])) for p in ranked]
        require(prices[0] == key(record["offers"][arm]), "counterfactual top offer")
        require(
            sha256(encode(sorted(prices))).hexdigest() == record["safe_menu_sha256"]
            and len(ranked) == record["safe_menu_count"],
            "eligible alternatives",
        )
        watched = [
            dict(
                rank=i, **{k: v for k, v in p.items() if k != "offer"}, offer=raw_offer(p["offer"])
            )
            for i, p in enumerate(ranked, 1)
            if prices[i - 1] in pair
        ]
        require(normalized(watched) == record["ranks"][arm], "stored scores/forecast/target values")


@lru_cache(maxsize=None)
def price_forecasts(give, receive):
    return {
        mode: probabilities_from_prefix([(give, receive)], mode, None)[0].tolist()
        for mode in ("terms", "prior")
    }


def check_offers(data, seat, candidate):
    offers = data["offers"]
    stages = [o["turn"] for o in offers]
    require(stages == sorted(set(stages)), "multiple sends in one turn")
    require(data["won"] == (seat == data["winner"]) and data["winner"] in range(4), "winner")
    times = data["latencies"]
    require(
        len(times) >= len(offers) and all(math.isfinite(t) and t >= 0 for t in times), "latency"
    )
    if candidate:
        require(data["eligible"] == len(times) and 0 <= data["covered"] <= len(times), "coverage")
    for offer in offers:
        p, g, r = key(offer)
        require(
            p in range(4)
            and p != seat
            and sum(g)
            and sum(r)
            and not any(a * b for a, b in zip(g, r)),
            "offer geometry",
        )
        require(
            len(offer["trace_before"]) == 64 and 0 <= offer["turn"] <= data["turns"], "offer turn"
        )
        if offer["extra"] and candidate:
            require(sum(r) == 1 and sum(g) in (1, 2), "fallback price shape")
            forecasts = offer["predictions"]
            require(
                set(forecasts) == {"history", "terms", "prior"}, "missing forecast distribution"
            )
            for mode, predicted in price_forecasts(g, r).items():
                require(forecasts[mode] == predicted, ("mismatched fixed forecast", mode))
            if not offer["prefix_known"]:
                require(
                    forecasts["history"] == forecasts["terms"], "unknown-prefix fallback forecast"
                )
            for probabilities in offer["predictions"].values():
                require(
                    len(probabilities) == 5
                    and all(0 < p < 1 for p in probabilities)
                    and abs(sum(probabilities) - 1) < 1e-12,
                    "forecast distribution",
                )
        if not offer["accepted"]:
            require(not offer["newly_legal"] and offer["first_spend"] is None, "unexecuted spend")


def first_mismatch(a, b):
    left, right = a["offers"], b["offers"]
    for x, y in zip(left, right):
        if (x["turn"], key(x)) != (y["turn"], key(y)):
            return x, y
        require(
            x["trace_before"] == y["trace_before"] and x["accepted"] == y["accepted"],
            "same transaction followed different predivergence history",
        )
    require(
        len(left) == len(right) and a["trace"] == b["trace"] and a["winner"] == b["winner"],
        "missing divergent proposal or identical-trajectory winner",
    )
    return None


def check_case(row, spec, slot, stamp, panel, counts, changes):
    board, seat = row["board"], row["seat"]
    roles = ["planner"] * 3 if board % 2 == 0 else ["planner", "ore_wheat_sheep", "port"]
    i = (board + seat) % 3
    require(
        row["clockwise"] == slot["clockwise"] == roles[i:] + roles[:i]
        and row["chance"] == slot["chance"] == seed(198964309, board, seat)
        and row["layout"] == spec["layout"]
        and row["lock"] == stamp,
        "unmatched case or source",
    )
    arms = set(spec["arms"])
    if panel == "smoke" or (panel == "confirmation" and "terms" in arms):
        arms.add("prior")
    require(set(row["arms"]) == arms and len(row["setup"]) == 16, "arm or setup coverage")
    for name, data in row["arms"].items():
        check_offers(data, seat, name != "v5")
        counts["fixed_forecast_offer_rows"] += sum(o["extra"] for o in data["offers"])
        if name == "v5":
            require(not any(o["extra"] for o in data["offers"]), "v5 emitted fallback")
            continue
        extra = next((o for o in data["offers"] if o["extra"]), None)
        record = row["first_vs_v5"].get(name)
        if extra:
            require(
                record
                and record["turn"] == extra["turn"]
                and key(record["offer"]) == key(extra)
                and record["trace"] == extra["trace_before"],
                "missing v5 first change",
            )
        else:
            require(
                record is None and data["trace"] == row["arms"]["v5"]["trace"], "v5 trace drift"
            )
    for contrast in AUDITED_PAIRS:
        left, right = contrast.split("_minus_")
        if not {left, right} <= arms:
            require(contrast not in row["first_changes"], "unexpected contrast")
            continue
        changed = changes[contrast]
        changed["assignments"] += 1
        diff = first_mismatch(row["arms"][left], row["arms"][right])
        stored = row["first_changes"].get(contrast)
        require(bool(diff) == bool(stored), "changed-case presence")
        if diff:
            x, y = diff
            require(
                x["extra"]
                and y["extra"]
                and x["turn"] == y["turn"] == stored["turn"]
                and x["trace_before"] == y["trace_before"] == stored["trace"]
                and key(x) == key(stored["offers"][left])
                and key(y) == key(stored["offers"][right]),
                "first divergence terms or common state",
            )
            counts["verified_first_changes"] += 1
            changed["different"] += 1
            price = (x["give"], x["receive"]) != (y["give"], y["receive"])
            partner = x["recipient"] != y["recipient"]
            kind = (
                "resource_terms_and_partner"
                if price and partner
                else ("resource_terms_only" if price else "partner_only")
            )
            changed[kind] += 1
            for name, o in ((left, x), (right, y)):
                changed[(name, "accepted")] += o["accepted"]
                changed[(name, "subsequent_paid_newly_funded")] += (
                    o["first_spend"] in o["newly_legal"]
                )
            if "observation" in stored:
                check_changed_row(left, right, row, stored)
                counts["recomputed_ranked_menus"] += 1


def contrast_values(rows, contrast):
    left, right = contrast.split("_minus_")
    matched = [r for r in rows if left in r["arms"] and right in r["arms"]]
    groups = defaultdict(list)
    outcomes = Counter()
    for row in matched:
        a, b = int(row["arms"][left]["won"]), int(row["arms"][right]["won"])
        outcomes[(a, b)] += 1
        groups[row["board"]].append(a - b)
    if not groups:
        return None
    require(all(len(seats) == 4 for seats in groups.values()), "partial board")
    effects = np.array([sum(groups[b]) / 4 for b in sorted(groups)])
    interval = None
    if len(effects) > 1:
        # Process the same RNG stream in chunks to keep memory bounded on 525 boards.
        rng = np.random.default_rng(BOOT_SEED)
        draws = [
            effects[rng.integers(len(effects), size=(500, len(effects)))].mean(axis=1)
            for _ in range(40)
        ]
        interval = np.quantile(np.concatenate(draws), (0.025, 0.975)).tolist()
    return {
        "boards": len(groups),
        "assignments": len(matched),
        "left_wins": outcomes[1, 0] + outcomes[1, 1],
        "right_wins": outcomes[0, 1] + outcomes[1, 1],
        "delta": float(np.mean(effects)),
        "whole_board_ci95": interval,
        "whole_board_sd": float(np.std(effects, ddof=1)) if len(effects) > 1 else None,
        "outcomes": {
            "both": outcomes[1, 1],
            "neither": outcomes[0, 0],
            "left_only": outcomes[1, 0],
            "right_only": outcomes[0, 1],
        },
    }


def subgroup(rows, left, right):
    out = defaultdict(lambda: [0, 0, 0])
    for row in rows:
        if left not in row["arms"] or right not in row["arms"]:
            continue
        keys = [f"seat_{row['seat']}", "three_planners" if row["board"] % 2 == 0 else "mixed"]
        for k in keys:
            out[k][0] += 1
            out[k][1] += int(row["arms"][left]["won"])
            out[k][2] += int(row["arms"][right]["won"])
    return dict(sorted(out.items()))


class ArmTotals:
    def __init__(self):
        self.counts = Counter()
        self.first_paid = Counter()
        self.labels = Counter()
        self.probability_scores = defaultdict(lambda: np.zeros(4))
        self.board_scores = defaultdict(lambda: defaultdict(lambda: np.zeros(4)))
        self.top_bins = defaultdict(lambda: defaultdict(lambda: np.zeros(3)))
        self.latency_samples = []
        self.tracker_ms = []

    def record(self, board, run):
        per_board = self.board_scores[board]
        c = self.counts
        self.latency_samples.extend(run["latencies"])
        c["games"] += 1
        c["wins"] += run["won"]
        if "covered" in run:
            c["prefix_known_windows"] += run["covered"]
            self.tracker_ms.append(run["tracker_total_ms"])
        classes = (
            "BUILD_ROAD",
            "BUILD_SETTLEMENT",
            "BUILD_CITY",
            "BUY_DEVELOPMENT_CARD",
            "no_build",
        )
        for o in run["offers"]:
            c["sent"] += 1
            c["accepted"] += o["accepted"]
            c["fallback_sent"] += o["extra"]
            if not (o["extra"] and o["accepted"]):
                continue
            c["fallback_accepted"] += 1
            self.first_paid[o["first_spend"] or "none"] += 1
            c["first_paid_newly_funded"] += o["first_spend"] in o["newly_legal"]
            outcome = o["first_observed_build"]
            if outcome is None and run["turns"] == o["turn"]:
                c["censored_terminal"] += 1
                continue
            label = classes.index(outcome or "no_build")
            self.labels[classes[label]] += 1
            for name, p in o["predictions"].items():
                brier = sum((q - (i == label)) ** 2 for i, q in enumerate(p))
                top = max(range(len(p)), key=p.__getitem__) == label
                scores = [1, -math.log(p[label]), brier, top]
                self.probability_scores[name] += scores
                per_board[name] += scores
                self.top_bins[name][min(4, int(max(p) * 5))] += [1, max(p), top]

    def check(self, summary):
        c = self.counts
        for k in (
            "games",
            "wins",
            "sent",
            "accepted",
            "fallback_sent",
            "fallback_accepted",
            "first_paid_newly_funded",
        ):
            require(c[k] == summary[k], ("arm total", k))
        require(len(self.latency_samples) == summary["windows"], "proposal attempts")
        require(
            dict(self.first_paid) == summary["first_paid_after_accepted_extra"], "ensuing purchases"
        )
        require(
            np.allclose(
                np.percentile(self.latency_samples, (50, 95)),
                summary["proposal_ms_median_p95"],
                atol=1e-10,
            ),
            "latency percentiles",
        )
        if self.tracker_ms:
            require(
                c["prefix_known_windows"] == summary["prefix_known_windows"]
                and math.isclose(
                    math.fsum(self.tracker_ms), summary["tracker_ms_total"], rel_tol=1e-12
                ),
                "participant coverage and tracking latency",
            )
        else:
            require(
                summary["tracker_ms_total"] is None and summary["prefix_known_windows"] is None,
                "reference does not track public prefixes",
            )
        if not c["fallback_sent"]:
            require(summary["forecast_transfer"] is None, "unexpected calibration with no offers")
            return
        transfer = summary["forecast_transfer"]
        require(
            dict(self.labels) == transfer["labels"]
            and c["censored_terminal"] == transfer["censored_terminal"],
            "completed exchange labels",
        )
        for name, total in self.probability_scores.items():
            estimate = transfer["forecasts"][name]
            require(
                int(total[0]) == estimate["n"]
                and np.allclose(
                    total[1:] / total[0],
                    [estimate[k] for k in ("log_loss", "brier", "accuracy")],
                    rtol=1e-11,
                    atol=1e-12,
                ),
                ("forecast calibration", name),
            )
            bin_list = estimate["top_probability_bins"]
            require(
                sorted(x["lower"] for x in bin_list) == sorted(i / 5 for i in self.top_bins[name]),
                ("calibration bins missing or duplicated", name),
            )
            for saved_bin in bin_list:
                size, p, accuracy = self.top_bins[name][round(5 * saved_bin["lower"])]
                require(
                    int(size) == saved_bin["count"]
                    and np.allclose(
                        [p / size, accuracy / size],
                        [saved_bin["mean_probability"], saved_bin["accuracy"]],
                        atol=1e-12,
                    ),
                    ("top probability bin", name),
                )
        if not self.probability_scores or len(self.board_scores) == 1:
            require(transfer["same_deals_paired_differences"] == {}, "calibration cluster count")
            return
        # For the same completed deal all three forecasts share a denominator,
        # so sum the pairwise differences first, then divide each bootstrap draw.
        orders = (("history", "terms"), ("history", "prior"), ("terms", "prior"))
        matrix = []
        for b in sorted(self.board_scores):
            scores = self.board_scores[b]
            matrix.append(
                [scores["history"][0], *(v for a, c in orders for v in (scores[a] - scores[c])[1:])]
            )
        values = np.asarray(matrix)
        rng = np.random.default_rng(198964302)
        chunks = []
        for _ in range(100):
            indices = rng.integers(len(values), size=(200, len(values)))
            summed = values[indices].sum(axis=1)
            nonempty = summed[summed[:, 0] > 0]
            chunks.append(nonempty[:, 1:] / nonempty[:, 0, None])
        bounds = np.quantile(np.concatenate(chunks), (0.025, 0.975), axis=0)
        mean = values[:, 1:].sum(axis=0) / values[:, 0].sum()
        for i, (a, c) in enumerate(orders):
            report = transfer["same_deals_paired_differences"][f"{a}_minus_{c}"]
            for j, name in enumerate(("log_loss", "brier", "accuracy")):
                index = 3 * i + j
                require(
                    np.allclose(bounds[:, index], report[name]["whole_board_ci95"], atol=1e-11)
                    and math.isclose(mean[index], report[name]["difference"], abs_tol=1e-12),
                    ("same-board paired transfer interval", a, c, name),
                )


def focal_metrics(record):
    return normalized(
        {
            k: v
            for k, v in record.items()
            if k not in {"latencies", "tracker_total_ms", "setup", "rolls", "windows"}
        }
    )


class LoggedGame(Table):
    """Collect every original window in one physical terminal trajectory, without any fork."""

    def __init__(self, board, slot, name):
        super().__init__(board, slot, [name])
        self.ordinary[self.seat] = self.active[name]
        self.named = name
        self.decisions = {}

    def focal_window(self, view):
        by_name, protected, prefix = super().focal_window(view)
        offer = by_name[self.named]
        self.decisions[view.context.turn_number] = (
            self.history.hexdigest(),
            normalized(raw_offer(offer)) if offer else None,
            prefix,
            sha256(encode(observation_to_dict(view))).hexdigest(),
        )
        return by_name, protected, prefix


def replay(row, spec, slot):
    board, seat = row["board"], row["seat"]
    original = reference.parent
    original.BOARDS = reference.BOARDS
    ref = normalized(original.game(board, slot, "baseline"))
    require(focal_metrics(row["arms"]["v5"]) == focal_metrics(ref), "standalone original v5")
    require(row["setup"] == ref["setup"], "standalone v5 setup")
    learned = normalized(original.game(board, slot, "learned"))
    require(
        all(learned[k] == row["arms"]["learned"][k] for k in ("won", "winner", "turns", "trace")),
        "standalone original learned implementation",
    )
    windows = {}
    stable = {"v5": sha256(encode(focal_metrics(ref))).hexdigest()}
    for name in sorted(set(row["arms"]) - {"v5"}):
        table = LoggedGame(board, slot, name)
        actual = normalized(play(table, {}, ref, {})[name])
        require(actual["setup"] == ref["setup"], "solo-arm setup")
        n = min(len(actual["rolls"]), len(ref["rolls"]))
        require(n > 0 and actual["rolls"][:n] == ref["rolls"][:n], "solo-arm dice")
        require(
            focal_metrics(actual) == focal_metrics(row["arms"][name]),
            ("solo-arm result", board, seat, name),
        )
        require(
            len(actual["latencies"]) == len(row["arms"][name]["latencies"]), "timed-window count"
        )
        stable[name] = sha256(encode(focal_metrics(actual))).hexdigest()
        windows[name] = table.decisions
    for contrast in AUDITED_PAIRS:
        left, right = contrast.split("_minus_")
        if left not in windows or right not in windows:
            continue
        first = None
        for turn in sorted(windows[left].keys() | windows[right].keys()):
            a, b = windows[left][turn], windows[right][turn]
            require(
                a[0] == b[0] and a[2:] == b[2:],
                "different public input before first divergent offer",
            )
            if a[1] != b[1]:
                first = (turn, a, b)
                break
        saved = row["first_changes"].get(contrast)
        require(bool(first) == bool(saved), "standalone divergence")
        if first:
            turn, a, b = first
            require(
                saved["prefix"] == normalized(a[2])
                and saved["trace"] == a[0]
                and saved["turn"] == turn
                and saved["offers"] == {left: a[1], right: b[1]},
                "standalone changed public prefix and terms",
            )
            if "observation" in saved:
                require(
                    sha256(encode(saved["observation"])).hexdigest() == a[3],
                    "standalone actor view",
                )
    return {
        "board": board,
        "seat": seat,
        "lineup": row["clockwise"],
        "standalone_arm_sha256": stable,
        "fresh_terminal_games": len(row["arms"]) + 1,
        "extra_baseline_check": "original learned proposer and ordinary-game runner reproduced terminal trace",
    }


def check_panel(panel, manifest, stamp, *, do_replay=True):
    folder = GAME / panel
    path = folder / "cases.jsonl.gz"
    saved = read(folder / "summary.json")
    selected = {int(b): s for b, s in manifest.items() if s["panel"] == panel}
    expected = [(b, seat) for b in sorted(selected) for seat in range(4)]
    counts = Counter()
    changes = defaultdict(Counter)
    arm_totals = defaultdict(ArmTotals)
    keys = []
    slim = []
    repeats = []
    with gzip.open(path, "rt") as stream:
        for line in stream:
            row = json.loads(line)
            b, s = row["board"], row["seat"]
            spec = selected[b]
            slot = next(x for x in spec["slots"] if x["seat"] == s)
            check_case(row, spec, slot, stamp, panel, counts, changes)
            for arm, run in row["arms"].items():
                arm_totals[arm].record(b, run)
            keys.append((b, s))
            slim.append(
                {
                    "board": b,
                    "seat": s,
                    "arms": {n: {"won": a["won"]} for n, a in row["arms"].items()},
                }
            )
            if do_replay and (b, s) in FIRST_REPLAYS.get(panel, []):
                repeats.append(replay(row, spec, slot))
    require(keys == expected, (panel, "missing, duplicate, unordered or extra assignments"))
    require(
        saved["assignments"] == len(slim)
        and saved["boards"] == len(selected)
        and saved["arm_games"] == sum(len(r["arms"]) for r in slim),
        "panel counts",
    )
    require(set(saved["first_changed"]) == set(changes), "first-change contrast coverage")
    for name, c in changes.items():
        result = saved["first_changed"][name]
        require(
            c["assignments"] == result["assignments"] and c["different"] == result["different"],
            ("changed process", name),
        )
        for kind in ("resource_terms_only", "partner_only", "resource_terms_and_partner"):
            require(c[kind] == result["kind"].get(kind, 0), ("first divergence reason", name, kind))
        for arm in name.split("_minus_"):
            for k in ("accepted", "subsequent_paid_newly_funded"):
                require(
                    c[(arm, k)] == result["at_first_difference"][arm].get(k, 0),
                    ("first divergence outcome", name, arm, k),
                )
    contrasts = {}
    for name in PAIRS:
        actual = contrast_values(slim, name)
        checked = saved["contrasts"].get(name)
        require(bool(actual) == bool(checked), ("contrast coverage", panel, name))
        if not actual:
            continue
        for k in (
            "boards",
            "assignments",
            "left_wins",
            "right_wins",
            "delta",
            "whole_board_ci95",
            "whole_board_sd",
        ):
            require(
                actual[k] == checked[k],
                ("independent contrast", panel, name, k, actual[k], checked[k]),
            )
        require(actual["outcomes"] == checked["discordance"], ("discordant outcomes", name))
        actual["by_seat_and_pool_n_left_right"] = subgroup(slim, *name.split("_minus_"))
        for seat, saved_seat in enumerate(checked["by_seat"]):
            n, a, b = actual["by_seat_and_pool_n_left_right"][f"seat_{seat}"]
            require(
                saved_seat
                == {
                    "seat": seat,
                    "games": n,
                    "left_wins": a,
                    "right_wins": b,
                    "delta": (a - b) / n,
                },
                ("seat subgroup", name, seat),
            )
        for parity, pool in enumerate(("all_v5", "hybrid")):
            pp = contrast_values([r for r in slim if r["board"] % 2 == parity], name)
            pc = checked["by_pool"][pool]
            require(bool(pc) == bool(pp), "pool coverage")
            if pp:
                pp["discordance"] = pp.pop("outcomes")
                require(pp == pc, ("independent pool contrast and interval", name, pool))
        contrasts[name] = actual
    arms = {}
    for arm in sorted({a for row in slim for a in row["arms"]}):
        included = [r for r in slim if arm in r["arms"]]
        wins = sum(r["arms"][arm]["won"] for r in included)
        arm_totals[arm].check(saved["arms"][arm])
        arms[arm] = {"games": len(included), "wins": wins}
    result = {
        "assignments": len(keys),
        "boards": len(selected),
        "arm_results": arms,
        "contrasts": contrasts,
        "case_checks": dict(counts),
        "replayed": repeats,
        "cases_sha256": digest(path),
        "summary_sha256": digest(folder / "summary.json"),
    }
    if panel == "confirmation":
        common_boards = set(range(198966000, 198966128))
        actual_boards = {r["board"] for r in slim if "prior" in r["arms"]}
        require(
            actual_boards == common_boards, "five-arm panel must use the sealed first 128 boards"
        )
        subset = [r for r in slim if r["board"] in common_boards]
        common_arms = {"v5", "learned", "full", "terms", "prior"}
        require(
            all(r["arms"].keys() == common_arms for r in subset), "incomplete five-arm comparison"
        )
        attribution = {
            "boards": len(common_boards),
            "assignments": len(subset),
            "wins": {arm: sum(r["arms"][arm]["won"] for r in subset) for arm in common_arms},
            "vs_learned": {},
        }
        for arm in ("full", "terms", "prior"):
            stats = contrast_values(subset, f"{arm}_minus_learned")
            stats["discordance"] = stats.pop("outcomes")
            attribution["vs_learned"][arm] = stats
        require(
            attribution == saved["attribution_panel"],
            "independent five-arm panel aggregates or intervals",
        )
        result["attribution_panel"] = attribution
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", choices=("smoke", "pilot", "confirmation", "all"), default="all")
    parser.add_argument("--skip-replays", action="store_true")
    args = parser.parse_args()
    stamp, manifest = confirm_source()
    panels = ("smoke", "pilot", "confirmation") if args.panel == "all" else [args.panel]
    for panel in panels:
        result = check_panel(panel, manifest, stamp, do_replay=not args.skip_replays)
        result["inference_lock_sha256"] = stamp
        outfile = HERE / f"{panel}-verification.json"
        if args.skip_replays:
            print(json.dumps(result["case_checks"]), flush=True)
        else:
            outfile.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
            print(f"Verified {panel}, {result['assignments']} assignments", flush=True)


if __name__ == "__main__":
    main()
