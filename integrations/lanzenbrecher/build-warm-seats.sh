#!/bin/sh
# Rebuild the first-party Compact256 host with the .NET 10 SDK (no NuGet dependencies).
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
dotnet=${DOTNET_SDK:-dotnet}
version=$("$dotnet" --version)
case "$version" in
    10.*) ;;
    *) echo "Use a .NET 10 SDK" >&2; exit 2 ;;
esac
sdk=$("$dotnet" --list-sdks | awk -v version="$version" '$1 == version {sub(/^.*\[/,""); sub(/\]$/,""); print; exit}')
ref=$(find "$sdk/../packs/Microsoft.NETCore.App.Ref" -type d -name net10.0 | sort | tail -1)
assets="$root/src/colonist_rl/adapters/compact_assets"
"$dotnet" "$sdk/$version/Roslyn/bincore/csc.dll" -nologo -deterministic -optimize+ -target:exe \
    "-out:$assets/WarmSeats.dll" \
    "-reference:$ref/System.Runtime.dll,$ref/System.Console.dll,$ref/System.Collections.dll,$ref/System.Collections.Concurrent.dll,$ref/System.Runtime.Loader.dll,$ref/System.Threading.Thread.dll,$ref/System.Text.Json.dll" \
    "$assets/WarmSeats.cs"
