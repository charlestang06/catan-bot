# Brazil 2024 national final, first-pick counterfactual

Using the [winner's annotated account](https://catanvanguard.substack.com/p/i-did-it-again-the-journey-to-my)
and [reconstructed public board](../brazil-2024-final.json), the engine
gave Felipe's seat a choice between his published 9/4/10 (vertex 24)
and the live recipe planner's vertex 44. We forced just that first
settlement. The planner selected its road, return settlement and all later
moves. Opponents followed the project's hybrid lineup after Caio's
forced first settlement and road.

| Possible Caio opening | Published wins | Recipe wins | Published point build by roll 32 | Recipe point build by roll 32 |
| --- | ---: | ---: | ---: | ---: |
| Vertex 25, road 31 | 9/24 | 7/24 | 18/24 | 9/24 |
| Vertex 42, road 62 | 7/24 | 8/24 | 15/24 | 5/24 |

Both opening histories brought forward a new settlement or city within
32 rolls more often with Felipe's choice. The observed win contrast
changed sign across the possible histories. Under the published first
pick, three of six distinct simulated drafts ended with a 6/10/11 return,
one of Felipe's stated targets. Zero ended with an 8/5 return. The six
drafts arise from two possible Caio prefixes crossed with three
clockwise opponent rotations. Each used eight chance tapes after setup.

The trial used the pinned corrected Catanatron backend. All 19 tiles,
72 edges, 54 vertices, nine port resource types and endpoint pairs,
and the desert robber location matched the public reconstruction
after engine map conversion. Both live legal settlement menus
matched the prior board audit exactly. Verification checked all 48
evaluation pairs and 3,750 shared dice rolls. This is a conditional
simulator study on one retrospectively selected winner's map. Human
trading, later player choices and competitive population strength are
outside its estimand.

[Protocol](protocol.json) · [Exact map installation and runner](replay.py) ·
[Results](evaluation/summary.json) · [Output verifier](verify.py)

The full excluded smoke and evaluation were run again after finalizing
the Brazilian board-fixture and audit annotations. All 100 game records
across 50 paired case files, including every trajectory digest and recorded
roll, matched the original run byte-for-byte. The final-source runs occupy
the study paths above. The initial runs and their manifests are retained
in `original-runs/`. [Reproduction receipt](reproduction.json) ·
[Independent comparison](verify_reproduction.py)
