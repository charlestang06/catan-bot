"""Translate the local referee's seat projection for the catanrl-v2 worker."""

import json
import os
import subprocess
from collections import Counter
from hashlib import sha256
from pathlib import Path

from catanatron.models.decks import starting_devcard_bank
from catanatron.serialization import action_to_json, client_view, state_to_json


def seat_document(env, observation):
    """Build the fork's unseen development pool without exposing deck composition."""
    seat = observation.player_id
    doc = state_to_json(env.game)
    color = doc["colors"][seat]
    view = client_view(doc, color)
    # The stock projection redacts a steal for the victim as well as bystanders.
    # The upstream seat protocol includes the card for both parties.
    for index, record in enumerate(doc["action_records"]):
        action, _ = record
        if action[1] == "MOVE_ROBBER" and action[2][1] == color:
            view["action_records"][index] = record
    # The corrected referee may cache an empty network as length one.
    # The fork requires length zero and no cached components before a road exists.
    for index, name in enumerate(doc["colors"]):
        if not doc["buildings_by_color"].get(name, {}).get("ROAD"):
            view["board"]["road_lengths"].pop(name, None)
            view["board"]["connected_components"].pop(name, None)
            view["player_state"][f"P{index}_LONGEST_ROAD_LENGTH"] = 0
    del view["development_listdeck"]
    unseen = Counter(starting_devcard_bank())
    player_state = view["player_state"]
    for card in unseen:
        unseen[card] -= player_state[f"P{seat}_{card}_IN_HAND"]
        unseen[card] -= sum(
            player_state.get(f"P{index}_PLAYED_{card}", 0)
            for index in range(len(doc["colors"]))
        )
    view["unseen_development_cards"] = dict(unseen)
    view["development_deck_size"] = observation.development_cards_remaining
    if observation.context.kind == "DISCARD":
        view["discard_counts"] = [env._discard_remaining.get(i, 0) for i in range(len(doc["colors"]))]
    return view

from .._environment import required_setting


CATANRL_V2 = "catanrl-v2-4p"
REVISION = "431eb35975f14184a555322b35da1b0afbb2d604"
CHECKPOINT_SHA256 = "096bbe1af8a6c55c849cf42dd51f7e7612f7425dfb0ff680cd6169eba1187213"
SUBMODULE_REVISIONS = {
    "engine/cppanatron": "536762189603cd2394e606d110cc87faf170f430",
    "third_party/catanatron": "75368408464fd777183b16c9dd35a6aa0fc19e0b",
}


class CatanrlV2Worker:
    """Own one inference process for a table of independent upstream seats."""

    def __init__(self, env):
        self.env = env
        self.process = None

    def act(self, observation):
        for action in observation.legal_actions:
            if action.kind == "REJECT_TRADE":
                return action
        if len(observation.legal_actions) == 1:
            return observation.legal_actions[0]
        if self.process is None:
            upstream = Path(required_setting("CATAN_BOT_CATANRL_V2_HOME")).resolve()
            worker = Path(required_setting("CATAN_BOT_CATANRL_V2_WORKER")).resolve()
            self.process = subprocess.Popen(
                [upstream / ".venv-benchmark/bin/python", worker],
                cwd=upstream,
                env=os.environ | {"PYTHONPATH": str(upstream / "src")},
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            )
        view = seat_document(self.env, observation)
        if observation.context.kind == "DISCARD":
            color = view["colors"][observation.player_id]
            legal = [[color, action.kind, action.resource] for action in observation.legal_actions]
        else:
            menu = {self.env._convert(action): action for action in self.env.game.playable_actions}
            legal = [action_to_json(menu[action]) for action in observation.legal_actions]
        request = {"view": view, "legal": legal}
        self.process.stdin.write(json.dumps(request) + "\n")
        self.process.stdin.flush()
        response = self.process.stdout.readline()
        if not response:
            raise RuntimeError("catanrl-v2 worker exited during a decision")
        index = json.loads(response)["index"]
        if type(index) is not int or not 0 <= index < len(legal):
            raise ValueError("catanrl-v2 worker returned an invalid action index")
        return observation.legal_actions[index]

    def close(self):
        if self.process is None:
            return
        process, self.process = self.process, None
        process.stdin.close()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        finally:
            process.stdout.close()


def identity():
    """Bind the executable policy and worker to a research cache entry."""
    upstream = Path(required_setting("CATAN_BOT_CATANRL_V2_HOME")).resolve()
    worker = Path(required_setting("CATAN_BOT_CATANRL_V2_WORKER")).resolve()
    for directory, pin in {".": REVISION, **SUBMODULE_REVISIONS}.items():
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=upstream / directory, text=True
        ).strip()
        changes = subprocess.check_output(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=upstream / directory,
            text=True,
        )
        if revision != pin or changes:
            raise ValueError(f"catanrl-v2 {directory} differs from the pinned release")
    checkpoint = upstream / "runs/ppo-4p/main/checkpoints/e003650.pt"
    checkpoint_sha256 = sha256(checkpoint.read_bytes()).hexdigest()
    if checkpoint_sha256 != CHECKPOINT_SHA256:
        raise ValueError("catanrl-v2 checkpoint differs from the pinned release")
    return {
        "revision": REVISION,
        "submodule_revisions": SUBMODULE_REVISIONS,
        "checkpoint_sha256": checkpoint_sha256,
        "worker_sha256": sha256(worker.read_bytes()).hexdigest(),
    }
