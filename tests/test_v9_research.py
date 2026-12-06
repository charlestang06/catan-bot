import copy

import pytest

from colonist_rl import v9_research as research


def spec():
    return {
        "version": 1, "hypothesis": "Negotiated prices improve V9",
        "role": "development", "boards": [901],
        "arms": {"champion": "v9", "challenger": "planner"},
        "reference": "champion", "opponent_lineup": ["v9"] * 3,
        "max_game_steps": 4000,
    }


def block(binding):
    return {"binding": binding, "rows": [
        {"board_seed": binding["board"], "seat": seat, "won": seat == 0,
         "terminated": True, "truncated": False}
        for seat in range(4)
    ]}


def test_production_v9_presets_can_be_candidates_and_opponents():
    from colonist_rl.planner.v9_presets import V9_PLAYERS

    assert {"v9-direct-price", "v9-negotiated", "v9-discard-heuristic"} <= set(V9_PLAYERS)
    for name in V9_PLAYERS:
        manifest = spec()
        manifest["arms"] = {"champion": "v9", "challenger": name}
        manifest["opponent_lineup"] = [name, "v9-dynamic-control", "v9"]
        assert research.validate(manifest) is manifest


def test_neural_weight_change_invalidates_the_frozen_source(tmp_path, monkeypatch):
    root = tmp_path / "src" / "colonist_rl"
    weights = root / "planner" / "v9_neural_value_weights.npz"
    weights.parent.mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text("")
    monkeypatch.setattr(research, "__file__", str(root / "v9_research.py"))
    monkeypatch.setenv("PYTHONHASHSEED", "917406")
    weights.write_bytes(b"registered weights")
    previous = research.identity()["source"]
    weights.write_bytes(b"different weights")
    assert research.identity()["source"] != previous


def test_resume_cross_candidate_cache_and_source_binding(tmp_path, monkeypatch):
    monkeypatch.setattr(research, "identity", lambda: {"source": "first"})
    calls = []

    def worker(task):
        key, binding = task
        calls.append(binding)
        return key, block(binding)

    monkeypatch.setattr(research, "_worker", worker)
    cache = tmp_path / "cache"
    first = research.run(spec(), tmp_path / "one", cache=cache)
    assert first["computed_blocks"] == 2
    resumed = research.run(spec(), tmp_path / "one", cache=cache)
    assert resumed["computed_blocks"] == 0
    assert first["comparisons"] == resumed["comparisons"]
    changed = spec()
    changed["arms"]["challenger"] = "heuristic"
    next_run = research.run(changed, tmp_path / "two", cache=cache)
    assert next_run["cached_arm_blocks"] == 1
    assert next_run["computed_blocks"] == 1
    with pytest.raises(ValueError, match="conflicting frozen"):
        research.run(changed, tmp_path / "one", cache=cache)
    monkeypatch.setattr(research, "identity", lambda: {"source": "second"})
    assert research.run(spec(), tmp_path / "new-source", cache=cache)["computed_blocks"] == 2
    assert len(calls) == 5


def test_corrupt_cache_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(research, "identity", dict)
    monkeypatch.setattr(research, "_worker", lambda t: (t[0], block(t[1])))
    cache = tmp_path / "cache"
    research.run(spec(), tmp_path / "one", cache=cache)
    path = next(cache.glob("*.json"))
    path.write_text(path.read_text().replace('"won": true', '"won": false'))
    with pytest.raises(ValueError, match="digest"):
        research.run(spec(), tmp_path / "two", cache=cache)


def test_unresolved_games_suppress_win_comparison():
    blocks = {(arm, 901): block({"board": 901}) for arm in spec()["arms"]}
    blocks["challenger", 901]["rows"][2].update(won=None, truncated=True)
    result = research.summarize(spec(), blocks)["comparisons"]["challenger"]
    assert result["unresolved_pairs"] == 1
    assert result["win_rate_difference"] is None
    assert result["wins_gained"] is None


def test_concurrent_cache_publication_keeps_existing_valid_block(tmp_path):
    first = block({"board": 901})
    second = copy.deepcopy(first)
    first["rows"][0]["latency"] = 0.1
    second["rows"][0]["latency"] = 0.2
    path = tmp_path / "block.json"
    research.publish(path, first)
    assert research.publish(path, second, reuse_block=True) == first
    assert research.read(path) == first


@pytest.mark.parametrize("field,value", [
    ("boards", [1, 1]), ("boards", [True]), ("max_game_steps", 0),
    ("arms", {"a": "invented", "b": "v9"}),
    ("opponent_lineup", ["v9"]),
])
def test_invalid_manifest(field, value):
    manifest = copy.deepcopy(spec())
    manifest[field] = value
    with pytest.raises(ValueError):
        research.validate(manifest)


