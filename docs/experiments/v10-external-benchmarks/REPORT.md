# Released V10 against external four-player Catan bots

All V10 seats used the released `v10-ladder` selector from `v10.0.0` at `b7ba843e822a42874f4cac659d0cd567f10f5d39`. Each scored field used the opponent's native referee. Each board was played with the lone bot in every seat, then with the entrants' roles reversed. The results apply to the rules, observations and search budgets in each row. [Frozen protocol and reproduction commands](PROTOCOL.md) · [V10 release receipt](v10.0.0-wheel-receipt.json)

| Opponent | Boards | Lone V10 wins | Lone opponent wins | V10 gap (95% board bootstrap) | Unresolved |
| --- | ---: | ---: | ---: | ---: | ---: |
| AlphaBot, released Rust search | 8 | 29/32 | 1/32 | +87.5 pp (+75.0 to +96.9) | 0 |
| Lanzenbrecher `aru1cjq2`, 64-iteration hidden search | 2 | 4/8 | 5/8 | −12.5 pp (−25 to 0) | 0 |
| Dobre TPOMCP-TS-CR, 512-iteration pilot | 2 | 8/8 | 0/8 | +100 pp (+100 to +100) | 0 |

These 96 games cover three different native rulesets. Both two-board panels are exploratory. In the Dobre panel the interval collapses because both sampled boards gave identical results.

## AlphaBot

The lone V10 beat three AlphaBots in 29/32 games (90.6%). The lone AlphaBot beat three V10s in 1/32 (3.1%). The same board and seat favored only the lone V10 in 28 pairs. Both lone players won their respective tables in one pair, and neither did in three. V10 led on all eight boards. The board-clustered 95% interval for the **87.5-point** gap was **75.0 to 96.9 points**, with an exact board sign-flip p-value of 0.0078. All 64 games finished at 10 VP or higher. [Frozen manifest](alphabot/confirmation.manifest.json) · [64 games](alphabot/confirmation.jsonl) · [Paired results](alphabot/summary.json) · [Complete smoke games](alphabot/smoke.jsonl)

| Field | V10 wins per occupied seat-game | AlphaBot wins per occupied seat-game | V10 offers / settled offers | V10 / AlphaBot mean decision |
| --- | ---: | ---: | ---: | ---: |
| 1 V10, 3 AlphaBots | 29/32 | 3/96 | 248 / 127 | 58.9 / 403.4 ms |
| 3 V10s, 1 AlphaBot | 31/96 | 1/32 | 888 / 337 | 59.1 / 369.7 ms |

AlphaBot proposed zero trades in both fields and participated as recipient in 304 settlements. V10 proposed 1,136 representable offers, 575 of them to multiple recipients, and skipped 3,510 preferred offers outside the menu. The agents made 732 V10 and 559 AlphaBot bank or port trades. Timing measures V10's bridge round trip and AlphaBot's native decision call under concurrent benchmark load.

