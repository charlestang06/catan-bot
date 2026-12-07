#!/usr/bin/env bash
set -euo pipefail

checkout=${1:?Supply a new or existing dedicated catanrl-v2 checkout path}
tag=openhex-4p-v2.4
revision=431eb35975f14184a555322b35da1b0afbb2d604
asset=ppo-4p--main--e003650-813b2c61338f.tar.gz
digest=a89cbd11f9dadedd43ef9d0dfa3a3c7c3f840bf7414f9407e4fd9b8546fc693d

if [[ ! -d "$checkout/.git" ]]; then
  git clone --depth 1 --branch "$tag" https://github.com/mcrco/catanrl-v2 "$checkout"
fi
cd "$checkout"
[[ "$(git rev-parse HEAD)" == "$revision" ]]
git submodule update --init --depth 1 engine/cppanatron third_party/catanatron
[[ "$(git -C engine/cppanatron rev-parse HEAD)" == 536762189603cd2394e606d110cc87faf170f430 ]]
[[ "$(git -C third_party/catanatron rev-parse HEAD)" == 75368408464fd777183b16c9dd35a6aa0fc19e0b ]]

archive=$(mktemp)
trap 'rm -f "$archive"' EXIT
curl --fail --silent --show-error --location \
  "https://github.com/mcrco/catanrl-v2/releases/download/$tag/$asset" -o "$archive"
printf '%s  %s\n' "$digest" "$archive" | shasum -a 256 -c -
tar -xzf "$archive"

uv venv --allow-existing --python 3.11 .venv-benchmark
uv pip install --python .venv-benchmark/bin/python \
  ./engine/cppanatron ./third_party/catanatron 'numpy<2' torch pyyaml "gymnasium==0.29.1"

PYTHONPATH="$PWD/src:$PWD/tests/bridge" .venv-benchmark/bin/python - <<'PY'
import torch

from bridge_games import lockstep
from catanrl.bridge.agent import ViewAgent, check_fair

torch.set_num_threads(1)
agent = ViewAgent("POLICY:ckpt=ppo-4p/main@e3650#813b2c61338f", strict=True)
check_fair(agent.native, 4)
table = lockstep("base-4p", 0)
legal = table.playable_json()
assert len(legal) > 1
choice = agent.decide(table.view(table.current_seat), legal)
assert any(choice is offered for offered in legal)
assert agent.stats["decisions"] == 1
print("Pinned four-player policy selected a legal opening on CPU")
PY
