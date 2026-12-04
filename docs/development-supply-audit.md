# Public development supply and V9

`Observation.development_cards_remaining` is an optional public count. Zero is
exhausted; `None` means unknown, including older adapters and saved observations.
The simulator exposes only the length of its shuffled deck. The current JSettlers
worker receives `SOCGame.getNumDevCards()` after the existing receipt slot. It
continues accepting older packets. Explicitly pinned experiment workers retain
their original wire format and therefore their original behavior.

V9 uses the count for hypothetical purchases and both parties' trade valuations.
Its terminal evaluator suppresses only development-recipe stock/income features
when purchases are unavailable, including after buying the last card. Held-card,
resource, city and settlement features remain meaningful. The shared-world search
caps future draws without deleting rivals' sampled held cards. Older opening and
rival-purchase forecasts also honor a known count even when event history is
truncated. Unknown views retain conservative purchase eligibility in the shared
trade and learned economies; a legal buy is positive evidence of remaining stock.
Legacy opening/rival forecasts retain their prior inference when the count is unknown.

Regression coverage includes zero/one/multiple/unknown remaining cards, stale
menus, incomplete histories, both sides of domestic pricing, last-card afterstates,
held-card play before rolling, missing build sites, exhausted city pieces, bank
shortages and retained sheep/wheat/ore uses. The bank-shortage cases supply a known
bank explicitly. Live simulator observations keep `bank=None`: exposing exact
bank contents could reveal the composition of hidden discards. Purchase legality
still comes from the engine's legal menu. These tests establish constraints and
feature behavior, not improved win rate. The current-policy full-game golden on
board 497620433 changed from 249 to 337 steps (winner 2 to winner 3); a temporary
copy with the original supply-related source files reproduced the original
249-step result. The test now pins the updated trajectory, while published
experiment receipts and pinned worker sources remain untouched.

## Full neural policy limitation

The full end-to-end policy is distinct from V9's learned terminal ranker. Its
`e2e_model._context` does not encode remaining deck stock; `e2e_afterstates` and
`e2e_market` still compute development-recipe deficits. Legal menus prevent an
illegal direct purchase. The full neural offer menu enumerates resource exchanges
without requiring a purchase goal, so the V9 purchase-goal guard does not establish
correct neural saving or offer ranking on exhausted-deck positions.

No neural checkpoint, tensor width, model version or training run was changed.
A complete neural update needs an explicit versioned stock/known input, masking
of unavailable purchase recipes for both parties and afterstates, replay-data
propagation with unknown defaults for old archives, and training/evaluation on
exhaustion examples. A compatible tensor shape alone would not demonstrate that
an existing checkpoint learned the new semantics.
