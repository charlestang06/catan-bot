# Repeat the discard experiment

The frozen schedule identifies the terrain, number tokens, ports, focal seat, opponent field and chance seed for each physical board. The screen and confirmation use disjoint boards. Each game uses corrected native scoring, stock trade pricing and the original shuffle and turn-keyed chance conventions. The natural continuations change the remaining future at a stock discard decision. [Frozen schedule and input hashes](freeze.json) · [Selection criteria](PROTOCOL.md)

With the repository's installed environment, run the following from the repository root. The existing freeze verifies the protocol and both implementation files.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
.venv/bin/python docs/experiments/v8-strategic-continuations/discard/study.py archive
.venv/bin/python docs/experiments/v8-strategic-continuations/discard/study.py screen --workers 2
.venv/bin/python docs/experiments/v8-strategic-continuations/discard/study.py natural --workers 2
.venv/bin/python docs/experiments/v8-strategic-continuations/discard/study.py check
.venv/bin/python docs/experiments/v8-strategic-continuations/discard/verify.py
```

The optional `study.py holdout --workers 2` command checks the frozen advancement rule before running the reserved 128-board panel. The verifier checks the native points and Longest Road flag on the motivating board and one completed fresh instance of each observed scoring-build type.
