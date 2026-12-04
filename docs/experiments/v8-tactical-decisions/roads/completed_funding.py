"""Accept an equal-award edge at the end of a funding plan if its scoring power survives."""

from award_road import AwardRoadPolicy, site_options

from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.public_turn_planner import _PublicContract
from colonist_rl.planner.race_to_ten import _PublicRace


def point_receipts(view, edges):
    """Apply the same public paid-build and maritime projection that created the commitment."""
    try:
        race = _PublicRace(view)
    except _PublicContract:
        return {}
    rows = {}
    for action in view.legal_actions:
        if action.kind != "BUILD_ROAD" or action.target not in edges:
            continue
        first = race._project_root(action)
        if not first:
            continue
        state, owner, _ = race._turn(first.state, first.holder, frozenset())
        rows[action.target] = {
            "actor_owns_award": first.holder == view.player_id,
            "points_immediately": race.points(first.state, first.holder),
            "points_after_funded_builds": race.points(state, owner),
        }
    return rows


class CompletedFunding(AwardRoadPolicy):
    def __init__(self, *, shadow=False):
        # Observe stock's protected marker and original site options without switching its move.
        super().__init__(shadow=True)
        self.observe_only = shadow

    def act(self, view):
        stock = super().act(view)
        if self.decisions or not self.menus or self.menus[-1]["version"] != view.context.version:
            return stock
        root = self.menus[-1]
        committed = self._economy.committed_action is stock
        pending = (
            tuple(self._economy._remaining) if self._economy._route_turn == root["turn"] else ()
        )
        root["funding_committed"] = committed
        root["pending_funding_steps"] = len(pending)
        if (
            root["own"] >= 7
            or root["rival_max"] >= 9
            or not view.players[view.player_id].settlements_left
            or self._finisher.certified_action is stock
            or immediate_win_action(view) is not None
            or pending
        ):
            root.update(status="protected", selected=stock.target)
            root.pop("target", None)
            return stock
        if root["status"] == "protected":
            assert committed
            self.stats["eligible"] += 1
            self.stats["completed_funding_reopened"] += 1
            options = site_options(view, root["equal_roads"])
            root["options"] = [{"edge": e, "site_plan": p} for e, p in options.items()]
        else:
            options = {r["edge"]: r["site_plan"] for r in root["options"]}
        receipts = point_receipts(view, root["equal_roads"])
        root["funded_points"] = [{"edge": e, **r} for e, r in receipts.items()]
        original = receipts.get(stock.target)
        root.update(status="insufficient_advantage", selected=stock.target)
        root.pop("target", None)
        if original is None or original["points_after_funded_builds"] >= view.rules.victory_points:
            root["status"] = "protect_scoring_continuation"
            return stock
        eligible = {
            edge: options[edge]["value"] if options[edge] else 0.0
            for edge, row in receipts.items()
            if row["actor_owns_award"]
            and row["points_immediately"] == view.own_victory_points + 2
            and row["points_after_funded_builds"] >= original["points_after_funded_builds"]
        }
        if stock.target not in eligible:
            root["status"] = "protect_scoring_continuation"
            return stock
        leaders = [e for e, v in eligible.items() if v == max(eligible.values())]
        if len(leaders) != 1 or eligible[leaders[0]] - eligible[stock.target] < 0.5:
            return stock
        edge = leaders[0]
        root.update(status="switch", selected=edge, target=options[edge]["site"])
        if self.observe_only:
            return stock
        self.stats["fired"] += 1
        self.decisions.append(root)
        return next(a for a in view.legal_actions if a.kind == "BUILD_ROAD" and a.target == edge)
