# Choosing a city for the build that follows

At four to six points, upgrading different settlements spends the same hand and gains the same point. The live planner's turn score values each site's production using fixed resource weights and the current robber. The research rule instead predicts which exact upgrade will pay for the *next* city earliest, using the current hand, ports and remaining settlements. On the same 32 hypothetical dice sequences it requires at least a quarter-turn improvement before overriding v8. [Stock turn score](../../../../src/colonist_rl/planner/public_turn_planner.py) · [Protocol](PROTOCOL.md)

## Discovery

On 64 original v8 assignments, 24 reached an eligible choice between two or more cities. The rule changed four choices. Across four paired futures on each changed board, the alternative built a second city within three own turns in 8/16 continuations versus 5/16 for stock. It also won 8/16 versus 5/16. These are separate outcomes. All three new wins came from two mixed-lineup boards. In the one changed all-v8 game the alternatives each won 0/4. The paired discovery interval on the win difference includes zero. [Board summaries](summary.json) · [Decision and outcome journal](boards.jsonl.gz)

On mixed board `999342043` v8 upgraded vertex 8, adding 12 production pips across brick, wood and ore. Vertex 16 added seven across sheep and wheat. The existing hand and other homes made the latter site faster for financing a second city in the model (2.78 versus 3.34 own turns). Its two extra wins illustrate two different outcomes. In one continuation it added a second city the very next turn and won. In the other it won without ever building another city. This distinction matters when attributing a win to the intended strategy. [Turn 47 paired outcomes](boards.jsonl.gz)

## Follow-up across 256 separate boards

The policy saw 107 eligible city choices and changed four. Stock v8 won **75/256**, the alternative **73/256**. Both differences were reversals from stock wins, one against v8 peers and one against mixed rivals. The paired win-rate difference was −0.78 percentage points (95% seat- and field-stratified board bootstrap interval −1.95 to 0.00). With four changed decisions, the interval is descriptive. All four occurred at four own points. Stock won three of them and the alternative one. The remaining 252 original game traces reproduced in full. This gives little reason to optimize every city for the time to another city. An experiment that compares a second city to a reachable settlement or an award would test a broader strategic choice. [Follow-up summary](followup-summary.json) · [All 256 decisions and winners](followup-boards.jsonl.gz)

## Reproduction

The game policy and simulator were loaded from commit `920fdb79`. From the repository root with `PYTHONPATH=src:.`, run `.venv/bin/python docs/experiments/v8-mid-late-priorities/cities/study.py check` for the original sample or replace `check` with `replay` to regenerate the first disagreement in each lineup and all its paired futures. Use `followup.py check` for the separate assignments. Both scripts also accept `run` to regenerate their journals. Every original control game or verified stock prefix is checked against the frozen archive. [Simulator comparison](study.py) · [Separate assignment runner](followup.py)
