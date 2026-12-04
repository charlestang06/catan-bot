"""Trace the transferred site on the original dice tape for board 811303033."""

import argparse
import json
import runpy
from pathlib import Path

from colonist_rl.planner.public_turn_planner import PlannedStep
from colonist_rl.planner.race_to_ten import _PublicRace
from colonist_rl.settlement_sites import connected_settlement_sites, settlement_exclusion
from tools.fast_paired_study import _configure_worker

HERE = Path(__file__).resolve().parent
FOLLOW = runpy.run_path(str(HERE / "study.py"))
ROADS = FOLLOW["roads"]
VERSIONS = {193, 194, 237, 238, 239, 260, 261, 380}


def describe(action):
    if action is None:
        return None
    move = {"kind": action.kind, "target": action.target}
    if action.kind == "MARITIME_TRADE":
        move.update(give=action.give, receive=action.receive)
    return move


class TraceSite(FOLLOW["CompletedWithSite"]):
    def __init__(self):
        super().__init__()
        self.consulted = {}
        self.key_menus = []
        self.legal_connector_versions = []
        self.legal_site_versions = []
        self.direct_purchase = None

    def _plan_destination(self, view, action):
        self.consulted[view.context.version] = describe(action)
        return super()._plan_destination(view, action)

    def act(self, view):
        version = view.context.version
        plan = self.destination_plan
        before = plan.target
        action = super().act(view)
        if version < 193:
            return action
        assert (plan.target, plan.route, plan.source) == (48, (65,), "expansion")
        assert 48 not in settlement_exclusion(view.board, view.buildings)
        site = next(
            (a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT" and a.target == 48), None
        )
        edge = next(
            (a for a in view.legal_actions if a.kind == "BUILD_ROAD" and a.target == 65), None
        )
        if site is not None:
            self.legal_site_versions.append(version)
        if edge is not None:
            self.legal_connector_versions.append(version)
        if version == 237:
            assert edge is not None
            race = _PublicRace(view)
            road = race._project_root(edge)
            assert road is not None
            line = race._play(road.state, road.holder, (PlannedStep("BUILD_SETTLEMENT", 48),))
            assert line is not None
            state, holder = line
            self.direct_purchase = {
                "version": version,
                "fundable_sequence": [["BUILD_ROAD", 65], ["BUILD_SETTLEMENT", 48]],
                "points_after": race.points(state, holder),
                "hand_after": state.hand,
            }
        if version in VERSIONS:
            own = view.own_victory_points
            peak = max(p.victory_points for p in view.players if p.player_id != view.player_id)
            self.key_menus.append(
                {
                    "turn": view.context.turn_number,
                    "version": version,
                    "points": own,
                    "rival_max": peak,
                    "hand": view.hand,
                    "target_before": before,
                    "target_after": plan.target,
                    "remaining_edges": plan.route,
                    "road_65_legal": edge is not None,
                    "site_48_legal": site is not None,
                    "site_48_connected": 48
                    in connected_settlement_sites(
                        view.board, view.buildings, view.roads, view.player_id
                    ),
                    "near_finish": own >= view.rules.victory_points - 3
                    or peak >= view.rules.victory_points - 1,
                    "funding_commitment": describe(self._economy.committed_action),
                    "destination_received": self.consulted.get(version),
                    "native_action": describe(action),
                }
            )
        return action


def report():
    freeze = json.loads((HERE / "freeze.json").read_bytes())
    assert ROADS.pin() == freeze["stock"]
    assert ROADS.sha((HERE / "study.py").read_bytes()) == freeze["inputs"]["study.py"]
    row = next(
        r
        for r in ROADS.read_rows(HERE / "independent-games.jsonl.gz")
        if r["board"] == 811303033 and r["future"] == 0
    )
    tracker = TraceSite()
    end, _, _ = ROADS.game({k: row[k] for k in ROADS.SLOT}, tracker)
    assert all(row[arm]["trace"] == end["trace"] for arm in ("edge_only", "remember"))
    key = {v["version"]: v for v in tracker.key_menus}
    assert set(key) == VERSIONS
    assert key[193]["native_action"]["target"] == 60 and key[193]["target_before"] == 40
    assert tracker.legal_connector_versions[0] == 237 and not tracker.legal_site_versions
    assert (
        key[237]["destination_received"] is None
        and key[237]["funding_commitment"] == key[237]["native_action"]
    )
    assert key[237]["native_action"]["give"] == (0, 4, 0, 0, 0) and key[237]["native_action"][
        "receive"
    ] == (0, 0, 0, 1, 0)
    assert not key[238]["road_65_legal"] and key[238]["native_action"] == {
        "kind": "BUILD_CITY",
        "target": 19,
    }
    assert tracker.direct_purchase["points_after"] == key[239]["points"] == 7
    for version, kind, target in ((260, "BUILD_SETTLEMENT", 52), (261, "BUILD_ROAD", 59)):
        e = key[version]
        assert e["road_65_legal"] and e["near_finish"] and not e["site_48_legal"]
        assert e["destination_received"] == e["native_action"] == {"kind": kind, "target": target}
    assert key[380]["native_action"]["target"] == 50 and end["winner"] == row["seat"]
    src = HERE.parents[3] / "src/colonist_rl/planner"
    return {
        "baseline": ROADS.BASE,
        "gameplay_digest": freeze["stock"]["game_sources"],
        "source_sha256": {
            p.name: ROADS.sha(p.read_bytes())
            for p in (src / "policy.py", src / "destination_followthrough.py", HERE / "study.py")
        },
        "board": row["board"],
        "seat": row["seat"],
        "trace": end["trace"],
        "winner": end["winner"],
        "turn": end["turn"],
        "key_menus": tracker.key_menus,
        "post_award_legal_road_65_versions": tracker.legal_connector_versions,
        "post_award_legal_site_48_versions": tracker.legal_site_versions,
        "available_two_purchase_line": tracker.direct_purchase,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check"))
    args = parser.parse_args()
    _configure_worker()
    data = report()
    path = HERE / "trace-site.json"
    if args.mode == "run":
        ROADS.dump(path, data)
    else:
        assert ROADS.encode(data) == ROADS.encode(json.loads(path.read_bytes()))
    print(data["trace"], data["available_two_purchase_line"])
