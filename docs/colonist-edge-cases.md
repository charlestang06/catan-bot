# Colonist live decision replays

On December 8, 2026, two guest sessions exercised base four-player decisions
against built-in bots. The first used Play vs. Bots on Easy. The second used a
private room with one Hard and two Medium bots, visible bank counts, and
Friendly Robber and Balanced Dice disabled. The game was operated through its
visible controls. A follow-up used three Easy bots, a visible bank, 12 points
to win, a discard threshold of 20, and Balanced Dice. The evidence contains
ordered checkpoints from individual decision cases. The November walkthrough
remains the complete game through victory.
[Case manifest](assets/colonist-edge-cases-2026-12-08/replays.json) ·
[November walkthrough](browser-walkthrough-status.md)

## Trading

| Case | Observed sequence and local adapter behavior |
| --- | --- |
| Submit a counteroffer | The pencil opens a composer prefilled from a funded original. The guest changed the amount of brick, then used **Player Trade** to offer one lumber for two brick. The later post logged the original proposer by name. Record the counter against its parent ID and leave the hand unchanged while it is open. [Prefilled composer](assets/colonist-edge-cases-2026-12-08/counter-02-prefilled-composer.jpg) · [Submission receipt](assets/colonist-edge-cases-2026-12-08/counter-08-reconnected.jpg) |
| Expired or unaffordable original | A draft could outlive the parent row. Submitting it then displayed **Original trade closed**. An unaffordable incoming offer showed a disabled accept check and an available pencil. Keep response legality independent from counter editing and verify that the parent is still current at submission. [Expired parent](assets/colonist-edge-cases-2026-12-08/counter-04-submitted.jpg) · [Unaffordable original](assets/colonist-edge-cases-2026-12-08/counter-09-unfunded-original.jpg) |
| Withdraw a specific offer | Two prices were open at once. The X on the newer lumber-for-wool offer removed just that row. The older ore-for-wool row kept Allain's willingness marker and was then settled. Scope each withdrawal and confirmation to its offer ID. [Two rows](assets/colonist-edge-cases-2026-12-08/proposal-03-second-price.jpg) · [After withdrawal](assets/colonist-edge-cases-2026-12-08/proposal-04-only-second-withdrawn.jpg) · [Payment](assets/colonist-edge-cases-2026-12-08/proposal-05-first-row-paid.jpg) |
| Choose one willing partner | Darcey and Allain both accepted a wool-for-grain offer. Selecting Darcey's check paid Darcey once. Bind the selected check to both the `offer_id` and the `partner` in `FINALIZE_TRADE`. [Both willing](assets/colonist-edge-cases-2026-12-08/proposal-06-two-willing-partners.jpg) · [Darcey paid](assets/colonist-edge-cases-2026-12-08/proposal-07-darcey-selected.jpg) |
| No counterparty can pay | The game displayed **No one has wanted resource** for a wool-for-ore submission. The draft remained visible and no new offer row appeared. Treat this as a failed post. A chosen price should become an open offer only after its row or posting receipt appears. [Failure toast](assets/colonist-edge-cases-2026-12-08/proposal-08-no-one-has-wanted-resource.jpg) |
| Bank and harbors | The same **Bank Trade** control handles maritime trades. Two grain enabled the 2:1 exchange for brick. The generic port required three ore for wool. Two grain plus one wool left that control disabled despite having three cards. The successful receipt identified the exact baskets and the draft cleared. [2:1 receipt](assets/colonist-edge-cases-2026-12-08/port-05-confirmed-bank-receipt.jpg) · [3:1 receipt](assets/colonist-edge-cases-2026-12-08/port-08-three-for-one-settled.jpg) · [Mixed payment](assets/colonist-edge-cases-2026-12-08/port-09-mixed-three-stays-disabled.jpg) |

Posting a counter was verified. No accepted counter reached payment in these
sessions. The Python seat worker can evaluate binary replies and select a
partner who accepted the original terms. A local referee with counters needs
to expose the new price and parent offer as distinct records during
negotiation. The JSettlers smoke checks exercise revised-price acceptance,
withdrawal, and stale approvals under that referee's rules.
[Seat protocol](colonist-seat.md) ·
[Local trade smoke test](../integrations/jsettlers/web/test/smoke.py)

## Forced actions and development cards

