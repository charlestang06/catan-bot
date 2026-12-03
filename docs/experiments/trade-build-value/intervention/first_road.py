"""Replay the prespecified first full-offer root and follow its first paid road."""
import gzip
import json
from pathlib import Path
from unittest.mock import patch

import study
from colonist_rl.contracts import RESOURCES
from colonist_rl.settlement_sites import connected_settlement_sites
from colonist_rl.strategy_controller import _vertex_pips
from colonist_rl.planner.opening_portfolios import _port_ratios


def site_description(view, vertex, seat):
    pips = _vertex_pips(view, suppress_robber=True)[vertex]
    rates = _port_ratios(view, seat)
    return {
        "vertex": vertex,
        "touching_tiles": [
            {"resource":tile.resource,"number":tile.number,"robber":tile.id==view.robber_tile}
            for tile,vs in zip(view.board.tiles,view.board.tile_vertices,strict=True) if vertex in vs
        ],
        "unblocked_pips_by_resource": dict(zip(RESOURCES,pips,strict=True)),
        "ports": [{"resource":p.resource,"ratio":p.ratio} for p in view.board.ports if vertex in p.vertices],
        "bank_rates_already_owned": rates,
    }


def site_state(view, seat, vertices):
    connected = set(connected_settlement_sites(view.board, view.buildings, view.roads, seat))
    buildings = {b.vertex:b for b in view.buildings}
    status = {}
    for v in vertices:
        if v in buildings:
            status[str(v)] = {"owner":buildings[v].owner,"level":buildings[v].level}
        elif v in connected:
            status[str(v)] = "open_connected"
        else:
            status[str(v)] = "unoccupied_blocked"
    return status


class RoadAuditTape(study.InterventionTape):
    def __init__(self, env, tape_seed, seat, turn):
        super().__init__(env,tape_seed,seat,turn)
        self.audit = {"future_own_end_turns":[], "site_changes":[], "focal_actions":[]}
        self.new_vertices = ()
        self.last_status = None
        self.closed = False

    def step(self, env, view, action):
        result = super().step(env,view,action)
        if self.closed:
            return result
        actor, turn = view.player_id, view.context.turn_number
        after = result.observation
        if (turn == self.root_turn and actor == self.seat and action.kind == "BUILD_ROAD"
                and not view.context.free_roads and "road" not in self.audit):
            before_sites = set(connected_settlement_sites(view.board,view.buildings,view.roads,self.seat))
            after_sites = set(connected_settlement_sites(after.board,after.buildings,after.roads,self.seat))
            self.new_vertices = tuple(sorted(after_sites - before_sites))
            self.audit["road"] = {
                "turn":turn, "edge":action.target, "endpoints":view.board.edges[action.target],
                "before_connected":sorted(before_sites), "after_connected":sorted(after_sites),
                "new_sites":[site_description(after,v,self.seat) for v in self.new_vertices],
                "after_hand":list(after.hand) if after.player_id==self.seat else None,
                "immediate_native_settlement_targets":sorted(a.target for a in after.legal_actions
                                                            if a.kind=="BUILD_SETTLEMENT")
                if after.player_id == self.seat else None,
            }
        if actor == self.seat and (action.kind in study.PAID or action.kind == "END_TURN"):
            self.audit["focal_actions"].append({"turn":turn,"kind":action.kind,"target":action.target})
        if "road" in self.audit:
            status = site_state(after,self.seat,self.new_vertices)
            if status != self.last_status:
                self.audit["site_changes"].append({"turn":turn,"actor":actor,"kind":action.kind,
                                                   "target":action.target,"after":status})
            self.last_status = status
        if actor == self.seat and turn > self.root_turn and action.kind == "END_TURN":
            self.audit["future_own_end_turns"].append(turn)
            self.closed = len(self.audit["future_own_end_turns"]) == 2
        if result.terminated:
            self.closed = True
        if self.closed:
            self.audit["through_turn"] = turn
            self.audit["early_terminal"] = len(self.audit["future_own_end_turns"]) < 2
            self.audit["final_site_status"] = self.last_status
        return result


def run():
    plan = study.manifest()
    assert plan == json.loads((study.HERE/"manifest.json").read_bytes())
    study.reference.BOARDS["boards"].update(plan["boards"])
    with gzip.open(study.HERE/"roots.jsonl.gz","rt") as f:
        root = next(r for r in map(json.loads,f) if r["qualified"])
    with gzip.open(study.HERE/"cases.jsonl.gz","rt") as f:
        case = json.loads(next(f))
    slot = next(s for s in plan["boards"][str(root["board"])]["slots"] if s["seat"] == root["seat"])
    rebuilt, table, offers, prefix = study.origin(root["board"],slot)
    assert study.sha(rebuilt) == study.sha(root) == case["root_sha256"]
    output = {"board":root["board"],"seat":root["seat"],"turn":root["turn"],
              "root_sha256":study.sha(root),"offer":root["offers"]["full"],"tapes":[]}
    for experiment in case["tapes"]:
        audit_tapes = []
        def with_audit(*args):
            tape = RoadAuditTape(*args)
            audit_tapes.append(tape)
            return tape
        with patch.object(study, "InterventionTape", with_audit):
            result = study.continuation(table,rebuilt,offers,prefix,experiment["tape"],"full")
        result.pop("rolls")
        # The observer reads ordinary public views; unchanged terminal paths establish parity.
        assert result == experiment["arms"]["full"] and len(audit_tapes)==1
        audit = audit_tapes[0].audit
        assert audit["road"]["edge"] == 34 and result["first_paid"] == {"kind":"BUILD_ROAD","target":34}
        output["tapes"].append({"seed":experiment["tape"],"terminal_trace":result["trace"],**audit})
    study.write_json(study.HERE/"first-road.json", output)


if __name__ == "__main__":
    run()
