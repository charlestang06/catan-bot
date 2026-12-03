# Reproduce the competitive opening experiments

Use the project's locked environment in the assigned checkout at `fef08958819fc768dfc9627eb16af14ee7eea03b`. Its common recipe planner is the one shipped at `4a066a391add721d5e6c87cb024b479a20c50d5f`. The `hybrid/tools` overlay contains the qualified opponent definitions from `50ee89dd` and the matched game runner with public action timing. The source hashes and simulator revision appear in each run manifest. `retained/seat4_rank.py` is the same grant scorer used in the prior hard-pool experiment. [Prior hard-pool summary](retained/hard-pool-order-summary.json)

From the checkout root, use a scratch copy so verifying existing evidence and rerunning games have separate output directories.

```sh
repo=$(git rev-parse --show-toplevel)
original="$repo/docs/experiments/competitive-opening-2026-12-02"
scratch=$(mktemp -d)
cp -R "$original" "$scratch/study"
cd "$scratch/study"
tar -xzf cases.tar.gz
py="$repo/.venv/bin/python"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD:$PWD/replay-fork:$PWD/d1:$PWD/retained:$PWD/hybrid:$repo:$repo/src"
"$py" verify_panel.py
"$py" replay-fork/verify.py
"$py" replay-fork/verify_reproduction.py
"$py" d1-order/verify_order.py
"$py" port-fork/verify.py
```

The following commands re-audit both human boards and all legal menus, reproduce the fresh-board test, and replay each tournament intervention from a blank simulation. The two exact-map runners create folders beside their scripts and require fresh output names. Move the archived folders inside the scratch copy before rerunning them. Wall-clock latency varies with host load.

```sh
"$py" audit_brazil_final.py
"$py" d1/audit.py
"$py" map-audit/audit.py
"$py" study.py smoke new-smoke --workers 2
"$py" study.py fresh new-pilot --workers 6
"$py" d1-order/study_order.py smoke d1-order/new-smoke
"$py" d1-order/study_order.py evaluation d1-order/new-evaluation
mv replay-fork/smoke replay-fork/archived-smoke
mv replay-fork/evaluation replay-fork/archived-evaluation
"$py" replay-fork/replay.py smoke
"$py" replay-fork/replay.py evaluation
mv port-fork/smoke port-fork/archived-smoke
mv port-fork/evaluation port-fork/archived-evaluation
"$py" port-fork/roads.py smoke
"$py" port-fork/roads.py evaluation
```

The archive holds per-board journals, including the two independent executions of the Brazilian first-pick experiment. Final-source reruns reproduced all 100 individual game records (including smoke) byte-for-byte. A last descriptive annotation to the D1 audit also triggered a fresh order-only smoke and evaluation. All 25 paired D1 case files were byte-identical across the two executions. [Brazil reproduction receipt](replay-fork/reproduction.json) · [D1 order verification](d1-order/verify_order.py)
