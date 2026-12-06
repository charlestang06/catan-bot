#!/usr/bin/env bash
set -euo pipefail

usage="Usage: $0 [--desktop] [--v12 [--smoke] | --v10 | --v10-joke | --v10-ladder | --v10-ladder-forecast | --v10-joint-hand-forecast | --v10-stock-hands | --v10-pilot | --v9-hand-forecast | --v10-hand-forecast | --v9 | --dynamic-trading | --negotiated-pricing | --dynamic-v1 | --learned-contests | --v9-dynamic-control | --v9-discard-heuristic | --v9-discard-value | --v9-discard-search | --v9-directed | --v9-robber | --v9-neural-value | --v9-robber-neural-value | --v8 | --human-trained] (default: V10 individualized price ladder)"
desktop=false
if [[ "${1:-}" == --desktop ]]; then
    desktop=true
    shift
fi

native=false
case "$#:${1:-}" in
    1:--v12|2:--v12)
        if [[ $# == 2 && "$2" != --smoke ]]; then echo "$usage" >&2; exit 2; fi
        native=true
        shift ;;
    0:|1:--v10) export CATAN_PRACTICE_OPPONENT=v10 ;;
    1:--v9|1:--dynamic-trading) export CATAN_PRACTICE_OPPONENT=v9-dynamic ;;
    1:--negotiated-pricing) export CATAN_PRACTICE_OPPONENT=v9-negotiated ;;
    1:--learned-contests) export CATAN_PRACTICE_OPPONENT=v9-learned-contest ;;
    1:--dynamic-v1) export CATAN_PRACTICE_OPPONENT=v9-dynamic-control ;;
    1:--v10-joke|1:--v10-ladder-forecast|1:--v10-ladder|1:--v10-joint-hand-forecast|1:--v10-stock-hands|1:--v10-pilot|1:--v9-hand-forecast|1:--v10-hand-forecast|1:--v9-dynamic-control|1:--v9-discard-heuristic|1:--v9-discard-value|1:--v9-discard-search|1:--v9-directed|1:--v9-robber|1:--v9-neural-value|1:--v9-robber-neural-value|1:--v8|1:--human-trained)
        export CATAN_PRACTICE_OPPONENT="${1#--}" ;;
    1:--help) echo "$usage"; exit 0 ;;
    *) echo "$usage" >&2; exit 2 ;;
esac

root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
runtime="$root/runs/jsettlers"
version=2.6.10
filename="jsettlers-$version-full.jar"
sha256=88d31577d12242cccf5b44ba378ec70a8ac51fac1359d89ed471c1e0068c2844
jar=${JSETTLERS_JAR:-"$runtime/$filename"}
python=${CATAN_PYTHON:-"$root/.venv/bin/python"}

if ! command -v javac >/dev/null || ! command -v java >/dev/null; then
    echo 'Install a JDK (11 or newer) and put java and javac on PATH.' >&2
    exit 1
fi
if [[ ! -x "$python" ]]; then
    if [[ -n "${CATAN_PYTHON:-}" ]]; then
        echo "Python is not executable: $python" >&2
        exit 1
    fi
    uv sync --locked
fi

export PYTHONPATH="$root/src${PYTHONPATH:+:$PYTHONPATH}"
if [[ "$native" == true ]]; then
    "$python" -B -m colonist_rl v12 --verify >/dev/null
fi

mkdir -p "$runtime/build"
verify_jar() {
    local actual
    actual=$(shasum -a 256 < "$1")
    if [[ "${actual%% *}" != "$sha256" ]]; then
        echo "Expected the official JSettlers2 $version full JAR: $1" >&2
        exit 1
    fi
}
if [[ ! -f "$jar" && -z "${JSETTLERS_JAR:-}" ]]; then
    download=$(mktemp "$runtime/.jsettlers-download.XXXXXX")
    trap 'rm -f "$download"' EXIT
    curl -fL "https://github.com/jdmonin/JSettlers2/releases/download/release-$version/$filename" \
        -o "$download"
    verify_jar "$download"
    mv "$download" "$jar"
    trap - EXIT
else
    if [[ ! -f "$jar" ]]; then
        echo "JSettlers JAR does not exist: $jar" >&2
        exit 1
    fi
    verify_jar "$jar"
fi

if [[ "$native" == true ]]; then
    build=$(mktemp -d "$runtime/v12-build.XXXXXX")
    trap 'rm -rf -- "$build"' EXIT
    javac --release 11 -encoding UTF-8 -cp "$jar" -d "$build" \
        integrations/jsettlers/java/colonist/jsettlers/*.java \
        integrations/jsettlers/java/soc/client/PlannerPractice.java \
        integrations/jsettlers/v12/java/{osp/jsettlers,soc/client}/*.java
    java_opts=(-Dosp.publicPracticeObservations=true "-Dosp.v12.python=$python")
    if [[ "${1:-}" == --smoke ]]; then java_opts+=(-Djava.awt.headless=true); fi
    java "${java_opts[@]}" -cp "$build:$jar" soc.client.NativePractice "$@"
    exit $?
fi

javac --release 8 -encoding UTF-8 -cp "$jar" -d "$runtime/build" \
    integrations/jsettlers/java/colonist/jsettlers/*.java \
    integrations/jsettlers/java/soc/client/PlannerPractice.java

replay_dir=
if [[ "${CATAN_REPLAY:-false}" == true ]]; then
    replay_dir="$runtime/replays"
fi
java_command=java
if [[ "$desktop" == false ]]; then
    export JSETTLERS_PRACTICE_JAVA
    JSETTLERS_PRACTICE_JAVA=$(command -v java)
    java_command="$root/integrations/jsettlers/web/practice-bin/java"
fi
exec "$java_command" -Dcatan.python="$python" -Dcatan.trace="${CATAN_TRACE:-false}" \
    -Dcatan.replayDir="$replay_dir" \
    -cp "$runtime/build:$jar" soc.client.PlannerPractice
