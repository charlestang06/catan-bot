"""Validate and contrast the four first-placement policies on complete paired boards."""

from __future__ import annotations

import argparse
from collections import defaultdict
from functools import lru_cache
from hashlib import blake2b, sha256
import json
from pathlib import Path
from statistics import mean

import numpy as np


ARMS = ("recipe", "slate4", "recipe5", "fallback5")
COMPARISONS = (("fallback5", "slate4"), ("fallback5", "recipe5"), ("recipe5", "slate4"),
               ("slate4", "recipe"), ("fallback5", "recipe"))
DRAFT_ORDER = (0, 1, 2, 3, 3, 2, 1, 0)
LINEUP = ("heuristic", "ore_wheat_sheep", "port")
KINDS = ("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD")
POINT_KINDS = ("BUILD_SETTLEMENT", "BUILD_CITY")
RESOURCE_ORDER = ("WOOD", "BRICK", "SHEEP", "WHEAT", "ORE")
ROLL_TIMES = ("first_spend_roll", "first_point_roll", "second_point_roll")


def load(path):
    return json.loads(path.read_text())


def outcome(case, arm):
    return case["outcomes"][case["arms"][arm]["branch"]]


def public_board(case):
    return case["root"]["observation"]["board"]


def tile_supply(board, resource):
    return sum(6 - abs(7 - tile["number"]) for tile in board["tiles"] if tile["resource"] == resource)


def tournament_supply(case):
    board = public_board(case)
    return 12 <= tile_supply(board, "WHEAT") <= 14 and 9 <= tile_supply(board, "ORE") <= 12


def timestamp(rows, pred):
    return next((row["roll"] for row in rows if pred(row)), None)


def independent_target(case, arm, target):
    """Check public geometry, then count ownership and unique discounts for this one named site."""
    recorded = case["arms"][arm]
    board = public_board(case)
    site_owners = {target_id: seat for seat, kind, target_id in recorded["setup"] if kind == KINDS[0]}
    own = {v for v, seat in site_owners.items() if seat == case["seat"]}
    blocked = target in site_owners or any(target in edge and own_or_rival in edge
                                            for edge in board["edges"] for own_or_rival in site_owners)
    data = {"target": target, "port": None, "owned_at_setup": False, "open_after_setup": False,
            "one_road_reachable": False, "settled_roll": None, "harbor_settled_roll": None,
            "eligible_trade_roll": None, "attributable_trade_roll": None}
    if target is None:
        return data
    data["owned_at_setup"] = target in own
    data["open_after_setup"] = not blocked
    start = recorded["first_site"]
    edge = board["edges"][recorded["nominal_roads"][0]]
    middle, = (v for v in edge if v != start)
    occupied_edges = {target_id for _, kind, target_id in recorded["setup"] if kind == KINDS[1]}
    extension = sorted((middle,target))
    data["one_road_reachable"] = (not blocked and middle not in set(site_owners) - own and
                                  extension in board["edges"] and board["edges"].index(extension) not in occupied_edges)
    events = outcome(case, arm)
    settlements = [s for s in events["spends"] if s["kind"] == "BUILD_SETTLEMENT"]
    data["settled_roll"] = 0 if target in own else timestamp(settlements, lambda s: s["target"] == target)
    port = next((p for p in board["ports"] if target in p["vertices"]), None)
    if port:
        vertices = sorted(port["vertices"])
        data["port"] = {**port, "vertices": vertices}
        data["harbor_settled_roll"] = (0 if set(vertices) & own else
                                      timestamp(settlements, lambda s: s["target"] in vertices))
        data["eligible_trade_roll"] = timestamp(events["trades"], lambda s: vertices in s["ports"])
        data["attributable_trade_roll"] = timestamp(events["trades"], lambda s: [vertices] == s["ports"])
    return data


