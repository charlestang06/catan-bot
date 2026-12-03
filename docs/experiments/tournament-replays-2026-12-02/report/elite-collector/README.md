# Collect public TwoSheep tournament replays

`collect.py` and `readers.js` reproduce the fact format used in the Champs Season 35 Division 1 collection. They read rendered board graphics, event rows and the victory table in the public replay viewer. Each successful match creates one JSON file in `OUT/games/<id>.json`. The batch visits one game at a time, waits two seconds between games by default, and retries missing or invalid games up to two times. An ineligible game fails validation and the batch continues to the next ID. A nonzero exit code signals that at least one requested match still lacks a valid file.

Use Python 3.10+ with the Python Playwright package and Chromium. In a virtual environment, install `playwright` and run `python -m playwright install chromium`, or pass an existing browser binary with `--chromium-executable`. Keep the two Python scripts and `readers.js` in the same directory.

For a new league, give the indexer the tournament URL published by its organizer. It follows the site’s page order, checks the selected event and victory label on each card, and records the four numeric score headings. Repeated player handles and tied scores retain their separate entries. Each “next page” click waits until the prior page’s first replay link has disappeared. Duplicate replay IDs prevent publication of a partial or mixed manifest.

```sh
python index.py 'https://twosheep.io/games?to=Champs-Season35-Div1' --out manifest.json
python index.py --verify manifest.json
python collect.py manifest.json --out replay-facts --limit 1
python collect.py manifest.json --out replay-facts
python collect.py manifest.json --out replay-facts --verify-only
```

The manifest accepts `{"games":[{"id":"-NrqMyIjUkStdkp6r89N","scores":[10,8,5,5]}]}` or a list of public replay IDs or URLs. An ordinary JSON file is required. Duplicate IDs are folded together and conflicting scores stop the run. Scores are optional. `--limit` selects the first distinct IDs in manifest order. Re-running checks each existing output against the requested ID and leaderboard scores, then fills gaps using atomic file replacement. Verification of an existing collection uses the Python standard library.

## What one file contains

| Field | Interpretation |
|---|---|
| `id`, `board` | Public replay ID, land hex centers with terrain and dice numbers, and port types with both endpoint coordinates |
| `firstFour`, `allEight` | Piece icons and coordinates at timeline frames 8 and 16. Settlement points use the same integer grid as tiles. A road's doubled midpoint is the coordinate sum of its endpoints. |
| `pieceColors` | Public piece colors in first-settlement order. Seat 1 made the first opening placement. |
| `events` | Chronological arrays. Builds contain seat and piece type. Rolls preserve both dice. A completed trade contains actor, receiving seat or `bank`, resource cards given by the actor and resource cards received by the actor. |
| `winner`, `scoresBySeat` | Seat identified by the victory heading, and four `[seat, victory points]` rows from the score table. The collector compares the sorted totals with the index when supplied. |
| `sliderAtEnd`, `sliderMax` | Current and final timeline frames at log capture. These must agree. |
| `explicitOfferRows`, `rawEventNodes`, `lastEventIsDivider` | Diagnostic counts and final-row marker. The event reader removes empty divider rows. A zero offer-row count describes the vocabulary visible in this feed. |

The development-card purchase event records the purchaser. A development-card play can identify the publicly revealed card type. Theft retains the seats involved. Discard retains the acting seat. Private cards, stolen resources, discarded resources, player handles and free text are excluded. The public resource receipt label includes the starting grants. The raw timeline distinguishes neither the reason for every receipt nor hypothetical alternatives to a completed exchange. Player names appear transiently in the tab while matching the victory heading and scores to seats.

The collector reads the untouched board, advances the public range control while checking its current value, uses **Next action** for the last single-frame step, takes both snapshots, and selects **Game end**. It requires a 19-hex, nine-port board, four distinct seats, eight pre-roll settlement–road pairs in snake order and both opening snapshots. Validation also checks the settlement distance rule, attachment of each road to the corresponding new settlement, the final score table, both trade legs and turn ends between rolls.

## Verification

Offline pagination replayed the saved Division 1 index in the original page sizes of 20, 20, 20, 20, 20 and 5. All 105 IDs and score vectors remained in source order. The indexer rejected duplicate IDs, an extra numeric score, inconsistent page counts and a conflicting league tag. Its live browser navigation has not been run independently.

The four DOM functions in `readers.js` were mechanically formatted from the functions used during the live collection. All four produced identical results to their originals on an offline DOM fixture. That fixture included the player-trade wording and the bank's combined “to the bank for” wording, as well as public dice, masked private details, an end-turn divider, map pieces, a port and score rows. The Python navigation mock reached frames 8 and 16 with both one- and two-frame advances. Offline verification and resume passed on all 105 distinct live captures with their actual leaderboard scores. Corrupted identities, score tables, opening roads and terminal frames failed verification.

The public UI collector used by the live pilot executed these same DOM functions. Its Python Playwright navigation wrapper was tested offline. [Tournament index](https://twosheep.io/games?to=Champs-Season35-Div1) · [TwoSheep’s description of the league](https://blog.twosheep.io/2024/03/data-driven-insights-strategies-of.html)
