"""Public board comparisons for the actual Compact256 setup decision."""

from ...contracts import RESOURCES, Action
from ...planner.opening_position_value import FEATURE_NAMES, opening_slate, setup_stage
from ...planner.road_plan_value import board_production
from ...settlement_sites import settlement_exclusion
from .handoff import _bundle, _location
from .open_seat import RESOURCE_NAMES

_TERRAIN = dict(zip(RESOURCES, RESOURCE_NAMES, strict=True))

SETUP = ("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD")


def _site_stats(candidate):
    return dict(zip(FEATURE_NAMES, candidate.features, strict=True))


def _tiles(view, action):
    geometry = view.board.tile_edges if action.kind == "BUILD_ROAD" else view.board.tile_vertices
    return [
        {"resource": _TERRAIN.get(tile.resource, "desert"), "number": tile.number}
        for tile, ids in zip(view.board.tiles, geometry, strict=True) if action.target in ids
    ]


def _settlement(view, action):
    stage = setup_stage(view)
    picked, *alternatives = opening_slate(view, action)
    board = board_production(view.board)
    site = action.target
    notes = []
    totals = board.pips.sum(axis=0)  # Every producing hex contributes to six sites.
    rare = min((i for i, pips in enumerate(board.pips[site]) if pips), key=lambda i: totals[i], default=None)
    if rare is not None and totals[rare] < sorted(totals)[len(RESOURCES) // 2]:
        notes.append(f"Picks up scarce {RESOURCE_NAMES[rare]}")
    if stage == 2:
        first = next(b.vertex for b in view.buildings if b.owner == view.player_id)
        added = (board.pips[site] > 0) & (board.pips[first] == 0)
        names = [name for name, produces in zip(RESOURCE_NAMES, added, strict=True) if produces]
        if names:
            joined = " and ".join(names) if len(names) < 3 else ", ".join(names)
            notes.append(f"Adds {joined} production")

    def choice(candidate):
        facts = _site_stats(candidate)
        port = board.ports.get(candidate.action.target)
        return {
            "tiles": _tiles(view, candidate.action),
            "direction": _location(candidate.action, view).split(" / ", 1)[0].capitalize(),
            "metrics": [f"{int(facts['site_pips'])} avg. cards / 36 rolls",
                        f"{int(facts['resource_coverage'])}/5 resources"]
                       + ([f"{port.ratio}:1 port"] if port is not None else []),
        }

    pick = choice(picked)
    pick["notes"] = list(dict.fromkeys(notes))
    if stage == 2:
        facts = _site_stats(picked)
        grant = _bundle(tuple(int(facts[f"{resource.lower()}_initial_cards"]) for resource in RESOURCES))
        if grant:
            pick["notes"].append(f"Starts with {grant}")
    return f"Settlement {stage}", {"opening": [pick, *(choice(option) for option in alternatives[:2])]}


def _road(view, action):
    board = board_production(view.board)
    excluded = settlement_exclusion(view.board, view.buildings)
    occupied = {road.edge for road in view.roads}
    connected = {vertex for road in view.roads if road.owner == view.player_id
                 for vertex in view.board.edges[road.edge]}
    connected.update(b.vertex for b in view.buildings if b.owner == view.player_id)
    enemy = {b.vertex for b in view.buildings if b.owner != view.player_id}

    def route(option):
        tips = set(view.board.edges[option.target]) - connected - enemy
        sites = {
            site for tip in tips for site, edge in board.edges_by_neighbor[tip].items()
            if site not in excluded and edge not in occupied and edge != option.target
        }
        best = max(sites, key=lambda site: (board.pips[site].sum(), site in board.ports, -site), default=None)
        direction = _location(option, view).split(" / ", 1)[0].capitalize()
        if best is None:
            return 0, {"direction": direction, "tiles": _tiles(view, option), "metrics": ["No site one road away"]}
        pips = int(board.pips[best].sum())
        metrics = ["Site one more road away", f"{pips} avg. cards / 36 rolls"]
        if best in board.ports:
            metrics.append(f"{board.ports[best].ratio}:1 port")
        return pips, {"direction": direction, "tiles": _tiles(view, Action("BUILD_SETTLEMENT", target=best)),
                      "metrics": metrics}

    alternatives = sorted((route(option) for option in view.legal_actions if option != action), key=lambda pair: -pair[0])
    stage = sum(b.owner == view.player_id for b in view.buildings)
    _, picked = route(action)
    return f"Opening road {stage}", {"opening": [picked, *(row for _, row in alternatives[:2])]}


def describe_opening(view, selected):
    if view.context.kind not in SETUP or view.context.actor != view.player_id:
        return None
    # Use the original Action instance for the settlement shortlist.
    action = next((option for option in view.legal_actions if option == selected), None)
    if action is None:
        return None
    return _settlement(view, action) if view.context.kind == SETUP[0] else _road(view, action)
