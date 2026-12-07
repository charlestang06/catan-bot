"""Build and install the Practice worker beside the operator's authorized Compact256 package."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from colonist_rl.adapters import compact256_runtime as runtime
from colonist_rl.adapters.compact256_practice import PRACTICE_PIN, installed_package

HERE = Path(__file__).resolve().parent
RECIPE = Path("docs/experiments/v11-compact-policy/target/original-focal/current-publisher/"
              "compact-all-roles/native-proposer/prewarm/device-budget/device.py")
ASSEMBLIES = {"worker/Agents.dll", "worker/OpenSeat.dll"}


def build(study, root):
    spec = importlib.util.spec_from_file_location("compact_build_recipe", study / RECIPE)
    recipe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(recipe)
    inputs = recipe.up
    for name in ("Agents", "Common", "Simulation", "OpenSeat"):
        shutil.copytree(inputs.UP / name, root / name, ignore=shutil.ignore_patterns("bin", "obj"))
    subprocess.run(["patch", "-p1", "-i", str(inputs.N / "macos-onnx.patch")], cwd=root, check=True)
    for name, source in recipe.warm.sources().items():
        (root / "Agents" / name).write_text(source)
    (root / "OpenSeat/SeatAgent.cs").write_text(recipe.open_seat())
    patch = HERE / "root-menu.patch"
    subprocess.run(["patch", "-F0", "-p1", "-i", str(patch)], cwd=root, check=True)
    assets = root / "Agents/Artifacts"
    assets.mkdir(exist_ok=True)
    (assets / inputs.GRAPH.name).symlink_to(inputs.GRAPH)
    (root / "NuGet.Config").write_text("<configuration><packageSources><clear/></packageSources></configuration>")
    env = os.environ | {"DOTNET_PROCESSOR_COUNT": "1", "DOTNET_GCHeapCount": "1",
                        "DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_CLI_HOME": str(root),
                        "NUGET_PACKAGES": str(inputs.PACKAGES)}
    output = root / "compiled"
    subprocess.run([str(inputs.SDK), "build", "OpenSeat/OpenSeat.csproj", "-c", "Release", "-o", str(output),
                    "--nologo", "-m:1", "-p:UseSharedCompilation=false", "-p:NuGetAudit=false",
                    "-p:DownloadStateValueNet=false", f"-p:PathMap={root}=/_/compact-proposer"],
                   cwd=root, env=env, check=True)
    return output


def install(study):
    base = runtime._configuration()
    runtime.compact_identity(base)
    destination = installed_package(base)
    if destination.exists():
        return runtime._verified_identity(destination, PRACTICE_PIN)
    # The external release sources stay private. Only the two rebuilt assemblies change.
    with tempfile.TemporaryDirectory() as build_tmp, tempfile.TemporaryDirectory(dir=destination.parent) as stage_tmp:
        compiled = build(study, Path(build_tmp).resolve())
        staged = Path(stage_tmp) / "package"
        manifest = json.loads((base / "manifest.json").read_bytes())
        for name in manifest["files"]:
            source = base / name
            target = staged / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if name in ASSEMBLIES:
                binary = compiled / target.name
                shutil.copy2(binary, target)
                manifest["files"][name] = runtime._sha256(target)
                manifest["payload_bytes"] += binary.stat().st_size - source.stat().st_size
            else:
                shutil.copy2(source, target)
        manifest["base_manifest_sha256"] = runtime.MANIFEST_SHA256
        manifest["practice_patch_sha256"] = runtime._sha256(HERE / "root-menu.patch")
        (staged / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        identity = runtime._verified_identity(staged, PRACTICE_PIN)
        try:
            staged.rename(destination)
        except OSError:
            if not destination.is_dir():
                raise
            return runtime._verified_identity(destination, PRACTICE_PIN)
        return identity


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path, help="authorized original Compact256 research checkout")
    print(json.dumps(install(parser.parse_args().study.resolve()), indent=2))
