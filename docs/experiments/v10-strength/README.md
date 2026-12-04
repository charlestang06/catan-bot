# V10 strength study

The sequential price ladder passed its frozen release test. The qualified policy is available as `v10-ladder`. It won 335 of 768 assignments versus 254 for pinned V9 (paired gain +10.55 percentage points, 95% interval +6.77 to +14.19). [Final qualification and original games](QUALIFICATION.md)

Pinned V9 is the reference for a stable V10. The first V10 prerelease won 16 of 48 confirmation games versus 22 for V9. Its release is labeled as a failed win-rate experiment. The qualification study requires an improvement of at least five percentage points on fresh boards, a positive lower 95% board-bootstrap bound, and a two-sided board-level sign-flip p-value at most 0.05. All games must finish, and both decision and offer latency must meet the limit. [Original pilot](../v10/README.md) · [Frozen protocol](PROTOCOL.md)

Each assignment pairs a board, physical seat and opponent lineup across policies. Each field uses all four seats on every board. The three equally weighted fields contain three pinned V9s, a lineup of mixed-strength bots, and a tournament-trained proxy alongside two pinned V9s. All matches use the 4,000-step production evaluator with the multi-offer market.

| Development stage | Focal games per arm | Result | Frozen implementation |
| --- | ---: | --- | --- |
| [Opening, production and prices](artifacts/screen-valid/REPORT.md) | 36 | Recipe opening with early production spending and trades won 18, versus 12 for V9. | [313cec7](https://github.com/charlestang06/colonist-rl/tree/313cec74355629511a13e671a75edf45299a7dde) |
| [Army, draft and sellers](artifacts/screen2/REPORT.md) | 36 | A city and Largest Army specialist won 15, versus 10 for V9. | [862031a](https://github.com/charlestang06/colonist-rl/tree/862031a96fb2866e9844941b1f7a739e739e9b3c) |
| [Independent validation](artifacts/validate/REPORT.md) | 120 | V9 won 42. The two early leaders won 40 and 41. The strongest combination won 43. | [862031a](https://github.com/charlestang06/colonist-rl/tree/862031a96fb2866e9844941b1f7a739e9b3c) |
| [Simulated drafts, roads and bargaining](artifacts/screen3/REPORT.md) | 60 | Adaptive bargaining won 31, versus 20 for V9. It gained 14 wins and lost three. Its median game-level p95 offer latency was 68 ms versus 14 ms. | [bf6d318](https://github.com/charlestang06/colonist-rl/tree/bf6d318e583dcf2b4ff9bf3c09faa970c3a206c8) |
| [Development cards, dice and competing sellers](artifacts/screen4/REPORT.md) | 60 | Pricing the possibility of a competing seller won 23 versus 17 for V9. Correcting the purchase search’s dice sample won 21. | [715741d](https://github.com/charlestang06/colonist-rl/tree/715741d39b76e4ef1706748abc9112ec272ce778) |
| [Independent bargaining replication](artifacts/validate-market/REPORT.md) | 144 | Adaptive bargaining won 58 versus 47, gaining 23 wins and losing 12. Combining it with a simulated draft, road choices and Army spending won 60, with a wider interval and an even result in the strong field. | [bf6d318](https://github.com/charlestang06/colonist-rl/tree/bf6d318e583dcf2b4ff9bf3c09faa970c3a206c8) |
| [Repeated offers and endgame search](artifacts/screen5/REPORT.md) | 60 | Repeated two-card requests won 26 versus 20 for V9. The fast adaptive buyer won 23. Adding public-board rollouts to that buyer produced the same 23 wins on the same assignments. | [87acc2c](https://github.com/charlestang06/colonist-rl/tree/87acc2c7e027a34dceab3741f8eec4b8aeb05447) |
| [Repricing after a settled offer](artifacts/rebid/REPORT.md) | 72 | The adaptive buyer won 29 and V9 won 24. Letting the buyer price a fresh hand after a deal or use an otherwise spare final invitation increased that to 32. | [90c31ce](https://github.com/charlestang06/colonist-rl/tree/90c31cee0f94f0b3550fa16fd5443238ac3f938f) |
| [Sequential prices on those same boards](artifacts/repeat-offers/REPORT.md) | 72 | A separate one-for-two pricing rule won 34 versus 24 for V9. It gained ground in the mixed and human-style fields and finished two wins behind V9 at the all-V9 table. | [a6ff84c](https://github.com/charlestang06/colonist-rl/tree/a6ff84c) |
| [Financing the third settlement](artifacts/funded-opening/REPORT.md) | 36 | Reranking first settlements by the chance of funding a third settlement won 18 versus 17 for V9. Both adaptive-buyer arms won 15, with identical wins and losses. | [15fbb3e](https://github.com/charlestang06/colonist-rl/tree/15fbb3eb13beee6d27b17f520ad2b384fa203a64) |
| [Purchase search and replies to incoming offers](artifacts/validate-both-sides/REPORT.md) | 96 | The combination of adaptive pricing, stratified dice and competing-seller replies won 44 versus 30 for V9. Adaptive pricing alone won 39, and both partial combinations won 37. | [cf73ab3](https://github.com/charlestang06/colonist-rl/tree/cf73ab33e3324e66717d301ee7da91f54cb548a8) |
| [Sequential pricing on the same validation boards](artifacts/ladder-validation/REPORT.md) | 96 | The sequential price ladder won 45, versus 39 for the adaptive buyer and 30 for V9. It gained 26 wins and lost 11 against V9. | [cf73ab3](https://github.com/charlestang06/colonist-rl/tree/cf73ab33e3324e66717d301ee7da91f54cb548a8) |
| [Replicating purchase search and seller replies](artifacts/combined-replication/REPORT.md) | 72 | The combined adaptive buyer won 31 versus 24 for V9 on the repeated-offer boards. The standalone price ladder won 34. | [a6ff84c](https://github.com/charlestang06/colonist-rl/tree/a6ff84c3779e26c57b3dfa1597f0f8b22fb7a3c1) |
| [Combining the ladder with search and seller replies](combined-ladder.md) | 72 | On fresh boards the combination won 37, versus 35 for the ladder and 32 for V9. The change over the ladder was +2.78 points (95% interval −5.56 to +12.50). | [0d046fe](https://github.com/charlestang06/colonist-rl/tree/0d046feaa134a9e83a25a32dc21a4517c87e7837) |

Adaptive trading asked for an extra card when a rival appeared able and willing to pay. It acquired 1.32 cards per settled outgoing offer, versus 1.07 for V9, and it closed 8.80 outgoing deals per game versus 8.62. Its net card intake improved by 2.90 per game, with a board-bootstrap 95% interval of 2.43 to 3.35. Those results support a pricing improvement. [Trade outcomes](market-effects-screen3.json)

On 144 independent assignments, the adaptive buyer paid 0.972 cards per card acquired versus 1.260 for V9. It closed 10.13 outgoing deals per game versus 8.67. Its net card intake improved by 2.81 per game (95% board-bootstrap interval 2.38 to 3.26). Its win rate rose by 7.64 percentage points (95% interval 0.00 to 15.28, two-sided sign-flip p = 0.090). All three opponent fields contributed wins. [Replicated trade outcomes](market-effects-validate-market.json)

Across the four registered replications of the adaptive buyer, it won 149 of 372 assignments versus 121 for V9. It gained 65 wins and lost 37, a 7.53-point improvement (95% interval 2.69 to 12.10). The later 36-assignment opening study also ran that buyer and observed 15 wins versus 17. [Registered adaptive-buyer replication](buyer-replication.json)

Three development panels compared both pricing strategies directly. On 228 unique assignments, the sequential price ladder won 105, the fast adaptive buyer 91 and V9 74. The ladder gained 13.60 points against V9 (95% interval 7.46 to 19.74). Its 6.14-point lead over the adaptive buyer had a 95% interval of 0.00 to 12.28. Against three pinned V9 opponents the ladder won 19 of 76, versus 21 for V9. The mixed and human-style tables produced most of the gains. [Matched analysis](price-comparison.json)

The initial opening-and-spending screen stopped when the quote contract rejected NumPy integer card counts from an experimental seller. The repaired nine-arm manifest reused valid blocks at the same frozen source. The corrected seller was evaluated on separate second-screen boards. Each linked report includes uncertainty, all fields, unresolved-game counts, timings and original checksummed records.

## Released price ladder implementation

The released player uses V9’s move policy with the sequential price ladder. Its offline audit compares every proposed price and ordered audience on 370 archived opportunities. Its 48 full-game records matched the original research outcomes on six development boards, and four ladder workers completed an official native game in 46 turns. The existing native and matched-game implementation receipts in this directory belong to the adaptive-market candidate at `51e690b`. [Price ladder implementation audit](ladder/README.md) · [Ladder native receipt](ladder/native/receipt.json) · [Adaptive-market native receipt](native/receipt.json)

## Reproduce a panel

Use the implementation linked for the stage. Start Python with the declared hash seed and one BLAS thread per process. The runner also binds the engine, packages, Python runtime, checkpoints and hash probe in each receipt. The existing runner can resume the simulation and reuse complete compatible blocks. [Runner documentation](../../v9-research.md)

To recompute the analysis from existing game records, extract that stage’s receipts into an empty directory. The following example uses the larger development validation.

```sh
study=docs/experiments/v10-strength
work=$(mktemp -d)
tar -xzf "$study/artifacts/validate/receipts.tar.gz" -C "$work"
PYTHONPATH=src .venv/bin/python "$study/analyze.py" "$work/records" "$work/cache"
```
