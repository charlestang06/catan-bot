"""Integration checks for the optional public actor. These tests do not measure playing strength."""

import json
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from colonist_rl import v9_research as research
from colonist_rl.contracts import Action
from colonist_rl.neural_policy_id import POLICY_ID

ROOT = Path(__file__).resolve().parents[1]


def manifest():
    return json.loads((ROOT / "examples/neural-policy/manifest.json").read_text())


def test_installed_runner_binds_wheel_metadata_outside_a_checkout(tmp_path, monkeypatch):
    from hashlib import sha256

    package = tmp_path / "site-packages/colonist_rl"
    package.mkdir(parents=True)
    monkeypatch.setattr(research, "__file__", str(package / "v9_research.py"))
    monkeypatch.setenv("PYTHONHASHSEED", "917406")
    metadata = {"METADATA": "Name: colonist-rl\nVersion: 0.1.0\n"}
    def installed(name):
        assert name == "colonist-rl"
        return SimpleNamespace(read_text=metadata.get)
    monkeypatch.setattr(research, "distribution", installed)
    first = research.identity()["source"]
    assert first == research.digest({"package_metadata": sha256(metadata["METADATA"].encode()).hexdigest()})
    metadata["METADATA"] += "Summary: different build\n"
    assert research.identity()["source"] != first
    metadata.clear()
    with pytest.raises(ValueError, match="missing its METADATA"):
        research.identity()


def test_neural_identity_authenticates_installed_tensors_together_with_prior(tmp_path, monkeypatch):
    from colonist_rl.neural_policy import actor, prior

    observed = {"sha256": {"onnx": "fixture-prior"}, "device": "CPU"}
    monkeypatch.setattr(prior, "prior_identity", lambda: observed)
    identities = research._neural_identity()
    assert identities == {"policy": actor.policy_identity(), "ordinary_prior": observed}
    assert identities["policy"]["policy_id"] == POLICY_ID
    assert "weights.pt" in identities["policy"]["assets"]
    (tmp_path / "weights.pt").write_bytes(b"wrong weights")
    monkeypatch.setattr(actor, "files", lambda _: tmp_path)
    with pytest.raises(ValueError, match="checksum"):
        research._neural_identity()


def test_command_line_selector_is_opt_in_and_checkpoint_free():
    from colonist_rl.cli import main, parser

    assert parser().parse_args(["simulate"]).candidate is None
    for command in ("evaluate", "simulate"):
        assert parser().parse_args([command, "--candidate", POLICY_ID]).candidate == POLICY_ID
    with pytest.raises(SystemExit):
        main(["evaluate", "--candidate", POLICY_ID, "--checkpoint", "unused.pt"])


def block(binding):
    return {"binding": binding, "rows": [
        {"board_seed": binding["board"], "seat": seat,
         "won": None, "terminated": False, "truncated": True}
        for seat in range(4)
    ]}


@pytest.mark.parametrize("changed", ["policy", "ordinary_prior"])
def test_cache_binds_local_weights_and_external_prior_only_for_their_arm(tmp_path, monkeypatch, changed):
    spec = manifest()
    assert research.validate(spec) == spec
    identity = {"policy": "bundled-weight-sha", "ordinary_prior": "worker-and-onnx-sha"}
    monkeypatch.setattr(research, "identity", lambda: {"src": "constant"})
    monkeypatch.setattr(research, "_neural_identity", lambda: identity.copy())
    monkeypatch.setattr(research, "_worker", lambda task: (task[0], block(task[1])))
    cache = tmp_path / "cache"
    first = research.run(spec, tmp_path / "first", cache=cache)
    assert first["computed_blocks"] == 2
    assert research.run(spec, tmp_path / "first", cache=cache)["computed_blocks"] == 0
    original = research.read(tmp_path / "first/manifest.json")
    assert original["neural_policy"] == identity
    identity[changed] = "changed-bytes"
    with pytest.raises(ValueError, match="conflicting frozen"):
        research.run(spec, tmp_path / "first", cache=cache)
    second = research.run(spec, tmp_path / "second", cache=cache)
    assert second["computed_blocks"] == second["cached_arm_blocks"] == 1
    for key, value in first["artifacts"].items():
        assert (second["artifacts"][key] == value) == key.startswith("reference/")