The pinned checkpoint uses the native 8-candidate, 96-playout, 300-turn search. AlphaBot reads the full game state, including hidden hands, development order and the referee RNG. Its root filters out trade proposals. V10 sees its own hand and public information, and its proposals can exchange only one or two identical cards for one of another resource. This is a full-game result for the Rust referee with that market and access. [Pinned AlphaBot source](https://github.com/Eli6th/catan-rl/blob/021279c56834b6203480e5292e1de7246e47bd68/rust/catan-env/src/alpha.rs) · [Pinned Rust referee](https://github.com/Eli6th/catan-rl/blob/021279c56834b6203480e5292e1de7246e47bd68/rust/catan-core/src/game.rs)

## Lanzenbrecher

The lone V10 beat three Lanzenbrechers in 4/8 games (50.0%). The lone Lanzenbrecher beat three V10s in 5/8 (62.5%). The paired gap was **−12.5 points**, with a whole-board bootstrap interval of **−25 to 0 points** and an exact sign-flip p-value of 1.00. The board differences were −25 points and zero. V10 alone won two seat pairs, Lanzenbrecher alone won three, both won two, and neither won one. Two boards give very limited resolution. All 16 scored games finished, with zero unresolved. [Frozen forward field](lanzenbrecher/forward.manifest.json) · [Continuation](lanzenbrecher/forward-resume.manifest.json) · [Frozen reciprocal field](lanzenbrecher/reciprocal.manifest.json) · [16 games](lanzenbrecher/games.jsonl) · [Paired results](lanzenbrecher/summary.json)

| Field | V10 wins per occupied seat-game | Lanzenbrecher wins per occupied seat-game | V10 offers / settled | Lanzenbrecher offers / settled |
| --- | ---: | ---: | ---: | ---: |
| 1 V10, 3 Lanzenbrechers | 4/8 | 4/24 | 281 / 39 | 330 / 192 |
| 3 V10s, 1 Lanzenbrecher | 3/24 | 5/8 | 800 / 180 | 172 / 76 |

Lanzenbrecher made 268 and 160 counters in the two fields. V10 made zero counters. V10 averaged 15.3 ms per decision in the first field and 22.8 ms in the reciprocal field. Lanzenbrecher averaged 748.5 ms per native action on the six forward continuation games with its action timing enabled. Whole games took a median 290.5 s and 146.0 s in the two fields. The timing regions and sample sizes differ.

Both agents played with hidden hands. Lanzenbrecher used the published `aru1cjq2` checkpoint and `MaxN=is` at 64 iterations per decision in its native rulebook market. The initial forward run supplied two finishes before its wall cap. The continuation supplied the other six at the original board and seat indices, with the same gameplay settings and a longer wall cap. Four separate complete smoke games validated the bridge. [Original native log](lanzenbrecher/forward.log) · [Continuation log](lanzenbrecher/forward-resume.log) · [Reciprocal log](lanzenbrecher/reciprocal.log) · [Smoke log](lanzenbrecher/native-smoke.log) · [Published checkpoint](https://huggingface.co/Lahusa/lanzenbrecher-state-value-net)

## Dobre TPOMCP-TS-CR, 512 iterations

The lone V10 beat three POMCPs in 8/8 games. The lone POMCP beat three V10s in 0/8. All eight matched seats favored only V10, with the same result on both boards. The paired gap was **+100 points** and the exact two-sided board sign-flip p-value was 0.50. All 16 games reached the victory threshold. [Frozen manifest](stacsettlers/confirmation.manifest.json) · [16 games](stacsettlers/confirmation.jsonl) · [Paired results](stacsettlers/summary.json) · [Complete reduced-budget smoke games](stacsettlers/reduced-smoke.jsonl)

| Field | V10 wins per occupied seat-game | POMCP wins per occupied seat-game | V10 offers / settled | POMCP offers / settled | V10 decision / POMCP search mean |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 V10, 3 POMCPs | 8/8 | 0/24 | 197 / 95 | 727 / 245 | 20.8 / 572.9 ms |
| 3 V10s, 1 POMCP | 8/24 | 0/8 | 677 / 226 | 295 / 69 | 17.4 / 584.0 ms |

The agents made 116 V10 and 68 POMCP bank or port trades. The timings compare V10 policy calls with native POMCP searches. The StacSettlers logs for `956740200/PPPV` and `956740201/VPPP` show Java cleanup exceptions after the referee had recorded the terminal result. Both games have matching terminal tapes and complete seat receipts, with no during-game error, fallback or stall. [Native logs, game tapes, and seat receipts](stacsettlers/native-records.tar.gz)

The Open Seat preset implements the thesis combination of conditioned action-type seeding and conditioned typed rollouts with hidden resource beliefs. The scored variant keeps those flags and four search threads. It uses 512 iterations per search. The original 10,000-iteration preset ran only in development. Forty-one completed searches took a median 21.2 s under concurrent load before those two development games were stopped. The referee uses StacSettlers’ first-accept chat trades, an unlimited resource bank, hidden hands and discards, and forced free roads when the card is legal. The pilot measures this reduced-budget entrant. [Original-budget attempt records](stacsettlers/smoke.jsonl) · [Thesis §8.5](https://era.ed.ac.uk/handle/1842/35534)

## PSRO4 v2

The public repository does not supply the reported mixture’s `population.json` or its four-player `br_09.npz`, `br_10.npz`, and `br_11.npz`. All 34 published checkpoint files inspected were two-player models. The reported four-player entrant remains unscored. The audit records the checked assets, the published recipe, the missing v1 warm start and the compute estimate for reproduction. [Checkpoint and compute audit](PSRO4-v2.md) · [Upstream four-player report](https://github.com/CarterLagasse/catanatron-agents/blob/42315bfbd5446b0b6472bd55ca07c5b5ee6bdca7/catanatron/catanatron/jax_rl/PSRO4_V2.md)