@pytest.mark.parametrize("policy", ["v9", "v9-discard-value", "v9-discard-search"])
def test_worker_uses_production_v9_loop(monkeypatch, policy):
    monkeypatch.setenv("PYTHONHASHSEED", "917406")
    binding = {"identity": research.identity(), "board": 9071101,
               "policy": policy, "opponents": ["v9", "v9-discard-value", "v9-discard-search"],
               "max_game_steps": 2}
    _, result = research._worker((research.digest(binding), binding))
    research.check_block(result, binding)
    assert all(r["truncated"] and r["won"] is None for r in result["rows"])
    assert all(r["focal_multi_recipient_offers"] == 0 for r in result["rows"])
    assert all(r["discard_latency_ms_mean"] == 0 for r in result["rows"])


def test_board_blocks_interleave_and_rotate_arms(tmp_path, monkeypatch):
    monkeypatch.setattr(research, "identity", dict)
    calls = []

    def worker(task):
        key, binding = task
        calls.append((binding["board"], binding["policy"]))
        return key, block(binding)

    monkeypatch.setattr(research, "_worker", worker)
    manifest = {**spec(), "boards": [901, 902, 903]}
    out = research.run(manifest, tmp_path / "out", cache=tmp_path / "cache")
    assert calls == [
        (901, "v9"), (901, "planner"), (902, "planner"), (902, "v9"),
        (903, "v9"), (903, "planner"),
    ]
    assert out["comparisons"]["challenger"]["assignments"] == 12


@pytest.mark.parametrize("selector", ["v12", "compact256", "compact256-native"])
def test_compact256_study_requires_explicit_shared_rules(selector):
    manifest = spec()
    manifest["arms"]["challenger"] = selector
    with pytest.raises(ValueError, match="four documented"):
        research.validate(manifest)
    manifest.update(research.PUBLIC_COUNTER_TABLE)
    assert research.validate(manifest) is manifest
    manifest["opponent_lineup"] = [selector, "v9", "lanzenbrecher"]
    with pytest.raises(ValueError, match="legacy Lanzenbrecher"):
        research.validate(manifest)
    manifest["opponent_lineup"] = [selector, "v9", "v9"]
    manifest["public_bank_and_discards"] = 1
    with pytest.raises(ValueError, match="four documented"):
        research.validate(manifest)


def test_v12_cache_identity_binds_native_runtime_and_common_rule_context(tmp_path, monkeypatch):
    from colonist_rl.adapters import compact256_runtime

    manifest = {**spec(), **research.PUBLIC_COUNTER_TABLE}
    manifest["arms"]["challenger"] = "v12"
    installed = {"manifest_sha256": "one"}
    monkeypatch.setattr(research, "identity", lambda: {"source": "base"})
    monkeypatch.setattr(compact256_runtime, "compact_identity", lambda: dict(installed))

    def worker(task):
        key, binding = task
        assert binding["identity"]["compact256-native"] == installed
        assert {k: binding[k] for k in research.PUBLIC_COUNTER_TABLE} == research.PUBLIC_COUNTER_TABLE
        result = block(binding)
        for row in result["rows"]:
            row.update(research.PUBLIC_COUNTER_TABLE)
        return key, result

    monkeypatch.setattr(research, "_worker", worker)
    cache, output = tmp_path / "cache", tmp_path / "new"
    original = research.run(manifest, output, cache=cache)
    assert original["computed_blocks"] == 2
    assert research.run(manifest, output, cache=cache)["cached_arm_blocks"] == 2
    installed["manifest_sha256"] = "two"
    with pytest.raises(ValueError, match="conflicting frozen artifact"):
        research.run(manifest, output, cache=cache)
    changed = research.run(manifest, tmp_path / "next", cache=cache)
    assert changed["computed_blocks"] == 2 and changed["artifacts"] != original["artifacts"]


def test_matched_control_uses_all_public_rules_and_rechecks_runtime(monkeypatch):
    from colonist_rl.adapters import compact256_runtime

    installed = {"manifest_sha256": "one"}
    monkeypatch.setattr(research, "identity", lambda: {"source": "base"})
    monkeypatch.setattr(compact256_runtime, "compact_identity", lambda: dict(installed))
    binding = {
        "identity": research._lineup_identity(["v9", "v12"]),
        "board": 9071101,
        "policy": "v9",
        "opponents": ["v9"] * 3,
        "max_game_steps": 2,
        **research.PUBLIC_COUNTER_TABLE,
    }
    _, result = research._worker((research.digest(binding), binding))
    research.check_block(result, binding)
    assert all("lanzenbrecher" not in row for row in result["rows"])
    assert all(row["public_counter_terms"] for row in result["rows"])
    installed["manifest_sha256"] = "another"
    with pytest.raises(ValueError, match="runtime/source differs"):
        research._worker((research.digest(binding), binding))
