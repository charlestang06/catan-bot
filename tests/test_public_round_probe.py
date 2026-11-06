"""The TRAIN probe keeps complete public before views and no hidden game state."""

import json
from dataclasses import replace

from test_public_round_forecast import _bank_trade_view

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.board import BoardSpec
from colonist_rl.evaluation import CandidatePublicStep


def test_capture_record_round_trips_full_public_before_and_filters_other_actions():
    from colonist_rl.public_round_probe import public_end_record

    before = replace(
        _bank_trade_view(),
        board=BoardSpec.from_hexes(((0, 0), (1, 0)), ("WHEAT", "DESERT"), (6, 0)),
        robber_tile=1,
    )
    end = before.legal_actions[0]
    step = CandidatePublicStep(before, end, replace(before, context=replace(before.context, version=2)), False, False)
    record = public_end_record(138340000, step)
    assert record["board_seed"] == 138340000
    assert record["seat"] == 0
    assert record["turn_number"] == before.context.turn_number
    assert record["version"] == before.context.version
    assert record["selected_action"]["kind"] == "END_TURN"
    assert view_from_dict(record["before"]) == before
    assert "board" in record["before"]["observation"]
    assert "legal_actions" in record["before"]["observation"]
    assert "beliefs" in record["before"]["observation"]
    assert "after" not in record and "winner" not in record
    trade_step = replace(step, action=before.legal_actions[1])
    assert public_end_record(138340000, trade_step) is None


def test_train_collector_persists_public_views_and_source_hash_without_screen(
    tmp_path, monkeypatch
):
    from colonist_rl import public_round_probe as probe

    before = replace(
        _bank_trade_view(),
        board=BoardSpec.from_hexes(((0, 0), (1, 0)), ("WHEAT", "DESERT"), (6, 0)),
        robber_tile=1,
    )
    step = CandidatePublicStep(before, before.legal_actions[0], before, False, False)
    monkeypatch.setattr(probe, "TRAIN_SEEDS", (138340000,))
    monkeypatch.setattr(probe, "_source_tree_sha256", lambda: "a" * 64)

    def fake_evaluate(policy, *, board_seeds, on_candidate_step, on_game_end, **kwargs):
        assert board_seeds == [138340000]
        assert kwargs["no_offers"] is True
        assert tuple(kwargs["opponent_lineup"]) == ("heuristic",) * 3
        on_candidate_step(step)
        for seat in range(4):
            on_game_end({"board_seed": board_seeds[0], "seat": seat, "won": False})
        return {"status": "complete", "games": 4, "resolved_games": 4, "unresolved_games": 0}

    monkeypatch.setattr(probe, "evaluate_blocks", fake_evaluate)
    output = tmp_path / "train"
    summary = probe.collect_train_probe(output)
    assert summary["all_games_resolved"] is True
    assert summary["source_unchanged"] is True
    assert summary["mechanical_gate_pass"] is False
    assert summary["mechanical"]["capture_count"] == 1
    assert set(summary["artifact_sha256"]) == {
        "probe-manifest.json", "raw-before.jsonl", "games.jsonl",
        "decision-audit.jsonl", "selection-first12-root-only.json",
    }
    manifest = json.loads((output / "probe-manifest.json").read_text())
    assert manifest["role"] == "train_probe_v3"
    assert manifest["calculation"] == "resourcewise_exact_ordered_11pow4_v3"
    assert manifest["numpy_version"]
    saved = json.loads((output / "raw-before.jsonl").read_text())
    assert view_from_dict(saved["before"]) == before


def test_v3_probe_seeds_are_frozen_and_disjoint_from_both_stopped_probes():
    from colonist_rl.public_round_probe import TRAIN_SEEDS

    assert TRAIN_SEEDS == tuple(range(138380000, 138380008))
    assert set(TRAIN_SEEDS).isdisjoint(range(138340000, 138340008))
    assert set(TRAIN_SEEDS).isdisjoint(range(138360000, 138360008))
    assert set(TRAIN_SEEDS).isdisjoint((138389999, *range(138390000, 138390008)))
