# Integrated V10 full-game replay

Commit `5de898abb58b79f29b84b1f1f40aeef535178bbe` reproduced all substantive archived fields in **48 of 48 complete games**. The preselected sample used the first two boards from each published V10 confirmation field. Both policies played all four focal seats on every board. This reopens already evaluated boards as a deterministic software compatibility check.

| Field | Boards | Pinned V9 wins | V10 wins | Fully matched games |
| --- | --- | ---: | ---: | ---: |
| strong | 2121902972, 2060510936 | 0/8 | 0/8 | 16/16 |
| mixed | 2107274187, 2076462493 | 2/8 | 4/8 | 16/16 |
| human-style | 2116047811, 2114720226 | 3/8 | 3/8 | 16/16 |

The comparison covers 29 distinct archived field names, including winner, victory points, step count, action and phase counts, ordered settlement claims, offer/response counts, the focal offer funnel, cards paid and acquired and trading-policy counters. The original archive has no turn-by-turn action or offer-terms tape. The six pre-existing wall-clock measurements vary on replay. The new game duration is the only permitted additional field. The verifier checks that game duration is finite and positive and validates every original packet digest, binding, rotated seat and terminal outcome.

Both hand-forecast policies were independently instantiated from the upstream PR 33 commit and the integrated release. Their market class, stock class, policy, identity, forecast flag and registered observer status matched. The V10 forecast preset still uses V10Policy and ForecastV10TradePolicy. The release uses DiscardValuePolicy and ExchangeLadder.

Integrated runtime source digest `56afc5da3e1d84db2304ee5a59b2b2f69f38a0e2c219839bc1f6139f515d823a`. Original freeze commit `e087139edbf6aa8e5f8be842e551afc3a741a778`. Upstream forecast commit `b3542bc7bf52f1c2a0a8503fe7da97408c8ffd67`.

The archive contains the original and integrated content-addressed packets for the twelve matched four-seat blocks, the pre-run contract, game hashes and the verifier. To rerun the comparison, extract it into an empty directory and run the following using the checkout’s pinned Python environment.

```sh
python reproduce.py /absolute/path/to/colonist-rl
```
