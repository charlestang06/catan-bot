#!/usr/bin/env bash
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)
baseline=$(cd "${1:?Supply the Compact256 research checkout}" && pwd)
target=${2:?Supply a fresh runtime directory}
mode=${3:-confirmation}
case "$mode" in
  confirmation|mixed) ;;
  *) printf 'Unknown runtime mode %s\n' "$mode" >&2; exit 2 ;;
esac

mkdir "$target"
target=$(cd "$target" && pwd)
cp -R "$baseline/src" "$target/src"
cp "$baseline/pyproject.toml" "$target/pyproject.toml"
ln -s "$baseline/runs" "$target/runs"

for patch in compact256-runtime compact256-v89w-runtime compact256-catanrl-v2-runtime; do
  git -C "$target" apply "$here/$patch.patch"
done
if [[ "$mode" == mixed ]]; then
  git -C "$target" apply "$here/mixed-runtime.patch"
fi
for adapter in catanatron_players v89w catanrl_v2; do
  cp "$repo/src/colonist_rl/adapters/$adapter.py" "$target/src/colonist_rl/adapters/"
done
