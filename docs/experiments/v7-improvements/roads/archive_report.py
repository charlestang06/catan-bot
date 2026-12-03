"""Recount exact sites, construction timing and the actor's public buying opportunities."""

from collections import Counter

import forecast


def main():
    games = forecast.load("archive")
    assert len(games) == 23
    result = forecast.counts(games)
    cases = []
    for game in games:
        (site,) = game["sites"]
        case = {
            "board": game["board"],
            "seat": game["seat"],
            "table": game["table"],
            "scores": game["scores"],
            "winner": game["winner"],
            "site": site["site"],
            "route": site["route"],
            "outcome": site["outcome"],
            "terminal_connected": site["terminal_connected"],
            "terminal_buildings": site["terminal_buildings"],
            "own_turns": site["own_turns"],
            "turns_to_terminal": site["elapsed_terminal"],
            "direct_own_turns": sorted({t // 4 for t, _, _ in site["purchase_windows"]}),
            "bank_fundable_own_turns": sorted(
                {t // 4 for t, _, _ in site["bank_purchase_windows"]}
            ),
            "purchases_through_settlement_or_end": site["builds"],
            "switches": site["switches"],
            "route_taken": site["route_taken"],
            "unique_port_uses": len(site["unique_port_uses"]),
        }
        if site["hand_windows"]:
            case["connected_own_turns"] = sorted(
                {m["own_turn"] for m in site["hand_windows"] if m["connected"]}
            )
            case["connected_end_turn_hands"] = [
                m
                for m in site["hand_windows"]
                if m["connected"] and m["chosen"]["kind"] == "END_TURN"
            ]
        cases.append(case)
    result["mean_original_forecast"] = sum(
        g["sites"][0]["features"]["economic_11"] for g in games
    ) / len(games)
    result["prior_purchases_among_acquisitions"] = dict(
        Counter(
            kind
            for case in cases
            if case["outcome"] == "acquired"
            for kind in {
                purchase[1] for purchase in case["purchases_through_settlement_or_end"][:-1]
            }
        )
    )
    result["cases"] = cases
    forecast.write("archive-summary.json", result)


if __name__ == "__main__":
    main()
