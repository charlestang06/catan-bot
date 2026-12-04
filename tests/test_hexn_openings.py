import json
import random

import pytest

from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.opening_position_value import setup_stage
from tools import hexn_openings as study


@pytest.mark.parametrize("prefer_alternative", [False, True])
def test_search_reconstructs_visible_prefix_and_pairs_fresh_worlds(monkeypatch, prefer_alternative):
    board, seat, eval_seed = 426119998, 2, 742
    live = study.new_match(board, seat, "heuristics")
    actor = PlannerPolicy()
    tape = study.ChanceTape(eval_seed, live, reuse_observations=True)
    prefix = []
    while (view := live.view).player_id != seat or setup_stage(view) != 2:
        move = study._decision(live, actor)
        prefix.append((view.player_id, move.kind, move.target))
        tape.step(live, view, move)
    incumbent = actor.act(view)
    own_sites = {b.vertex for b in view.buildings if b.owner == seat}
    live_deck = tuple(live.env.game.state.development_listdeck)
    branches = []

    def score(branch, actor, tape):
        after = branch.env.observe(seat)
        (site,) = {b.vertex for b in after.buildings if b.owner == seat} - own_sites
        branches.append((tape.seed, tuple(branch.env.game.state.development_listdeck), site))
        won = prefer_alternative and site != incumbent.target
        return {"winner": seat if won else 0, "won": won, "rolls": [(1, 7)]}

    monkeypatch.setattr(study, "finish_game", score)
    prior_rng = random.getstate()
    choice, record = study.search_placement(board, view, prefix, incumbent, study.Settings())
    assert random.getstate() == prior_rng
    assert live.view == view and tuple(live.env.game.state.development_listdeck) == live_deck
    assert len(branches) == 4
    left, right = branches[:2], branches[2:]
    assert left[0][:2] == left[1][:2] and right[0][:2] == right[1][:2]
    assert left[0][1] != right[0][1] and live_deck not in {left[0][1], right[0][1]}
    assert [b[2] for b in left] == [b[2] for b in right] == record["candidate_sites"]
    assert choice.target == record["candidate_sites"][int(prefer_alternative)]
    assert record["focal_wins"] == [0, 2 * int(prefer_alternative)]
    assert any(choice is action for action in view.legal_actions)


def test_summary_counts_paired_reversals_and_groups_seats_by_board():
    rows = []
    for board in (100, 101):
        for seat in range(4):
            other = (seat + 1) % 4
            rows.append(
                {
                    "board": board,
                    "seat": seat,
                    "baseline": {"winner": seat if seat == 0 else other},
                    "search": {"winner": seat if seat in (1, 2) and board == 100 else other},
                    "decisions": [],
                }
            )
    result = study.summarize(rows)
    assert result["baseline_wins"] == result["search_wins"] == 2
    assert result["gained"] == result["lost"] == 2
    assert result["board_net_wins"] == [{"board": 100, "delta": 1}, {"board": 101, "delta": -1}]
    assert result["paired_win_rate_difference"] == 0
    assert result["board_bootstrap_95_interval"] == [-0.25, 0.25]
    assert study.summarize(rows[:4])["board_bootstrap_95_interval"] is None
    with pytest.raises(ValueError, match="four-seat block"):
        study.summarize(rows[:-1])
    with pytest.raises(ValueError, match="four-seat block"):
        study.summarize([*rows[:-1], rows[0]])


@pytest.mark.gameplay
def test_single_candidate_replays_both_full_games_identically():
    row = study.play_pair((426119997, 0, study.Settings(worlds=1, candidates=1)))
    assert row["baseline"] == row["search"]
    assert [d["stage"] for d in row["decisions"]] == [1, 2]
    for decision in row["decisions"]:
        (world,) = decision["worlds"]
        assert world["world_seed"] != row["evaluation_seed"]
        assert decision["focal_wins"] == [int(world["winners"][0] == row["seat"])]


