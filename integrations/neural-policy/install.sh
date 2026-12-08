#!/usr/bin/env bash
# Build the observation-only CPU inference bridge against a local pinned installation.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$here/../.." && pwd)
install_dir=${CATAN_BOT_LANZENBRECHER_HOME:-${COLONIST_LANZENBRECHER_HOME:-"$repo/runs/lanzenbrecher"}}
export CATAN_BOT_LANZENBRECHER_HOME="$install_dir"
sdk=$(command -v "${DOTNET:-dotnet}") || { echo 'Set DOTNET to the .NET 10 SDK executable.' >&2; exit 1; }
"$repo/integrations/lanzenbrecher/install.sh"
install_dir=$(cd -- "$install_dir" && pwd)
out=${CATAN_BOT_NEURAL_PRIOR_DIR:-${COLONIST_NEURAL_PRIOR_DIR:-"$install_dir/neural-prior"}}
mkdir -p -- "$out"
out=$(cd -- "$out" && pwd)
# Publish the complete immutable build before switching the active pointer.
build=$(mktemp -d "$out/.build.XXXXXXXX")
trap 'rm -rf -- "$build"' EXIT
"$sdk" build "$here/NeuralPrior.csproj" -c Release --nologo -o "$build/out" \
    -p:ArenaDir="$install_dir/arena" -p:BaseIntermediateOutputPath="$build/obj/" -p:UseAppHost=false
for file in NeuralPrior.dll NeuralPrior.deps.json NeuralPrior.runtimeconfig.json Agents.dll Common.dll \
        Microsoft.ML.OnnxRuntime.dll System.Numerics.Tensors.dll YamlDotNet.dll; do
    test -s "$build/out/$file"
done
python3 - "$build/out" "$out" <<'PYBUILD'
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

source, dest = map(Path, sys.argv[1:])
for extra in source.glob("*.pdb"):
    extra.unlink()
files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source.iterdir() if p.is_file()}
digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
target = (dest / "current").resolve()
if target.name != digest or not target.is_dir() or files != {
    p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in target.iterdir() if p.is_file()
}:
    generation = Path(tempfile.mkdtemp(prefix=".version-", dir=dest))
    target = generation / digest
    source.rename(target)
link = dest / f".current-{os.getpid()}"
try:
    link.symlink_to(target.relative_to(dest), target_is_directory=True)
    os.replace(link, dest / "current")
finally:
    link.unlink(missing_ok=True)
PYBUILD
printf 'Built the experimental neural prior in %s\n' "$out/current"