def validate_case(case, domain):
    seat, board = case["seat"], public_board(case)
    choice = case["selection"]
    assert case["domain"] == domain and case["table"] == "hybrid"
    exogenous_seed = int.from_bytes(blake2b(f"{case['board']}:{domain}:{seat}".encode(),digest_size=8).digest())
    assert case["chance_seed"] == exogenous_seed
    lineup_offset = (case["board"] + seat) % len(LINEUP)
    assert tuple(case["opponents_clockwise"]) == LINEUP[lineup_offset:] + LINEUP[:lineup_offset]
    reference_trace = case["arms"]["recipe"]["setup"]
    branches = {case["arms"][arm]["branch"] for arm in ARMS}
    assert set(case["outcomes"]) == branches
    common_length = min(len(g["rolls"]) for g in case["outcomes"].values())
    assert common_length > 0
    common = outcome(case, "recipe")["rolls"][:common_length]
    view = case["root"]["observation"]
    assert view["player_id"] == seat
    legal = {a["target"] for a in view["legal_actions"]}
    four = choice["slate4"]
    assert len(four) == len(set(four)) == 4 and set(four) <= legal
    assert set(choice["arms"]) == set(ARMS)
    details = choice["candidates"]
    assert {int(v) for v in details} == legal
    original_menu = [a["target"] for a in view["legal_actions"]]
    remaining = sorted((v for v in original_menu if v not in four),
                       key=lambda v: details[str(v)]["recipe"], reverse=True)
    assert choice["recipe_extra"] == remaining[0]
    assert choice["fallback_extra"] == max(remaining, key=lambda v: details[str(v)]["fallback_value"])
    assert choice["arms"]["recipe"] == max(four, key=lambda v: details[str(v)]["recipe"])
    for arm, candidates in (("slate4", four),
                            ("recipe5", four + [choice["recipe_extra"]]),
                            ("fallback5", four + [choice["fallback_extra"]])):
        assert choice["arms"][arm] == max(candidates, key=lambda v: details[str(v)]["score"])
    assert choice["arms"]["slate4"] in four and choice["arms"]["recipe"] in four
    for arm, key in (("recipe5", "recipe_extra"), ("fallback5", "fallback_extra")):
        assert choice[key] in legal - set(four)
        assert choice["arms"][arm] in (choice["arms"]["slate4"], choice[key])
    if choice["recipe_extra"] == choice["fallback_extra"]:
        assert choice["arms"]["recipe5"] == choice["arms"]["fallback5"]
    for arm in ARMS:
        assignment, result = case["arms"][arm], outcome(case, arm)
        nominal, actual = assignment["nominal_setup"], assignment["setup"]
        assert len(actual) == len(nominal) == 16
        assert [entry[0] for entry in actual] == [actor for actor in DRAFT_ORDER for _ in KINDS]
        assert [entry[1] for entry in actual] == list(KINDS) * 8
        assert actual[:2*seat] == nominal[:2*seat] == reference_trace[:2*seat]
        assert assignment["first_site"] == choice["arms"][arm] == assignment["nominal_pair"][0]
        if seat != 3:
            assert actual == nominal
        sites = [v for actor,kind,v in actual if actor == seat and kind == KINDS[0]]
        roads = [v for actor,kind,v in actual if actor == seat and kind == KINDS[1]]
        assert sites == assignment["pair"] and roads == assignment["roads"]
        assert dict(zip(sites,roads,strict=True)) == dict(zip(assignment["nominal_pair"],assignment["nominal_roads"],strict=True))
        grant = [0]*5
        for tile, nodes in zip(board["tiles"], board["tile_vertices"], strict=True):
            if sites[-1] in nodes and tile["number"]:
                grant[RESOURCE_ORDER.index(tile["resource"])] += 1
        assert assignment["grant"] == grant
        serial = json.dumps(actual,sort_keys=True,separators=(",", ":")).encode()
        assert sha256(serial).hexdigest() == assignment["branch"]
        assert result["chance_seed"] == exogenous_seed and result["rolls"][:common_length] == common
        assert result["winner"] in range(4) and result["won"] == (result["winner"]==seat)
        assert not result["won"] or result["focal_vp"] >= 10
        point_times = [s["roll"] for s in result["spends"] if s["kind"] in POINT_KINDS]
        assert result["first_spend_roll"] == (result["spends"][0]["roll"] if result["spends"] else None)
        assert result["first_point_roll"] == (point_times[0] if point_times else None)
        assert result["second_point_roll"] == (point_times[1] if len(point_times)>1 else None)
        target = assignment["candidate_target"]
        assert independent_target(case,arm,target["target"]) == target


