# Evaluation and training

## Compare two policies

1. **Freeze the experiment.** Pick the two policies, opponent lineup, boards, step limit, and success criteria. Freeze sources and learned weights.
2. **Pair the games.** Play the baseline and challenger in the same seat with the same board, rivals, and chance assignments. Rotate the focal player through the seats.
3. **Measure the difference.** Count the games won only by the challenger and only by the baseline. The net gain divided by the number of pairs gives the change in win rate.
4. **Check uncertainty and cost.** Resample whole boards for an interval, since seats on the same board are related. Report unresolved games and decision latency.
5. **Confirm on fresh boards.** Use development games to select changes. Keep confirmation boards separate and reuse the frozen experiment settings.

For example, the V10 release gained 158 wins and lost 77 on 768 matched assignments. That is 81 additional wins, or about 10.55 percentage points.

[Shared production research runner](https://github.com/charlestang06/colonist-rl/blob/main/docs/v9-research.md) · [V10 qualification](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/v10-strength/QUALIFICATION.md)

## How policies learn

- **Imitation.** Learn to reproduce choices made by a teacher. V11 uses this approach for its compact settlement model.
- **Value prediction.** Learn to score a position or a possible result. A purchase can be scored by comparing the position before and after spending.
- **Self-play.** Generate games with policies playing against each other. The project tested both a recurrent reinforcement-learning learner and separate end-to-end graph policies.
- **Compression.** Fit or store a smaller model that approximates a larger one. Measure agreement, latency, and full-game results independently.

The historical neural checkpoint evaluator allowed one offer at a time under its own rules. Use the production-market runner for new V9 comparisons and keep historical results with their original rules and seeds.

[Learning protocol](https://github.com/charlestang06/colonist-rl/blob/main/docs/learning-protocol.md) · [Training history](https://github.com/charlestang06/colonist-rl/blob/main/docs/training-history-through-checkpoint08.md)
