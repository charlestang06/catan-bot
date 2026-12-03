"""Observed road-direction choices and post-draft clearance, in audited replay geometry."""

from collections import Counter

from openings import geometry


def _blocked(vertex, occupied, neighbors):
    return vertex in occupied or any(w in occupied for w in neighbors[vertex])


def analyze_roads(row, picks):
    """One record per first-wave pick at a three-land-hex intersection.

    Port-capable means a legal target after one additional road touches any port.
    Exclusively inland means at least one legal target and every legal target
    touches three land hexes without a port. A desert counts as a land hex.
    """
    if len(picks) != 8:
        raise ValueError("Road options need eight audited setups")
    tiles, faces, neighbors, edges, _, ports = geometry(row["board"])
    buildings_end = {tuple(p["vertex"]):p["seat"] for p in picks}
    roads_end = {tuple(p["road"]):p["seat"] for p in picks}
    buildings, roads = {}, set()
    output = []
    for i,p in enumerate(picks[:4]):
        root = tuple(p["vertex"])
        seat = p["seat"]
        taken = tuple(p["road"])
        if len(faces[root]) == 3:
            placed = {**buildings,root:seat}
            directions = {}
            for mid, ends in edges.items():
                if root not in ends or mid in roads:
                    continue
                via, = [w for w in ends if w != root]
                targets = {}
                for target in neighbors[via] - {root}:
                    next_edge = tuple(a+b for a,b in zip(via,target))
                    if next_edge in roads or via in buildings or _blocked(target,placed,neighbors):
                        continue
                    held = buildings_end.get(target)
                    adjacent_owners = {buildings_end[v] for v in neighbors[target] if v in buildings_end}
                    if held:
                        status = "settled_by_self" if held==seat else "settled_by_opponent"
                    elif not adjacent_owners:
                        status = "clear"
                    elif adjacent_owners == {seat}:
                        status = "excluded_by_self"
                    elif seat in adjacent_owners:
                        status = "excluded_by_both"
                    else:
                        status = "excluded_by_opponent"
                    targets[target] = {
                        "land_hexes":len(faces[target]),"port":target in ports,
                        "desert":any(tiles[t][2]=="desert" for t in faces[target]),
                        "site_after_eight":status,"next_edge_after_eight":roads_end.get(next_edge),
                    }
                directions[mid] = {"targets":targets,
                                   "port_capable":any(t["port"] for t in targets.values()),
                                   "exclusively_three_inland":bool(targets) and all(
                                       t["land_hexes"]==3 and not t["port"] for t in targets.values())}
            if taken not in directions:
                raise ValueError("Observed road missing from prefix-legal directions")
            port_directions={m for m,d in directions.items() if d["port_capable"]}
            inland={m for m,d in directions.items() if d["exclusively_three_inland"]}
            eligible = bool(port_directions and inland)
            # The strong subset requires no dead end and exactly one port direction.
            strict = eligible and len(port_directions)==1 and set(directions)-port_directions==inland
            trial = {"game":row["id"],"seat":seat,"pick":i+1,"root":list(root),"road":list(taken),
                     "root_touches_desert":any(tiles[t][2]=="desert" for t in faces[root]),
                     "eligible":eligible,"only_alternatives_three_inland":strict,"chose_port":taken in port_directions,
                     "all_nonport_directions_exclusively_inland":eligible and set(directions)-port_directions==inland,
                     "legal_directions":len(directions),"port_capable_directions":len(port_directions),
                     "chose_exclusively_three_inland":taken in inland,"inland_targets":[]}
            if eligible:
                seen = set()
                for m in sorted(inland):
                    for t,info in sorted(directions[m]["targets"].items()):
                        if t in seen:
                            raise ValueError("More than one two-road path from this origin")
                        seen.add(t)
                        trial["inland_targets"].append({**info,"site":list(t),"direction":list(m),
                                                        "chosen_direction":m==taken,"first_edge_after_eight":roads_end.get(m)})
            output.append(trial)
        buildings[root]=seat
        roads.add(taken)
    return output


def summarize_roads(games):
    """Input is a sequence of per-game analyze_roads() outputs, including empty ones."""
    games=list(games)
    obs=[p for game in games for p in game]
    def totals(roots):
        targets=[(p,t) for p in roots for t in p["inland_targets"]]
        def owner(seat, owner):
            return "free" if owner is None else ("self" if seat==owner else "opponent")
        return {
            "games":len({p["game"] for p in roots}),"decisions":len(roots),
            "root_touches_desert":sum(p["root_touches_desert"] for p in roots),
            "chose_port_capable":sum(p["chose_port"] for p in roots),
            "chose_exclusively_three_inland":sum(p["chose_exclusively_three_inland"] for p in roots),
            "chose_other":sum(not p["chose_port"] and not p["chose_exclusively_three_inland"] for p in roots),
            "expected_port_choices_uniform_legal_direction":sum(p["port_capable_directions"]/p["legal_directions"] for p in roots),
            "inland_target_decision_pairs":len(targets),
            "inland_target_touches_desert":sum(t["desert"] for p,t in targets),
            "site_after_eight":dict(Counter(t["site_after_eight"] for p,t in targets)),
            "first_edge_after_eight":dict(Counter(owner(p["seat"],t["first_edge_after_eight"]) for p,t in targets)),
            "additional_edge_after_eight":dict(Counter(owner(p["seat"],t["next_edge_after_eight"]) for p,t in targets)),
            "clear_site_and_free_additional_edge":sum(t["site_after_eight"]=="clear" and t["next_edge_after_eight"] is None for p,t in targets),
            "example":min(roots,key=lambda p:(p["game"],p["seat"])) if roots else None,
        }
    qualifying=[p for p in obs if p["eligible"]]
    strict=[p for p in qualifying if p["only_alternatives_three_inland"]]
    return {"audited_games":len(games),"three_land_hex_openers":len(obs),
            "three_land_hex_openers_touching_desert":sum(p["root_touches_desert"] for p in obs),
            "competing_inland_direction":totals(qualifying),"every_other_direction_exclusively_inland":totals(strict),
            "every_nonport_direction_exclusively_inland":totals([p for p in qualifying if p["all_nonport_directions_exclusively_inland"]]),
            "competing_inland_no_desert_at_origin":totals([p for p in qualifying if not p["root_touches_desert"]])}