def test_v8_table_matches_frozen_policy_setup_and_chance(monkeypatch):
    from tools.seat_graph_study import draft

    board, seat, seed = 426132995, 1, 20261203
    driver = study._match(board, seat, "v8")
    assert set(driver.policies) == {0, 2, 3}
    assert all(type(p) is PlannerPolicy for p in driver.policies.values())
    assert len({id(p) for p in driver.policies.values()}) == 3
    _, _, reference_tape, decisions = draft(board, seat, seed)

    def at_setup_end(driver, actor, tape):
        assert tape.seed == reference_tape.seed
        return {"winner": seat, "focal_vp": 2, "steps": 16, "trace_sha256": "", "rolls": ()}

    # The rollout search itself is covered above. Here both arms play the incumbent
    # so we can check the actual deal and all eight stock settlement choices cheaply.
    monkeypatch.setattr(study, "finish_game", at_setup_end)
    monkeypatch.setattr(study, "search_placement", lambda b, v, p, incumbent, s: (incumbent, {}))
    row = study.play_pair((board, seat, study.Settings(table="v8", seed=seed)))
    assert row["evaluation_seed"] == reference_tape.seed
    assert [
        (p, target) for p, kind, target in row["baseline"]["setup"] if kind == "BUILD_SETTLEMENT"
    ] == [(d.view.player_id, d.view.legal_actions[d.index].target) for d in decisions]


@pytest.mark.parametrize(("confirm_winners", "keep_override"), [(1, False), (2, True)])
def test_confirmation_rechecks_only_the_proposed_override_on_new_worlds(
    monkeypatch, confirm_winners, keep_override
):
    board, seat = 426132996, 0
    settings = study.Settings(table="v8", confirm_worlds=4)
    view = study._match(board, seat, settings.table).view
    incumbent = PlannerPolicy().act(view)
    stage = setup_stage(view)
    screen_seeds = {
        study._key(settings.seed, study.SCREEN_DOMAIN, board, seat, stage, i) for i in range(2)
    }
    confirm_seeds = [
        study._key(settings.seed, study.CONFIRM_DOMAIN, board, seat, stage, i) for i in range(4)
    ]

    def score(branch, actor, tape):
        after = branch.env.observe(seat)
        (site,) = [b.vertex for b in after.buildings if b.owner == seat]
        supported = tape.seed in screen_seeds or tape.seed in confirm_seeds[:confirm_winners]
        won = site != incumbent.target and supported
        return {"winner": seat if won else 1, "won": won, "rolls": []}

    monkeypatch.setattr(study, "finish_game", score)
    old, screen = study.search_placement(board, view, [], incumbent, study.Settings(table="v8"))
    choice, record = study.search_placement(board, view, [], incumbent, settings)
    assert old != incumbent and screen["focal_wins"] == [0, 2] and "confirmation" not in screen
    assert (
        record["worlds"] == screen["worlds"]
        and record["candidate_sites"] == screen["candidate_sites"]
    )
    assert record["confirmation"]["focal_wins"] == [0, confirm_winners]
    assert [w["world_seed"] for w in record["confirmation"]["worlds"]] == confirm_seeds
    eval_seed = study._key(settings.seed, board, seat)
    assert len({eval_seed, *screen_seeds, *confirm_seeds}) == 7
    assert choice == (old if keep_override else incumbent)
    assert record["selected_site"] == choice.target


def test_search_confirmation_reports_only_applicable_world_cost():
    rows = [
        {
            "board": 17,
            "seat": seat,
            "baseline": {"winner": 3},
            "search": {"winner": 3},
            "decisions": [
                {
                    "candidate_sites": [2, 7],
                    "worlds": [{}, {}],
                    "selected_site": 7,
                    **({"confirmation": {"worlds": [{}, {}, {}, {}]}} if seat == 0 else {}),
                }
            ],
        }
        for seat in range(4)
    ]
    assert study.summarize(rows)["terminal_search_rollouts"] == 24
    with pytest.raises(ValueError, match="confirmation needs"):
        study.Settings(confirm_worlds=1)


def test_search_recheck_selects_archived_roots_without_match_outcomes():
    from tools.hexn_search_confirmation import ARCHIVE, disagreement_roots

    rows = json.loads(ARCHIVE.read_text())["assignments"]
    public = [
        {
            "board": row["board"],
            "seat": row["seat"],
            "search": {"setup": row["search"]["setup"]},
            "decisions": row["decisions"],
        }
        for row in reversed(rows)
    ]
    roots = disagreement_roots({"assignments": public})
    assert [(b, seat, d["stage"]) for b, seat, _, d in roots] == [
        (426133000, 1, 1),
        (426133001, 0, 2),
        (426133003, 1, 2),
        (426133004, 2, 1),
    ]
