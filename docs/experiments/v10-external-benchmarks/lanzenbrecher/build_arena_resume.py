"""Compile the patched Arena against the existing native build without another restore."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dotnet_root", type=Path)
    parser.add_argument("original_arena", type=Path, help="Arena project directory of the original build")
    parser.add_argument("patched_arena", type=Path, help="Arena project directory with the resume patch")
    parser.add_argument("output", type=Path, help="New directory for the continuation build")
    args = parser.parse_args()
    dotnet = args.dotnet_root.resolve()
    output = args.output.resolve()
    shutil.copytree(args.original_arena / "bin/Release/net10.0", output)
    compiler = next(dotnet.glob("sdk/10.0.404/Roslyn/bincore/csc.dll"))
    standard = next(dotnet.glob("packs/Microsoft.NETCore.App.Ref/*/ref/net10.0"))
    sources = sorted(p for p in args.patched_arena.rglob("*.cs") if "obj" not in p.relative_to(args.patched_arena).parts)
    generated = args.original_arena / "obj/Release/net10.0"
    for path in generated.glob("*.cs"):
        if path.name.endswith(("GlobalUsings.g.cs", "AssemblyInfo.cs", "AssemblyAttributes.cs")):
            sources.append(path)
    dependencies = ("Agents.dll", "Common.dll", "Microsoft.ML.OnnxRuntime.dll", "YamlDotNet.dll",
                    "System.Numerics.Tensors.dll")
    references = sorted(standard.glob("*.dll")) + [output / name for name in dependencies]
    command = [dotnet / "dotnet", compiler, "-nologo", "-target:exe", "-langversion:preview",
               "-nullable:enable", "-optimize+", f"-out:{output / 'Arena.dll'}"]
    command.extend(f"-reference:{path}" for path in references)
    command.extend(sources)
    subprocess.run(command, check=True,
                   env={**os.environ, "DOTNET_ROOT": str(dotnet), "DOTNET_PROCESSOR_COUNT": "2"})


if __name__ == "__main__":
    main()