@lru_cache
def cluster_draws(board_count):
    return np.random.default_rng(198807).integers(board_count,size=(20000,board_count))


def board_interval(cases, values):
    groups = defaultdict(list)
    for case,value in zip(cases, values, strict=True):
        groups[case["board"]].append(value)
    board_values = np.asarray([mean(v) for _,v in sorted(groups.items())])
    return {"mean": float(np.mean(board_values)), "boards": len(board_values),
            "bootstrap_95": (np.quantile(board_values[cluster_draws(len(groups))].mean(axis=1),
                                         [.025,.975]).tolist() if len(groups) >= 8 else None)}


def win(case, arm):
    return int(outcome(case,arm)["won"])


def capped(value, maximum):
    return min(maximum, value if value is not None else maximum)


def summary_comparison(cases, arm, comparator):
    values = [win(c,arm)-win(c,comparator) for c in cases]
    changed_cases = [c for c in cases if c["arms"][arm]["branch"] != c["arms"][comparator]["branch"]]
    return {
        **board_interval(cases, values),
        "assignments":len(cases),"won_by_arm_alone":values.count(1),"won_by_comparator_alone":values.count(-1),
        "changed_nominal_first":sum(c["arms"][arm]["first_site"] != c["arms"][comparator]["first_site"] for c in cases),
        "changed_ordered_first":sum(c["arms"][arm]["pair"][0] != c["arms"][comparator]["pair"][0] for c in cases),
        "changed_unordered_pair":sum(set(c["arms"][arm]["pair"]) != set(c["arms"][comparator]["pair"]) for c in cases),
        "changed_complete_setup":len(changed_cases),
        "wins_on_changed_setups":[sum(win(c,k) for c in changed_cases) for k in (arm,comparator)],
    }


def timing_summary(cases, arm, field):
    values = [outcome(c,arm)[field] for c in cases]
    return {"observed":sum(v is not None for v in values),
            "by_roll":{str(n):sum(v is not None and v<=n for v in values) for n in (16,32,64)},
            "capped_mean_by_roll":{str(n):mean(capped(v,n) for v in values) for n in (32,64)}}


def target_counts(targets):
    return {
        "assignments":len(targets),
        "target_named":sum(t["target"] is not None for t in targets),
        "port_named":sum(t["port"] is not None for t in targets),
        "open_after_setup":sum(t["open_after_setup"] for t in targets),
        "reachable_with_one_more_road":sum(t["one_road_reachable"] for t in targets),
        "harbor_at_setup":sum(t["harbor_settled_roll"] == 0 for t in targets),
        "harbor_acquired_post_setup":sum((t["harbor_settled_roll"] or 0)>0 for t in targets),
        "harbor_owned_anytime":sum(t["harbor_settled_roll"] is not None for t in targets),
        "eligible_discount_games":sum(t["eligible_trade_roll"] is not None for t in targets),
        "unique_discount_games":sum(t["attributable_trade_roll"] is not None for t in targets),
        "unique_discount_by_roll_32":sum(t["attributable_trade_roll"] is not None and t["attributable_trade_roll"]<=32 for t in targets),
    }


def percentiles(values):
    p = np.percentile(values,[50,95])
    return {"median":float(p[0]),"p95":float(p[1]),"n":len(values)}


