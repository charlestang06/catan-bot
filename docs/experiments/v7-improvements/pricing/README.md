# Learned domestic pricing with v8

Standard four-player `PlannerPolicy()` uses guarded learned pricing by default. It first considers protected point-building offers. After a pass, the STAC-trained model can propose terms that make a road or development purchase affordable. Both branches yield to a guaranteed v8 Road Building finish. [Integrated player](../../../../src/colonist_rl/planner/policy.py) · [Learned offer scorer](../../../../src/colonist_rl/planner/learned_trade.py)

For a protected-price comparison, run `simulate` or `evaluate` with `--candidate planner --planner-pricing protected`, or instantiate `PlannerPolicy(learned_trades=False)`. On one retained STAC league position the learned scorer offers one sheep for a brick to seat 1. In two eight-point simulator positions the older protected and learned proposers each offered sheep for wheat. V8 kept its hand and played its winning Road Building card. [League position](stac-offer.json.gz) · [Production regressions](../../../../tests/test_learned_trade_planner.py)

## Original 32-board v8 compatibility panel

| Protected-price opponents | Matched boards | Protected v8 wins | Learned v8 wins | Learned-only wins | Protected-only wins |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three v7 peers | 16 | 4 | 6 | 4 | 2 |
| One v7 peer, ore–wheat–sheep and port specialists | 16 | 7 | 7 | 4 | 4 |
| **All** | **32** | **11** | **13** | **8** | **6** |

All 64 games ended with a native winner. Protected v8 sent 87 offers and 59 were accepted. Learned v8 sent 258 offers and 135 were accepted, including 77 of its 164 fallback offers. Its full offer matched the upstream scorer at every one of its 545 windows. Diversion by the Road Building win guard occurred only in the separate regression positions. Eight gained and six lost wins on fresh boards give little precision about v8's overall strength. [Fresh paired results](result.json) · [Every completed game](games.jsonl.gz)

## Upstream v7 results

On 384 fresh boards with all four focal seats rotated, learned v7 won 559/1,536 games and protected v7 won 449/1,536. The paired gain of +7.16 percentage points had a whole-board 95% interval of +4.43 to +9.90 and a simultaneous 95% interval of +3.84 to +10.55. Repricing offers for the named settlement won 554/1,536. These panels used one proposal decision per turn. [Independent primary verification](../../v7-trade-promotion/analysis/confirmation-verification.json) · [Win counts and intervals](../../v7-trade-promotion/analysis/confirmation.json)

On 256 separate confirmation boards, the original learned policy won 373/1,024 assignments and protected v7 won 309/1,024. The descriptive learned-versus-protected replication gained +6.25 points (paired whole-board 95% interval +3.22 to +9.28). Choosing a new recipient for the same price won 383/1,024, +0.98 points over the original learned policy. The simultaneous 95% interval was −1.76 to +3.81, and the observed gain fell short of the two points required for promotion. [Independent pricing replication](../../v7-trade-promotion/partner-evaluation/confirmation/secondary-results.json) · [Recipient-selection results](../../v7-trade-promotion/RESULT.md)

With all three opponents also using learned prices, the learned focal player won 92/384 and the protected player won 85/384 on 96 new boards. The whole-board 95% interval for the +1.82-point difference was −2.86 to +6.51. Its lower endpoint cleared the −4-point limit for material deterioration. The release selected the original learned price and recipient scorer. [Adopted-table results](../../v7-trade-promotion/adoption/summary.json) · [Final verdict](../../v7-trade-promotion/final-verdict.json)

## Reproduction

Use the [reproduction guide](../REPRODUCE.md) to restore the source measured by the published journal. The runner reads the upstream scorer from Git object `a691c401` and compares its full offer, including the identifier, at each learned v8 window on the same observation and planner memory. The only allowed difference is a veto by the new Road Building proof. Each pricing policy plays the full game through the normal v8 dispatcher. The once-per-turn limit, public offer validation, current legal-action identity, deck order, common dice and native terminal points are all checked. [Fresh-panel design](PROTOCOL.md)

```sh
PYTHONPATH=src:. "$study_python" docs/experiments/v7-improvements/pricing/panel.py
"$study_python" -m pytest -q tests/test_learned_trade_planner.py tests/test_finish_protected_priced_trade.py
```
