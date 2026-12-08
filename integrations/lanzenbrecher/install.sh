#!/usr/bin/env bash
set -euo pipefail

integration=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$integration/../.." && pwd)
install_dir=${CATAN_BOT_LANZENBRECHER_HOME:-${COLONIST_LANZENBRECHER_HOME:-"$repo/runs/lanzenbrecher"}}
if [[ -d "$install_dir" ]]; then
    if [[ -x "$install_dir/dotnet/dotnet" && -f "$install_dir/worker/OpenSeat.dll" \
        && -f "$install_dir/arena/state_value_net-aru1cjq2.onnx" \
        && -f "$install_dir/upstream/Bridges/catanatron/drive.py" ]]; then
        printf 'Lanzenbrecher is installed at %s\n' "$install_dir"
        exit 0
    fi
    printf 'Choose a new installation directory. %s already exists.\n' "$install_dir" >&2
    exit 1
fi

if ! dotnet_path=$(command -v "${DOTNET:-dotnet}"); then
    printf 'Install the .NET 10 SDK or set DOTNET to its executable.\n' >&2
    exit 1
fi
sdk_dir=$(python3 -c 'import sys; from pathlib import Path; print(Path(sys.argv[1]).resolve().parent)' "$dotnet_path")
if ! "$dotnet_path" --list-sdks | awk '/^10\./ { found = 1 } END { exit !found }'; then
    printf 'The .NET 10 SDK is required to build the pinned Open Seat worker.\n' >&2
    exit 1
fi

mkdir -p -- "$(dirname -- "$install_dir")"
staging=$(mktemp -d "$(dirname -- "$install_dir")/.lanzenbrecher.XXXXXXXX")
trap 'rm -rf -- "$staging"' EXIT
upstream="$staging/upstream"
commit=aabaa1912bd971265109e3eab15f9a340878142a
model=state_value_net-aru1cjq2.onnx

mkdir -p -- "$upstream"
git -C "$upstream" init --quiet
git -C "$upstream" fetch --quiet --depth=1 https://github.com/OfficialLahusa/Lanzenbrecher.git "$commit"
git -C "$upstream" checkout --quiet --detach "$commit"
if [[ $(uname -s) == Darwin ]]; then
    git -C "$upstream" apply "$integration/macos-onnx.patch"
fi

mkdir -p -- "$upstream/Agents/Artifacts"
checkpoint="$upstream/Agents/Artifacts/$model"
curl --retry 2 --fail --silent --show-error --location \
    "https://huggingface.co/Lahusa/lanzenbrecher-state-value-net/resolve/main/$model" \
    --output "$checkpoint"
printf '%s  %s\n' 798e8bce4cfb7ea4cb140be2bff5c41ea6a425b8dd7a179eb2184ea79ed67207 "$checkpoint" | shasum -a 256 -c -

"$dotnet_path" build "$upstream/Arena/Arena.csproj" -c Release -p:DownloadStateValueNet=false -o "$staging/arena"
"$dotnet_path" build "$upstream/OpenSeat/OpenSeat.csproj" -c Release -p:DownloadStateValueNet=false -o "$staging/worker"
mkdir -p -- "$staging/dotnet"
cp -R "$sdk_dir/dotnet" "$sdk_dir/host" "$sdk_dir/shared" "$staging/dotnet/"

python3 - "$staging" "$install_dir" <<'PY'
from pathlib import Path
import sys

staging, destination = map(Path, sys.argv[1:])
staging.rename(destination)
PY
printf 'Installed Lanzenbrecher at %s\n' "$install_dir"