def arm_summary(cases, arm):
    selected_extra = {"recipe5":"recipe_extra","fallback5":"fallback_extra"}.get(arm)
    return {
        "wins":sum(win(c,arm) for c in cases),
        "predicted_road_matches_live":sum(
            c["selection"]["candidates"][str(c["arms"][arm]["first_site"])]["road"] ==
            c["arms"][arm]["nominal_roads"][0] for c in cases),
        "selected_extra":(sum(c["selection"]["arms"][arm]==c["selection"][selected_extra] for c in cases)
                          if selected_extra else None),
        "seat4_reordered":sum(c["seat"]==3 and c["arms"][arm]["pair"]!=c["arms"][arm]["nominal_pair"] for c in cases),
        "own_named_target":target_counts([c["arms"][arm]["candidate_target"] for c in cases]),
        "timing":{field:timing_summary(cases,arm,field) for field in ROLL_TIMES},
        "decision_ms":percentiles([c["live_recipe_ms"] if arm=="recipe" else c["selection"]["arm_ms"][arm] for c in cases]),
    }


def nomination_coverage(cases):
    # Only public prediction records enter this diagnostic. The common score
    # need not predict real wins, so this is coverage under that score alone.
    values = {arm:{"beat_four":0,"attained_full_best_when_four_beaten":0,"named_port":0}
              for arm in ("recipe_extra","fallback_extra")}
    any_upgrade = both_missed = 0
    for case in cases:
        choice = case["selection"]
        options = choice["candidates"]
        four_score = options[str(choice["arms"]["slate4"])]["score"]
        full_best = max(c["score"] for c in options.values())
        offered = {}
        for name, stats in values.items():
            extra = options[str(choice[name])]
            stats["named_port"] += extra["target_port"] is not None
            stats["beat_four"] += extra["score"] > four_score
            stats["attained_full_best_when_four_beaten"] += extra["score"] == full_best and full_best > four_score
            offered[name] = extra["score"]
        any_upgrade += full_best > four_score
        both_missed += full_best > four_score and max(offered.values()) <= four_score
    return {"assignments":len(cases),"some_unoffered_site_beats_four":any_upgrade,
            "both_nominees_miss_all_improvements":both_missed,**values}


def cross_target_summary(cases):
    # Use the SAME port identified by the selected extra site, even on control
    # continuations which chose a different site or other end of that harbor.
    cohort = [c for c in cases if c["selection"]["arms"]["fallback5"] == c["selection"]["fallback_extra"]
              and c["arms"]["fallback5"]["candidate_target"]["port"] is not None]
    return {arm:target_counts([independent_target(c,arm,c["arms"]["fallback5"]["candidate_target"]["target"])
                                for c in cohort]) for arm in ARMS}


def short_summary(cases):
    return {"boards":len({c["board"] for c in cases}),"assignments":len(cases),
            "wins":{a:sum(win(c,a) for c in cases) for a in ARMS},
            "selected_fallback_extra":sum(c["selection"]["arms"]["fallback5"] == c["selection"]["fallback_extra"] for c in cases),
            "selected_recipe_extra":sum(c["selection"]["arms"]["recipe5"] == c["selection"]["recipe_extra"] for c in cases),
            "distinct_nominees":sum(c["selection"]["recipe_extra"] != c["selection"]["fallback_extra"] for c in cases),
            "paired":{a+"_vs_"+b:summary_comparison(cases,a,b) for a,b in COMPARISONS}}


def site_label(board, site):
    return [[tile["resource"],tile["number"]] for tile,nodes in zip(
        board["tiles"],board["tile_vertices"],strict=True) if site in nodes]


def case_index(cases):
    changed = [c for c in cases if c["arms"]["fallback5"]["branch"] != c["arms"]["slate4"]["branch"]]
    examples = {}
    for label,subset in (("first_change",changed),("first_gain",[c for c in changed if win(c,"fallback5")>win(c,"slate4")]),
                         ("first_loss",[c for c in changed if win(c,"fallback5")<win(c,"slate4")])):
        if subset:
            c = subset[0]
            examples[label] = {"board":c["board"],"seat":c["seat"]+1,
                "slate":c["selection"]["slate4"],"ordinary_extra":c["selection"]["recipe_extra"],
                "targeted_extra":c["selection"]["fallback_extra"],
                "arms":{arm:{"first":c["arms"][arm]["first_site"],"pair":c["arms"][arm]["pair"],
                             "first_faces":site_label(public_board(c), c["arms"][arm]["first_site"]),
                             "second_faces":site_label(public_board(c), c["arms"][arm]["nominal_pair"][1]),
                             "recipe_score":c["selection"]["candidates"][str(c["arms"][arm]["first_site"])]["recipe"],
                             "fallback_score_bonus":c["selection"]["candidates"][str(c["arms"][arm]["first_site"])]["fallback_value"],
                             "winner":outcome(c,arm)["winner"]+1,"focal_vp":outcome(c,arm)["focal_vp"],
                             "target":c["arms"][arm]["candidate_target"],
                             "spend_roll":outcome(c,arm)["first_spend_roll"],
                             "point_roll":outcome(c,arm)["first_point_roll"]} for arm in ARMS}}
    return examples


