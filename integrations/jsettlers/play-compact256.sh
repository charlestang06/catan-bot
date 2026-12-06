#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
study=${COLONIST_COMPACT256_HOME:-"$root/runs/v11-compact-policy-20261204"}
launcher="$study/integrations/lanzenbrecher/compact_practice.py"
if [[ ! -x "$study/.venv/bin/python" || ! -f "$launcher" ]]; then
    echo "Compact256 Practice installation missing at $study" >&2
    exit 1
fi

exec "$study/.venv/bin/python" -B "$launcher" "$@" --visits 256
