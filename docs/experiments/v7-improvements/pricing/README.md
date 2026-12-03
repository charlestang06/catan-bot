# Learned domestic pricing with v8

`LearnedTradePlanner()` uses v8's normal actions and preserves its protected offers. When that proposer abstains, a conditional-logit model can propose a trade that makes a road or development purchase affordable. Its eight STAC-trained coefficients, feature construction, legal targets, stable tie order and recipient safeguards are unchanged from the upstream scorer. Both price paths yield to a guaranteed v8 Road Building finish. [Upstream scorer](https://github.com/charlestang06/colonist-rl/blob/a691c401256c738205284ade398be7f0abc2c775/src/colonist_rl/planner/learned_trade.py)

Use `--candidate planner --planner-pricing learned` in `simulate` or `evaluate`, or pass `planner_pricing="learned"` to the Python evaluation API. The default price policy remains protected. In the retained STAC league position, the learned scorer offers one sheep for a brick to seat 1. In two native eight-point test positions the original protected and learned proposers each offered sheep for wheat. V8 kept the hand and played its winning Road Building card. [League position](stac-offer.json.gz) · [Production regressions](../../../../tests/test_learned_trade_planner.py)

## Fresh v8 compatibility games

| Protected-price opponents | Matched boards | Protected v8 wins | Learned v8 wins | Learned-only wins | Protected-only wins |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three v7 peers | 16 | 4 | 6 | 4 | 2 |
| One v7 peer, ore–wheat–sheep and port specialists | 16 | 7 | 7 | 4 | 4 |
| **All** | **32** | **11** | **13** | **8** | **6** |

All 64 games ended with a native winner. Protected v8 sent 87 offers and 59 were accepted. Learned v8 sent 258 offers and 135 were accepted, including 77 of its 164 fallback offers. Its full offer matched the upstream scorer at every one of its 545 windows. Diversion by the Road Building win guard occurred only in the separate regression positions. Eight gained and six lost wins on fresh boards give little precision about v8's overall strength. [Fresh paired results](result.json) · [Every completed game](games.jsonl.gz)

## Upstream v7 results

On 384 confirmation boards covering all four focal seats, learned pricing won 559 of 1,536 assignments and protected pricing won 449. The paired gain was 110 wins, or 7.16 percentage points. The whole-board 95% interval was +4.43 to +9.90 points. The destination-aware price variant won 554, five fewer than learned. These games used one proposal decision per turn and protected-price opponents. [Independent primary verification](https://github.com/charlestang06/colonist-rl/blob/95edd49a247f261ebf2a1aa913b07f7b5105b16e/docs/experiments/v7-trade-promotion/analysis/confirmation-verification.json)

When all three opponents also used learned pricing, learned v7 won 92 of 384 assignments and protected v7 won 85 across 96 new boards. The paired difference was +1.82 percentage points (whole-board 95% interval −2.86 to +6.51). The lower bound cleared the registered −4-point threshold for a material reversal. The interval also covers zero. The v7 promotion study has a separate recipient-selection gate before its final decision. Learned pricing is opt-in for this v8 release. [Adopted-table results](https://github.com/charlestang06/colonist-rl/blob/a0d4876ab3f3726471fede7e0c9ad35c43d40b92/docs/experiments/v7-trade-promotion/adoption/summary.json) · [Recipient-selection protocol](https://github.com/charlestang06/colonist-rl/blob/a0d4876ab3f3726471fede7e0c9ad35c43d40b92/docs/experiments/v7-trade-promotion/partner-evaluation/PROTOCOL.md)

## Reproduction

Use the [reproduction guide](../REPRODUCE.md) to restore the source measured by the published journal. The runner reads the upstream scorer from Git object `a691c401` and compares its full offer, including the identifier, at each learned v8 window on the same observation and planner memory. The only allowed difference is a veto by the new Road Building proof. Each pricing policy plays the full game through the normal v8 dispatcher. The once-per-turn limit, public offer validation, current legal-action identity, deck order, common dice and native terminal points are all checked. [Fresh-panel design](PROTOCOL.md)

```sh
PYTHONPATH=src:. "$study_python" docs/experiments/v7-improvements/pricing/panel.py
"$study_python" -m pytest -q tests/test_learned_trade_planner.py tests/test_finish_protected_priced_trade.py
```
