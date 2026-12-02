# Catanatron upgrade candidate

The isolated candidate pins Catanatron 3.3.0 at
`ecf931181b9a65bb4116a2153fb78c16f1438e00`. It preserves the public
observation contract, atomic discards and the corrected board shim.

The wrapper shuffles the development deck using the engine's per-game
RNG. Before execution it applies the wrapper RNG state to that engine,
which preserves the matched runner's explicit dice and steal streams.
It saves the resulting state after the action. Direct upstream
`Game.copy()` shares an RNG object. The matched runner forks with
`deepcopy`, which the injected-dice test checks for isolation.

The upstream board now rejects extension through an opponent settlement
in the regression fixture. The stale-cache fixture injects the historical
cache after a legal cut, so it still tests repair of corrupted input.
Twelve corrected-engine games reproduced byte-identical setup journals
and terminal records under both pins. The comparison includes action
digests, dice rolls, scores, and winners. Boards 413 and 415 used mixed
opponents. Board 414 used heuristics. All four focal seats ran on each
board. Board 413 used chance seed 8271 plus its seat index. The other
boards used 8271 plus four times the board ID plus the seat index.
This is a replay smoke, and a larger compatibility panel is still needed.

The native opponent identities are audited against the old revision.
Several of their source files changed upstream. Keep the exact source
checks and qualify new identities before enabling those opponents with
the new pin. Historical replay packets also bind the old engine revision.
Run those artifacts in a checkout with their original environment, or
recollect equivalent fixtures under the new revision for current-engine
tests. Keep the archived provenance intact.

The full candidate suite reported 2,146 passed, six failed, two skipped,
and 48 passing subtests. The failures were the native-opponent source
audit and five public replay tests requiring the previous pin. The
separately added RNG-isolation test passed. The production pin remains
at `82aae93` pending compatibility work.
