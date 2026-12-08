# Test lanes

The [Tests workflow](../.github/workflows/tests.yml) runs the simulator, market, evaluator, routing, and research-cache tests on pull requests and pushes to main. It reports the 15 slowest tests.

Run the same lane locally with the following commands.

```sh
uv sync --locked --extra dev
PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  uv run --no-sync python -m pytest -q -m 'not gameplay' --durations=15 \
  tests/test_simulator.py tests/test_dynamic_market.py tests/test_v10_market.py \
  tests/test_v9_trade_market.py tests/test_v9_research.py \
  tests/test_compact256_release.py tests/test_v9_default.py tests/test_evaluation.py tests/test_neural_production.py \
  tests/test_research_archive.py tests/test_package_name.py
```

The scheduled and manually dispatched extended job collects the full suite, including real games and archived replays. It enables the local Chromium smoke test and fetches the Git history needed by provenance tests. Use these commands to run that coverage locally.

```sh
uv sync --locked --extra dev --extra browser
uv run --no-sync playwright install chromium
CATAN_BOT_BROWSER_SMOKE=1 PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  uv run --no-sync python -m pytest -q --durations=25
```

The separate desktop job compiles and tests JSettlers with Java 17 and the checksummed 2.6.10 release jar. Set `JSETTLERS_JAR` if the jar lives outside the default directory. CUDA and MPS cases run on machines with those backends. Check the skip reasons with `-rs` when running the suite on those machines. [JSettlers setup](../integrations/jsettlers/README.md)

The public-round training probe is available through `uv run python -m catan_bot.public_round_probe`.

## Historical checks

The workflow also runs two archived test suites from separate, pinned checkouts. Each checkout installs its own lockfile.

| Check | Source revision | Coverage |
| --- | --- | --- |
| Public fact replay | `6566d301782e8b2c70925621a29caa9dadc85752` | The exact recorded route, atomic report publication, and audited native sources with Catanatron `82aae93` |
| Road Building | `87469a91ccb81649964e21e891b11d348563f179` | Two recorded winning turns, including the checksummed peer-game prefix |

The current suite separately checks the present-day CLI, rejects replay inputs bound to the wrong engine, and exercises Road Building from archived public roots and live legal menus. Frozen results retain their original source and engine identities. [Research entry points](../research/README.md)