def analyze(folder):
    manifest = load(folder/"manifest.json")
    protocol, role = manifest["protocol"], manifest["role"]
    boards = protocol[role+"_boards"]
    rows = sorted((load(p) for p in (folder/"cases").glob("*.json")),key=lambda c:(c["board"],c["seat"]))
    assert [(c["board"],c["seat"]) for c in rows] == [(b,s) for b in sorted(boards) for s in range(4)]
    assert manifest["engine"]["commit"]==protocol["engine"]
    completion = load(folder/"completion.json")
    assert completion["unique_continuations"]==sum(len(c["outcomes"]) for c in rows)
    assert completion["games_executed"]==sum(c["games_executed"] for c in rows)
    assert completion["arm_outcomes"]==len(ARMS)*len(rows)
    for c in rows:
        validate_case(c,protocol["chance_domain"])
    report = {"role":role,**short_summary(rows),"played":completion,
              "arm_metrics":{a:arm_summary(rows,a) for a in ARMS},
              "targets_on_selected_fallback_port":cross_target_summary(rows),
              "public_score_coverage":nomination_coverage(rows),
              "by_seat":{str(s+1):short_summary([c for c in rows if c["seat"]==s]) for s in range(4)},
              "paired_rolling_tempo":{},
              "selection_wall_ms":percentiles([c["selection_wall_ms"] for c in rows]),
              "seat4_order_ms_by_arm":{a:percentiles([c["arms"][a]["order_ms"] for c in rows if c["seat"]==3]) for a in ARMS},
              "cases":case_index(rows)}
    for a,b in COMPARISONS:
        report["paired_rolling_tempo"][a+"_vs_"+b] = {
            field:board_interval(rows,[capped(outcome(c,a)[field],32)-capped(outcome(c,b)[field],32) for c in rows])
            for field in ROLL_TIMES}
    if role == "stratified":
        strata={k:[c for c in rows if c["board"] in ids] for k,ids in protocol["cohorts"].items()}
        assert all(tournament_supply(c) for c in strata["tournament_supply"])
        assert all(tile_supply(public_board(c),"WHEAT")<12 or tile_supply(public_board(c),"ORE")<9 for c in strata["scarce"])
    else:
        strata={k:[c for c in rows if tournament_supply(c)==is_band] for k,is_band in (("tournament_supply",True),("outside_band",False))}
    report["by_supply"]={k:short_summary(v) for k,v in strata.items() if v}
    if role=="fresh":
        usage = report["arm_metrics"]["fallback5"]["selected_extra"]
        delta=report["wins"]["fallback5"]-report["wins"]["slate4"]
        report["confirmation_gate"]={
            "eight_extra_selections":usage>=8,"gain_two_vs_slate4":delta>=2,
            "beat_recipe5":report["wins"]["fallback5"]>report["wins"]["recipe5"],
            "beat_recipe":report["wins"]["fallback5"]>report["wins"]["recipe"]}
        report["confirmation_gate"]["pass"]=all(report["confirmation_gate"].values())
    if role=="confirmation":
        report["promotion_gate"] = all(report["paired"]["fallback5_vs_"+b]["bootstrap_95"][0] > 0 for b in ("slate4","recipe"))
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    args=parser.parse_args()
    summary=analyze(args.folder)
    (args.folder/"analysis.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print(summary["role"],summary["played"],summary["wins"],summary.get("confirmation_gate"))
