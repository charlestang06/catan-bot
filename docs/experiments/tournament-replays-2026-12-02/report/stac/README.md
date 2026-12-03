# STAC human Catan league archive

Two batch downloads yield 60 distinct games from the STAC human research corpus. The situated archive has 45 raw server/UI logs with aligned dialogue annotations. Every one matches a distinct board in the 60-game SQL release on its full terrain, port and dice-number vectors. Count each match once when splitting data. The organized research league included players of varying ability. Its name and winner records establish league participation, with no verified professional ranking. [Corpus and license](https://www.irit.fr/STAC/corpus.html) · [STAC research description](https://aclanthology.org/L16-1432/) · [Human gameplay database publisher](https://github.com/sorinMD/StacSettlers/tree/8185c5e8fb3d8feee5557e83d398423d92d9cc38/database)

| Source | Two seats | Three seats | Four seats | Distinct games |
| --- | ---: | ---: | ---: | ---: |
| Raw logs and gold dialogue labels | 4 | 22 | 19 | 45 |
| SQL action/state trajectories | 10 | 25 | 25 | 60 |
| Raw, named league, excluding practice and pilot | 3 | 17 | 13 | 33 |

**Openings.** All 19 four-seat raw games contain eight ordered settlements and eight interleaved, same-owner roads in snake order. The ordered actor, piece and coordinate agree exactly with differences between successive SQL board states. Of those games, 13 are named league matches with final score at least 10, providing **104 league settlement choices**. Three others are practice and three are pilots. SQL contains 25 full four-seat drafts (200 settlement choices); 22 of those games recorded a final score of at least 10. Across seat counts, 44 of 45 raw drafts matched SQL in full. A three-seat record (`s2-league4-game3`) contained a 13th unique pre-roll piece while SQL identified 12 setup pieces. `pilot04` emitted a second layout message; one layout matches the database. The audit verifies archive consistency and snake order. Exact legal action menus still need geometry and ruleset validation against the target simulator.

**Trading.** The situated ZIP has `SOCMakeOffer` in 42 logs, `SOCAcceptOffer` in 42, and `SOCRejectOffer` in 23. Raw offers include the actor, resource baskets and recipient mask. Repeated sends and broadcasts can copy an identical message. A silence or cleared offer can have multiple causes. In 299 gold unit documents, the explicitly human dialogue turns carry 1,784 `Offer`, 736 `Counteroffer`, 735 `Accept`, and 1,725 `Refusal` annotations. These units describe utterances; several can belong to one negotiation. Join each offer to its addressees, explicit responses and final exchange, with timeouts kept separate. Count recipient responses only where the source resolved the recipient and offer. Preserve speech and machine events as separate labels. [Annotation methodology](https://aclanthology.org/L16-1432/)

**Midgame.** The SQL contains 14,496 action rows and 14,430 observed-state rows. Both before and after state IDs resolve for 14,370 actions. The `obsgamestates_*` tables record pieces, current player, robber, resources and development information, and `gameactions_*` identifies action types and state links. A state difference is necessary to identify many action targets. SQL lacks the aligned chat. All 45 raw logs contain rolls, builds, robber and development-card messages; 44 record end-game stats. An all-seats log may contain exact card identities alongside masked versions. Reconstruct the acting player’s information at the time of each decision, audit the visibility of each field and withhold future aggregates (`futuretrades`, `futurepbp`) and opponents’ private cards. Label dice and concealed random card draws as chance. There are 329 `SOCSitDown` messages and all record `robotFlag=false`. The authors separately describe their 60-game corpus as human-only. [Human and simulated cohort definitions](https://pmc.ncbi.nlm.nih.gov/articles/PMC6394987/)

## Reproduce

Run in this directory with Python 3.9 or later. The audit checks SHA-256, parses PostgreSQL COPY rows as text, and reads XML/records directly from the ZIP. Both file sizes and digests are in `result.json`. The STAC ZIP declares CC BY-NC-SA 4.0 in its embedded README and license. The SQL is published as part of the GPL-3.0 StacSettlers repository. The SQL dump has no independent data-license statement in the examined file. Keep these sources and their attributions together when using them. [STAC terms](https://www.irit.fr/STAC/corpus.html) · [SQL repository license](https://github.com/sorinMD/StacSettlers/blob/8185c5e8fb3d8feee5557e83d398423d92d9cc38/LICENSE.txt)

```sh
curl -fL --retry 2 -o stac-situated-2018-05-04.zip https://www.irit.fr/STAC/stac-situated-2018-05-04.zip
curl -fL --retry 2 -o human.sql https://raw.githubusercontent.com/sorinMD/StacSettlers/8185c5e8fb3d8feee5557e83d398423d92d9cc38/database/human.sql
python3 audit_stac.py stac-situated-2018-05-04.zip human.sql > reproduced.json
diff -u result.json reproduced.json
```