| Case | Observed sequence and local adapter behavior |
| --- | --- |
| Discard while another seat owns the turn | Darcey rolled seven. The guest held eight cards and had to discard four. Clicking cards added them to a draft, clicking a selected card removed it, and a fifth selection was refused. Confirmation sent one basket of two lumber and two ore. Map repeated `DISCARD_RESOURCE` decisions to the draft and confirm the full basket once. Keep the turn owner and the discarding actor distinct. [Required count](assets/colonist-edge-cases-2026-12-08/discard-01-eight-hand-four-required.jpg) · [Edited draft](assets/colonist-edge-cases-2026-12-08/discard-05-revised-to-three.jpg) · [Receipt](assets/colonist-edge-cases-2026-12-08/discard-06-confirmed.jpg) |
| Robber retarget and no victim | The mature Knight opened placement before the roll. Clicking another tile changed the preview. Confirming the desert logged **No player to steal from**, left the hand unchanged, and returned to **Roll Dice**. Resolve this as `MOVE_ROBBER` with `partner=None`. Retain the earlier automatic one-victim and explicit several-victim paths. [Retargeted preview](assets/colonist-edge-cases-2026-12-08/robber-02-retargeted-desert.jpg) · [No-victim receipt](assets/colonist-edge-cases-2026-12-08/robber-03-no-victim-returned-to-roll.jpg) · [Earlier victim-selection paths](colonist-controls.md#knight-and-robber-sequence) |
| Year of Plenty | The card could open its picker before or after the roll. One choice left the check disabled. Two clicks on brick selected two of the same resource. The X canceled the draft and kept the card. Confirming consumed the card and transferred the selected pair. Preserve multiplicity in `resource` and `second_resource` and restore the previous phase when the picker closes. [Two brick](assets/colonist-edge-cases-2026-12-08/plenty-03-two-of-same.jpg) · [Cancellation](assets/colonist-edge-cases-2026-12-08/plenty-04-cancelled.jpg) · [Commitment](assets/colonist-edge-cases-2026-12-08/plenty-05-committed-two-brick.jpg) · [Post-roll picker](assets/colonist-edge-cases-2026-12-08/plenty-06-post-roll-picker.jpg) |
| Year of Plenty with a low or empty pile | With one wool in the bank, selecting it disabled the wool button. Clicking wool again left confirmation disabled. Adding one grain enabled confirmation, and the guest canceled to keep the card. On a later turn, four ore-port trades took the last four brick. Brick was disabled on opening the picker and clicks added no brick. The check enabled after selecting lumber and ore. Confirming granted both, consumed the development card, and returned to **Your Turn**. [Second wool refused](assets/colonist-edge-cases-2026-12-08/plenty-follow-up-04-second-wool-refused.jpg) · [Mixed choice](assets/colonist-edge-cases-2026-12-08/plenty-follow-up-05-mixed-pair-enabled.jpg) · [Empty brick receipt](assets/colonist-edge-cases-2026-12-08/plenty-follow-up-06-empty-brick-receipt.jpg) |
| Monopoly with zero cards transferred | All 19 ore were visibly in the bank. Ore was selectable, the Monopoly card was consumed, the hand stayed at one wool, and the game returned to **Roll Dice**. Retain the selected resource from the picker. The visible use log alone omits that resource in this case. [Selected ore](assets/colonist-edge-cases-2026-12-08/monopoly-02-ore-selected.jpg) · [Unchanged hand after play](assets/colonist-edge-cases-2026-12-08/monopoly-04-committed-hand-unchanged.jpg) |
| Newly bought Knight | Attempting to play it during the purchase turn showed the timing rejection. After a turn cycle, it was playable before the roll. The local menu needs card eligibility for the current turn as well as held counts. [Timing rejection](assets/colonist-edge-cases-2026-12-08/knight-01-buy-turn-blocked.jpg) |
| Road Building | The card's check opens **Place 2 Roads**. Each legal edge commits in one click. The first road changed the highlighted legal edges and opened **Place 1 Road**. Both placements consumed one road piece each and left the resource hand unchanged. After the second edge, the game returned to **Your Turn** or **Roll Dice**, according to when the card was played. Canceling the initial confirmation preserved the card. [Confirmation](assets/colonist-edge-cases-2026-12-08/road-01-confirmation-draft.jpg) · [First edge](assets/colonist-edge-cases-2026-12-08/road-04-first-edge-committed.jpg) · [Second edge](assets/colonist-edge-cases-2026-12-08/road-05-second-edge-complete.jpg) · [Pre-roll return](assets/colonist-edge-cases-2026-12-08/road-07-pre-roll-second-edge-returns-to-roll.jpg) |
| Longest Road transfer | Kelvin extended his road from five edges to six, overtook Tila, and took the award. Tila dropped from seven visible points to five, and Kelvin went from seven to nine. [Award and score](assets/colonist-edge-cases-2026-12-08/road-follow-up-award-passes.jpg) |

For Road Building, record one `PLAY_ROAD_BUILDING` followed by a
`BUILD_ROAD` for each edge the referee offers. Refresh the legal edges after
each commitment, and use the new prompt to decide whether more placement is
required. The local one-piece case returns to the turn after a single road.
The live **Place 1 Road** frame can now be reviewed by V8 and V9 using its
digested observation annotation. [Replay command](colonist-local-scenarios.md#run-a-seat-policy-on-recorded-decisions)

For Year of Plenty, subtract the draft selections from each visible pile when
deciding which buttons are available. With at least two cards in the bank, the
observed picker requires a pair. The local referee can offer a single-card
action even when a valid pair exists. The adapters screen those draws before
asking the agent to choose and check the bank debit on commitment when both
bank readings are available. Both the note about disabled brick and the final
receipt come from the same test. The saved zero-brick frame shows the receipt
after confirmation.

## Local implementation boundary

The referee should expose `Observation` and the legal menu for the actual
decision actor. For the browser layer, bind each click to the current board,
offer, selected basket, or victim and keep UI revisions separate from committed
game versions. A reconnect can reset the viewport and close an open composer
while the authoritative hand and turn stay the same. In the grain-port case
the first click crossing a reconnect produced no receipt. Reopening the
composer and confirming against the refreshed hand produced one payment.
[Existing observation format](perception.md#versioned-observation-json) ·
[Local browser scenarios](colonist-local-scenarios.md)

The one-road-left case, accepted counter settlement, and Year of Plenty with
zero or one card across all five bank piles still need live evidence. The
saved cases expose the choices and outcomes visible at individual checkpoints.
