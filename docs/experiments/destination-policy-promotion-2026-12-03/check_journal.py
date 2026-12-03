"""Verify published paired results and count completed multi-edge settlement routes."""

import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
DOMAIN = 846105


def routes(game):
    """Follow each initially named ordered route through actual focal purchases."""
    moves = game["moves"]
    events = []
    seen_sites = set()
    for index, nomination in enumerate(moves):
        route = nomination.get("route", [])
        site = nomination.get("site")
        if (
            nomination["kind"] != "BUILD_ROAD"
            or nomination["phase"] == "setup"
            or site in seen_sites
            or len(route) < 2
            or nomination["action"] != route[0]
        ):
            continue
        seen_sites.add(site)
        built = [nomination]
        settled = None
        for event in moves[index + 1 :]:
            if (
                event["kind"] == "BUILD_ROAD"
                and len(built) < len(route)
                and event["action"] == route[len(built)]
            ):
                built.append(event)
            if event["kind"] == "BUILD_SETTLEMENT" and event["action"] == site:
                settled = event
                break
        events.append(
            {
                "site": site,
                "route": route,
                "paid_or_free": nomination["phase"],
                "first_turn": nomination["turn"],
                "completed_planned_edges": len(built) == len(route),
                "settled_after_all_edges": len(built) == len(route) and settled is not None,
                "built_edges": [[e["action"], e["turn"]] for e in built],
                "settlement_turn": settled["turn"] if settled else None,
            }
        )
    return events


def check():
    summary = json.loads((HERE / "summary.json").read_text())
    raw = gzip.decompress((HERE / "games.jsonl.gz").read_bytes())
    assert hashlib.sha256(raw).hexdigest() == summary["journal_sha256"]
    rows = [json.loads(line) for line in raw.splitlines()]
    boards = list(range(846105000, 846105016))
    assert len(rows) == 128
    assert {(r["board"], r["seat"], r["table"]) for r in rows} == {
        (board, seat, table)
        for board in boards
        for seat in range(4)
        for table in ("hybrid", "peer")
    }

    for table in ("all", "hybrid", "peer"):
        part = [r for r in rows if table == "all" or r["table"] == table]
        expected = summary["all"] if table == "all" else summary["by_lineup"][table]
        wins = {arm: [r[arm]["winner"] == r["seat"] for r in part] for arm in ("v6", "v7")}
        assert all(sum(wins[a]) == expected["wins"][a + "_wins"] for a in wins)
        delta = [int(b) - int(a) for a, b in zip(wins["v6"], wins["v7"], strict=True)]
        assert (delta.count(1), delta.count(-1)) == (
            expected["wins"]["gained"],
            expected["wins"]["lost"],
        )
        for arm in wins:
            vp = sum(min(10, r[arm]["scores"][r["seat"]]) for r in part)
            assert vp == expected["wins"][arm + "_capped_vp"]
        blocks = (
            np.array(
                [
                    sum(d for r, d in zip(part, delta, strict=True) if r["board"] == board)
                    for board in boards
                ]
            )
            * 100
            * len(boards)
            / len(part)
        )
        samples = np.random.default_rng(DOMAIN).integers(0, len(blocks), size=(20000, len(blocks)))
        assert np.allclose(
            np.percentile(blocks[samples].mean(axis=1), [2.5, 97.5]),
            expected["board_bootstrap_95_pp"],
        )

    opening = defaultdict(Counter)
    blocks = defaultdict(lambda: defaultdict(Counter))
    ratio_by_board = defaultdict(Counter)
    route_counts = Counter()
    reasons = Counter()
    first = None
    for r in rows:
        game = r["v7"]
        roads = [e for e in game["moves"] if e["kind"] == "BUILD_ROAD" and e["phase"] == "setup"]
        for order, road in zip(("first", "second"), roads, strict=True):
            site = road.get("site")
            if site is None:
                continue
            counts = Counter()
            counts["active_primary"] += 1
            counts["new_road_toward_primary"] += bool(
                road.get("route") and road["route"][0] == road["action"]
            )
            for arm in ("v6", "v7"):
                paid = any(
                    e["kind"] == "BUILD_SETTLEMENT" and e["phase"] == "paid" and e["action"] == site
                    for e in r[arm]["moves"]
                )
                counts[arm + "_exact_site_after_setup"] += paid
                used = sum(
                    e.get("exchange", {}).get("unique_site") == site for e in r[arm]["moves"]
                )
                counts[arm + "_games_used_unique_rate"] += used > 0
            opening[order].update(counts)
            blocks[order][r["board"]].update(counts)
        builds = {
            e["action"]: e["version"]
            for e in game["moves"]
            if e["kind"] == "BUILD_SETTLEMENT" and e["phase"] == "paid"
        }
        names = {}
        for e in game["moves"]:
            if (
                e["kind"] == "BUILD_ROAD"
                and e.get("site") is not None
                and e.get("route")
                and e["action"] == e["route"][0]
            ):
                names.setdefault(e["site"], e["version"])
        ratio_by_board[r["board"]].update(
            {
                "sites": len(names),
                "claims": sum(builds.get(site, -1) > when for site, when in names.items()),
            }
        )
        reasons.update(e["reason"] for e in game["moves"] if e.get("reason"))
        plans = routes(game)
        route_counts["multi_edge_sites"] += len(plans)
        route_counts["all_named_edges_built"] += sum(p["completed_planned_edges"] for p in plans)
        route_counts["all_edges_then_exact_site"] += sum(
            p["settled_after_all_edges"] for p in plans
        )
        route_counts["games_with_completed_multi_edge_site"] += any(
            p["settled_after_all_edges"] for p in plans
        )
        if first is None:
            completed = next((p for p in plans if p["settled_after_all_edges"]), None)
            if completed:
                first = {k: r[k] for k in ("board", "seat", "table")} | completed
    resamples = np.random.default_rng(DOMAIN).integers(0, len(boards), (20000, len(boards)))

    def ratios(by_board, numerator, denominator, subtract=None):
        selected = np.array([by_board[b][numerator] for b in boards])
        if subtract is not None:
            selected -= np.array([by_board[b][subtract] for b in boards])
        totals = np.array([by_board[b][denominator] for b in boards])
        values = 100 * selected[resamples].sum(axis=1) / totals[resamples].sum(axis=1)
        return {
            "point_pct": 100 * selected.sum() / totals.sum(),
            "whole_board_95_pct": np.percentile(values, [2.5, 97.5]).tolist(),
        }

    for order, by_board in blocks.items():
        opening[order]["exact_site_difference_pp"] = ratios(
            by_board, "v7_exact_site_after_setup", "active_primary", "v6_exact_site_after_setup"
        )
    return {
        "opening_active_sites": dict(opening),
        "nominated_site_claim_rate": ratios(ratio_by_board, "claims", "sites"),
        "multi_edge_routes": dict(route_counts),
        "first_completed_example": first,
        "recorded_reasons": dict(reasons),
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2, sort_keys=True))
