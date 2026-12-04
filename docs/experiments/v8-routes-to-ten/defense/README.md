# Can a rival cash its hand after this steal or trade?

The preceding study lost a stock win by refusing wood and wheat for one sheep. Forecasted finish probabilities were identical under accept and reject on 24 of 26 vetoes. Another loss came from robbing a player who showed six points while the next player showed seven and held three development cards. We tested whether adding the opportunity to use ports and cards, and requiring an improvement in the modeled race to ten, changes the outcomes. [Previous matched games](../../v8-strategic-continuations/endgame/README.md) · [Frozen rules](PROTOCOL.md)

## Fresh matched games

Stock won **21/64**. The port model and the port-and-card model each won **20/64**. Both lost the same one stock win, gained zero, and missed the gate for the reserved 96-board confirmation. Each paired win-rate difference was −1.56 percentage points with a stratified board-bootstrap 95% interval of −4.69 to 0.00. One reversed outcome provides little information about the long-run effect. [Independent screen](screen-summary.json) · [All 64 boards](screen-games.jsonl.gz)

| Full-game outcome | Stock | Ports | Ports and old cards |
| --- | ---: | ---: | ---: |
| Peer wins, 32 boards | 7 | 6 | 6 |
| Mixed-field wins, 32 boards | 14 | 14 | 14 |
| Games with a different trace | — | 6 | 7 |
| Additional focal turns obtained / surrendered | — | 1 / 1 | 1 / 1 |
| Obtained extra turns that became new focal wins | — | 0 | 0 |

The port-and-card model changed four robber decisions, one incoming reply and two outgoing offers. Its port-only counterpart changed the same number of robber and incoming choices but only one outgoing offer. At one of seven changed roots a modeled winner required an old card under a stock or selected choice. Five involved a modeled winner cashing surplus at a port or bank. At peer board `811270052`, withholding an outgoing wheat-for-brick offer prevented nine-visible-point seat 0 winning on turn 54. Focal seat 2 got its next turn on 56, and seat 0 won on 58. On mixed board `811270031`, a different steal led to an accepted domestic trade and an immediate settlement, accelerating an existing focal win from turn 77 to turn 69. Neither effect changes win credit. [Screen journal](screen-games.jsonl.gz)

The lost win was peer board `811270034`. Focal seat 1 held nine points and stock stole from next seat 2, who showed seven. Both alternatives targeted seat 0, who showed nine. This cut modeled seat 0 finishes from 7/24 to 3/24, raised focal finishes from 4/24 to 7/24, and assigned zero projected wins to the displaced victim for either move. Seat 2 won on the very next turn. It rolled eight, played Year of Plenty, made a maritime exchange, built a road, exchanged again and built the winning second road. The classifier could price one-road awards. This win required two. On the original steal the focal player won on turn 91. [Complete four-seat forecasts](screen-games.jsonl.gz) · [Native action histories](verification.json)

At the first naturally changed example of each type, we replayed four additional sets of future dice and steals. Both models chose the same action at all three roots. Across these 12 paired futures stock won seven and the changed action won five. On the robber root `811270024`, stock won on two tapes where the alternate hex allowed seat 1 to win immediately. At the incoming root, the focal player won on all four tapes with either reply. At the outgoing root, declining to send the offer delayed the rival by one rotation on one tape and changed no focal wins. These futures share three source states and decks. [Selection protocol](SUFFIXES.md) · [Twelve alternate futures](fresh-suffixes.json)

## What the challengers can see

The planner sees the same legal robber choices and trade offers as stock. For each decision it draws 24 sets of opponent hands compatible with public hand sizes, focal resource bounds and total supply. It conditions the proposer's holdings on the actual offered cards. It samples held development cards without replacement after subtracting its own cards, all publicly played Knights and other spent cards still in the observation's last 64 events. Holdings are not conditioned on the strategic choices or missed scoring opportunities in earlier turns. The real board's shuffled deck and future dice are unavailable to both forecasts. The game simulator uses independent randomness for actual play. [Public model](model.py)

Both arms share the same sampled worlds, dice, cards, theft draws and outgoing-acceptance coins. They can move the robber to any legal tile, select an allowed victim, accept or refuse an incoming deal, or hold or redirect a sendable outgoing offer at its existing price. Changing the original victim leaves that person's cards intact. Each outcome is evaluated in clockwise order through the focal seat's next turn. A seat can pay with its hand or exchanges through its actual ports and bank. The portfolio contains one legal scoring building, a one-road award, a scoring settlement cut, two cities, and a city plus a settlement or a one-road award when the root geometry supports them.

The **ports** arm models funded scoring purchases and possible held hidden points. The **ports and cards** arm can also count an old Year of Plenty toward two missing resource cards, gain Largest Army with a Knight, use a Road Building card for the single road needed to claim Longest Road, or play Monopoly for one resource type. The Monopoly declaration follows publicly visible rival production. Conditional on that declaration, the rival hands in each sampled world determine the payout. The model respects the current turn's public card-play flag and excludes an estimate of cards just bought on the active turn. The faces of recent and older cards are sampled consistently with their owner's public total. If the recent event log omits the latest turn boundary, the model treats all current-owner cards as newly bought on this turn. Cards held by a seat returning on a later turn are eligible.