def test_worker_rejects_changed_prior_during_a_block(monkeypatch):
    from colonist_rl import evaluation

    spec = manifest()
    frozen = {"policy": "weights", "ordinary_prior": "original"}
    fresh = iter((frozen, {**frozen, "ordinary_prior": "modified"}))
    monkeypatch.setattr(research, "_neural_identity", lambda: next(fresh))
    monkeypatch.setattr(research, "_lineup_identity", lambda _: {})
    monkeypatch.setattr(evaluation, "evaluate_blocks", lambda **_: None)
    with pytest.raises(ValueError, match="ordinary prior changed"):
        research._worker(("key", {"board": 1, "policy": POLICY_ID, "opponents": spec["opponent_lineup"],
                                 "identity": {}, "neural_policy": frozen, "max_game_steps": 1}))


def test_public_actor_uses_group_market_for_an_actual_focal_proposal(monkeypatch):
    from colonist_rl import v9_matches
    from colonist_rl.dynamic_market import QuoteRequest

    submitted = QuoteRequest((1, 2), (1, 0, 0, 0, 0), (0, 1, 0, 0, 0))
    context = SimpleNamespace(turn_owner=0, kind="PLAY_TURN", has_rolled=True, free_roads=0,
                              discard_remaining=0, offer=None, eligible_partners=(1, 2), turn_number=9)
    view = SimpleNamespace(context=context, hand=submitted.give, legal_actions=(Action("END_TURN"),))
    history = SimpleNamespace(remaining=2)
    market = SimpleNamespace(history_for=lambda v: history, ledger=SimpleNamespace(max_offers=3))
    requests = []
    def propose(v, h):
        assert v is view and h is history
        return submitted
    actor = SimpleNamespace(propose_quote=propose)
    driver = object.__new__(v9_matches.V9MatchDriver)
    driver.env = SimpleNamespace(current_player=0, version=40, max_steps=60)
    driver.learner = 0
    driver.public_market_actor = actor
    driver.compact256 = driver.public_counter_market = False
    driver.market, driver.negotiation, driver.native_opponents = market, None, {}
    driver.focal_quote_seconds = []
    driver.chance_seed = driver.offers = driver.focal_offers = 0
    monkeypatch.setattr(v9_matches.V9MatchDriver, "view", property(lambda _: view))
    def group(m, v, request, policy, *, seed, clockwise_replies):
        assert not clockwise_replies
        requests.append((m, v, request, policy))
        return SimpleNamespace()
    monkeypatch.setattr(v9_matches, "Negotiation", group)
    driver.maybe_offer(focal_policy=actor)
    assert requests == [(market, view, submitted, actor)]
    assert driver.offers == driver.focal_offers == len(driver.focal_quote_seconds) == 1


def test_normal_entrypoint_resets_every_seat_and_closes_on_observer_error(monkeypatch):
    from colonist_rl.evaluation import evaluate_blocks

    events = Counter()
    class Actor:
        identity = "fixture-neural"
        def begin_game(self):
            events["resets"] += 1
        def act(self, view):
            return view.legal_actions[0]
        def diagnostics(self):
            return {"identity": self.identity, "resets": events["resets"]}
        def close(self):
            events["closed"] += 1
    provider = ModuleType("colonist_rl.neural_policy")
    provider.load_policy = Actor
    monkeypatch.setitem(sys.modules, provider.__name__, provider)
    kwargs = {"board_seeds": [847001], "candidate": POLICY_ID, "opponent_lineup": ["heuristic"] * 3,
              "max_game_steps": 2}
    result = evaluate_blocks(**kwargs)
    assert result["candidate_identity"] == "fixture-neural"
    assert [r["neural_inference"]["resets"] for r in result["outcomes"]] == [1, 2, 3, 4]
    assert all(r["truncated"] and r["won"] is None and "focal_offers" in r for r in result["outcomes"])
    assert events == {"resets": 4, "closed": 1}
    def fail(_):
        raise RuntimeError("test observer stopped")
    with pytest.raises(RuntimeError, match="observer stopped"):
        evaluate_blocks(**kwargs, on_game_end=fail)
    assert events == {"resets": 5, "closed": 2}
