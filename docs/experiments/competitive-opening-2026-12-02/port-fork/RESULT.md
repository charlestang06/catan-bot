# The first road on two competitive Catan boards

We forced Felipe’s and NoisePond’s observed first settlements, then compared the road each human placed with the road the project planner chose at that exact legal menu. The human road made the reachable harbors more likely to be settled and used at all three decision roots. The win results differed by map and, within Brazil, by Caio’s unknown first site. [Felipe’s Brazilian national final](https://catanvanguard.substack.com/p/i-did-it-again-the-journey-to-my) · [NoisePond’s Champs Division 1 replay](https://twosheep.io/replay/-NrqMyIjUkStdkp6r89N)

Each cell gives the **human road / planner road**, on 12 paired full-game continuations for that row. A point build means a new settlement or city after setup. The last column caps the wait at 32 public rolls and assigns 32 to games ending earlier without a point build.

| Fixed start | Wins | Win flips gained / lost | Games settling a target site | Games using a target harbor discount | Point build by roll 32 | Mean capped wait in rolls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Felipe, Caio v25 | 7 / 3 | 5 / 1 | 10 / 3 | 8 / 2 | 10 / 8 | 19.3 / 24.7 |
| Felipe, Caio v42 | 2 / 2 | 2 / 2 | 7 / 4 | 7 / 4 | 10 / 10 | 20.0 / 18.0 |
| NoisePond | 5 / 6 | 1 / 2 | 11 / 2 | 8 / 2 | 8 / 7 | 20.3 / 22.9 |

Felipe’s road 29 opened a 3:1 port on wheat 9 and another on sheep 4, each one additional road away. The planner chose inland road 42 under both possible Caio prefixes. On the first prefix, the wheat-9 contact was settled in 10 versus 3 games and the sheep-4 contact in 4 versus 0. On the second prefix those counts were 7 versus 3 and 1 versus 4. Owning two harbors is possible in one game.

NoisePond’s road 62 pointed toward a generic port on wheat 8 and a sheep port on sheep 10. The planner’s road 54 pointed inland toward two three-hex sites. The planner road reached neither harbor and won on the matched tape. [Matched continuation](evaluation/cases/d1-noisepond-0-19879993.json)

Both arms use the same observed human-road harbors as targets. We count attributable use when a discounted maritime trade required at least one of those harbors, based on the offered resource, ratio and public ownership. When another owned harbor could support the same trade, the move identifies only a possible use. The D1 human-road arm had 11 games with possible use and 8 with attributable use. The per-port verification records trades uniquely attributable to each named harbor as well. [Contact and trade audit](verification.json)

The two maps were fixed from the human records. The Brazilian sensitivity cases share every tape within rotation. Each row uses three rotations of the hard hybrid lineup and four fresh paired dice, theft and development-card streams per rotation. Both arms fixed Caio’s documented candidate settlement and attached road when applicable. All opponents then drafted freely. The focal return used the ordinary recipe, other setup roads used the raw policy, and the guarded full-game policy was identical in both arms. The live legal menu matched the independent figure or replay audit at every first-road fork. Median raw road decision times across evaluation pairs were 0.24, 0.25 and 0.30 milliseconds in table order. All 36 evaluation pairs and their 2,841 common rolls passed verification after three excluded smoke pairs. Two selected human boards do not estimate an effect across fresh boards.

To reproduce from the Catan Agent project root, put `src:.` on `PYTHONPATH`, invoke the project virtual environment’s Python, and run `roads.py smoke`, `roads.py evaluation`, then `verify.py` in a fresh copy of the experiment source tree with its sibling inputs. Each run creates a new output directory. The runner automatically locates the packed hybrid lineup and frozen fixture readers. [Protocol](protocol.json) · [Runner](roads.py) · [Evaluation](evaluation/summary.json) · [Verifier](verify.py)