These finish forecasts have important limits. Players who cannot finish keep their hands into the next projected turn. The model omits speculative nonwinning purchases, development draws, two-free-road geometric searches and Knight steals while projecting a later card play. It models finite-bank production and largest-pile discards on a future seven. The robber stays on its root tile during subsequent simulated turns. All affordable outgoing offers use the same assumed 42% acceptance probability. The actual four-player games retain the full game rules, normal negotiation policies and native victory conditions.

The first intervention requires at least two additional net world units for a trade or three for a robber. Improving the focal share by one world and reducing the rival share by one counts as two units. A simultaneous increase in any-rival risk or a decline in focal finishes disqualifies the override. A pure change in which rival would win earns zero. The two models each can change at most one decision per game.

## Replaying the earlier cases

- On mixed board `811210019`, seven-point seat 1 could exchange a sheep for wood and wheat. Both revised forecasts kept stock's acceptance and seat 1 won on turn 71. The earlier point-gain preference rejected the deal and the proposer won on turn 68.
- On peer board `811210054`, seat 2 offered two sheep for one brick. Both revised models saw a seat 2 win in 4/24 worlds after accepting and in 0/24 after rejecting. Stock accepted and lost immediately on turn 88. Refusal delayed seat 2's win to turn 92. Seat 3 got another turn.
- On peer board `811210084`, both revised models still misjudged the threat. Nine-point focal seat 2 would block hex 3 under stock and steal from seat 3. Both challengers blocked hex 15 and stole from seat 0. Modeled focal wins increased from 7/24 to 10/24, and the model assigned zero wins to the next seat under both moves. Stock ultimately won on turn 72. The changed steal let seat 3 win on turn 69. The native trace shows two free roads, a four-wood-for-ore exchange, then purchase of a winning development card. Under stock, seat 3 also played the free roads and exchanged its four wood, but ended that turn without buying. [Native decision sequence](verification.json) [Exact choices, predicted seat shares and native outcomes](known-cases.json)

These are interventions forced at the three previously published decision positions. The new screen measures deployment from the first qualifying disagreement across a fresh complete game. The screen and the three reconstructed positions have separate denominators.

## Testing the missing development purchase

We froze a separate follow-up that permits each projected player to buy a card when a hidden point could end the game. Players can finance it with direct payment, port exchanges or an already-held card. The hypothetical buyer selects a payment and spends the resources before seeing its draw. All seats share one sampled undealt deck per world. A failed purchase consumes its resources and deck position. A player's modeled non-point purchase does not become a new play opportunity later that rotation. [Follow-up protocol](DRAW.md) · [Evaluator](draw_model.py)

At the historically exposed robber decision, turning off the draw extension reproduced the primary port-and-card forecast across every legal choice. Allowing the draw gave the eventual winner seat 3 a 2/24 modeled chance with either victim. The model still expected the alternative to help the focal player more. It still chose to rob seat 0, allowing seat 3 to win immediately. [Matched projections and outcome](draw-anchor.json)

| Robber choice on board 811210084 | Old winner counts for seats 0, 1, 2, 3 | Including a funded draw |
| --- | --- | --- |
| Stock v8, hex 3 and seat 3 | 0, 0, 7, 0 | 0, 0, 8, 2 |
| Earlier study, hex 16 and seat 0 | 0, 0, 10, 0 | 0, 0, 12, 2 |
| Both revised models, hex 15 and seat 0 | 0, 0, 10, 0 | 0, 0, 12, 2 |

On 32 additional balanced boards, stock and the draw model won the same six games (three in each lineup). Four robber decisions changed. All 38 incoming and 67 outgoing evaluated menus retained stock's choice. No changed board switched the focal winner or gave the focal seat an additional first return turn. Of the four changed decisions, two included a predicted win on a development draw. On peer board `811272018`, the alternative robbed seat 2 in place of seat 0. The model reduced seat 2's projected winning draws from 7/24 to 1/24. In actual play seat 2 won on turn 88 instead of turn 80. Focal seat 1 had a next turn under both paths. Zero observed winner flips on 32 independent boards gives a one-sided 95% upper bound of 8.94% on the chance of a win reversal under the same sampling assumptions. [Independent results](draw-summary.json) · [Seats, menus and exact outcomes](draw-games.jsonl.gz)

The extra mechanism recognized a credible finish for the correct rival. The model still failed to distinguish how stealing from that rival changed the availability of the final purchase. Its uniform bounded-hand samples and one-rotation action simplifications remain plausible sources of error. The same 24 prospective worlds are reused across each comparison. Each world-count difference of one equals 4.17 percentage points.

## Reproduction

From the repository root, use the project's Python environment, stock gameplay sources from the revision in the freeze, and the following commands. The native checks recompute game and offer hashes, development deck identity, overlapping dice and the first differing decision. The independent file contains every original board outcome. The synthetic witnesses cover a 2:1 port, finite stock, an old card, a newly bought card and the current turn's one-card limit. [Mechanism and branch checks](verification.json) · [Main implementation](study.py)

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
lane=docs/experiments/v8-routes-to-ten/defense
.venv/bin/python "$lane/study.py" replay
.venv/bin/python "$lane/suffixes.py" replay
.venv/bin/python "$lane/verification.py" check
.venv/bin/python "$lane/draw_study.py" replay
```

The two study scripts' `run --workers 2` commands regenerate their board panels from the published schedules. The primary and follow-up `probe` commands reproduce the recorded earlier decisions. [Primary schedules](freeze.json) · [Independent draw-panel schedule](draw-freeze.json)
