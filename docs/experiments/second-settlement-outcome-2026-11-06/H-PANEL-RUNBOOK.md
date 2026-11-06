# Second-settlement full-game H panels

Status: prospective. No `H_PILOT` or `H_CONFIRMATION` board has been opened. This runbook refines the frozen [study protocol](PROTOCOL.md) and does not change its thresholds.

## Source and role binding

The H runner requires a clean committed source tree, the audited seed-clearance files, the exact frozen model and FIT receipt, and a byte-verified positive preceding gate. The manifest binds the source commit/tree and file hashes, model SHA, FIT SHA, label-validation readout SHA, preceding-gate SHA, backend seed offset `+1`, exact arm order and every logical board/seat. `H_CONFIRMATION` independently rechecks both its pilot readout and the original positive label-validation receipt against the same model/FIT pair. Each role writes append-only per-game and public-root journals and a complete `RESULT.json`, or a `FAILED.json` with retained partial journals.

| Role | Boards | Schedule | Deadline |
| --- | --- | --- | --- |
| `H_PILOT` | `157650064–079` | 16 boards × 4 focal seats × raw, learned, H = 192 games | One worker, 3,600 seconds |
| `H_CONFIRMATION` | `157650080–175` | 96 boards × 4 focal seats × raw, learned, H = 1,152 games | One worker, 3,600 seconds |

All arms reset the same board seed and use persistent `HeuristicPolicy(board_seed + absolute_seat)` opponents. The focal raw arm is `PublicTurnPlannerPolicy()` with its frozen default margin; the learned arm changes only its second opening settlement via the frozen public model; the H arm is persistent `HeuristicPolicy(board_seed + focal_seat)`. No domestic trade offers are proposed. Every action must be an object from the current original legal menu. Raw and learned must reach the identical public second-settlement observation and raw index. `StepResult.observation` supplies the next public view after every nonterminal step.

## Blind pilot review

After all 192 pilot games resolve, run `python -m tools.score_second_settlement_h_panel blind-packet` with the exact pilot packet/manifest SHA. This command reads only `run/public-roots/*.json` and writes `H-PILOT-BLIND.json`. It does not open `run/games`, `run/RESULT.json`, or terminal outcomes. Every changed learned second root appears once as an anonymized public board with options `A` and `B` in deterministic shuffled order. The packet omits board seed, arm identity, game outcome, raw index, and the candidate list whose first entry would reveal the raw arm. Each option refers to a legal action in the included public observation.

Review every case using only that packet or a renderer consuming that packet. Write `H-PILOT-AUDIT.json` with the exact packet SHA and one review per case token:

```json
{
  "format": "second-settlement-h-blind-review/1",
  "blind_packet_sha256": "<exact SHA-256>",
  "reviewer": "<reviewer identifier>",
  "blind_to_outcomes": true,
  "reviews": [
    {
      "case_token": "<token from blind packet>",
      "obvious_error_options": [],
      "notes": "<brief public-board reasoning>"
    }
  ]
}
```

`obvious_error_options` may list `A`, `B`, both, or neither. The verifier requires every token exactly once and nonempty notes, recomputes the A/B mapping only after review, and blocks confirmation if the learned option was flagged. The audit receipt and the blind packet are byte pinned in the pilot readout.

## Frozen score rules

The pilot requires all 192 resolved games, at least four additional learned wins over **each** raw and focal H among their 64 games, learned mean final VP at least raw minus 0.1, and a passing blind review of every changed root. `H-PILOT-READOUT.json` must say `OPEN_H_CONFIRMATION` before a confirmation manifest can be frozen.

The confirmation requires all 1,152 resolved games, learned win-rate advantages of at least eight percentage points over **each** raw and H, and positive simultaneous whole-board 95% bootstrap lower bounds for both paired contrasts. The fixed bootstrap draws 20,000 whole-board resamples with seed `20261106`; each draw uses the same boards for both contrasts. It subtracts the 95th percentile of the maximum downward resampling error from each observed contrast. Learned second-placement latency uses the nearest-rank p95 across 384 selections (≤0.25 seconds) and maximum (≤2 seconds). A pass nominates the model and opens the separately gated native screen; it does not change the default player on its own.
