# Army and the exact brick port after the recorded draft

From the human harbor opening, all three policies played identical games on each of the **32 new chance sequences**. The focal seat won **9/32**, claimed Army in **6/32**, still held it at the finish in **5/32**, built at least one city in **22/32**, reached the brick port in **25/32**, and used its 2:1 trade in **15/32**. [Outcomes](summary.json)

Seventeen starts reached a qualifying settlement-versus-card purchase. A direct choice between the blind card and the exact brick port was available on nine. Both experiments settled in all 17. Only two reached the additional Knight forecast, both at vertex 5. On tape 106, turn 54, the released card-first advantage was +0.029 points, already below the buy threshold of +0.03125. Including the Army race reduced it to −0.004. On tape 103 the margin fell from −0.041 to −0.114. These futures preserve the human opening and show how the agents behave afterward. The human seat actually played two Knights and finished on six while seat 2 won with Army and four cities. [Simulated games and quotes](games.jsonl.gz) · [Actual tournament sequence](../tournament/README.md)

This uses all eight original settlements and all eight original roads from Season 35 Division 1 game `-NplKRxD_JeajiKo7I-h`, then starts each policy with fresh memory. Tapes 80–111 are disjoint from the 80 used in the earlier studies. The archive records the human rolls and starting resource grants. The simulations reconstruct those grants and use fresh decks, rolls and steals shared across the three arms, with three v8 opponents. Private development-card draws in the original game were hidden. The verifier checks action traces including offers, all final scores, native Army ownership and the legality of the observed transitions. It reproduces all three games on the first new tape and the complete published stock control on an earlier tape. [Registered schedule and source hashes](freeze.json) · [Runner](study.py)

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
.venv/bin/python docs/experiments/largest-army-race/championship/study.py verify
```
